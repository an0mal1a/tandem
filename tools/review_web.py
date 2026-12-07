"""Bandeja local: prospectos, borradores, envío por SMTP, seguimientos y conversaciones.

Secciones (barra lateral):

    Hoy             qué toca hacer ahora, por urgencia, y el embudo de un vistazo
    Prospectos      todo el embudo: lista filtrable y ordenable con panel lateral (?sel=<id>)
    Para enviar     primeros emails listos para revisar y enviar
    Seguimientos    el siguiente email (2 o 3) de cada secuencia en marcha, también los aún sin
                    redactar, y recordatorios de «ahora no»
    Conversaciones  hilos con respuesta o en marcha
    Enviados        registro de todo lo enviado
    Lotes           cola de análisis, lotes del bot (también a medida) y sincronización del correo
    Ajustes         por bloques: prospección (búsqueda y zonas, sectores, revisor y análisis), mensajes
                    y envío (objetivos, topes, firma), conexiones (correo, IA y DataForSEO, cifrados
                    en la cuenta) y tu cuenta (perfil, acceso). Lo de los YAML va a config/*.yaml

En la ficha se puede preparar el primer email sin análisis completo (a mano o con IA), redactar
sus seguimientos (los huecos con fecha que se crean al enviarlo) y, si ya hay conversación,
escribir un mensaje libre con su asunto y su firma.

Cuentas (tools/accounts.py): hay que entrar con email y contraseña, y cada cuenta solo ve lo suyo
(su base de datos, sus capturas, su configuración, sus claves y su correo). Todas, también la
principal, ponen sus claves y su correo en Ajustes › Conexiones: nada se lee del entorno. La cuenta
principal (la de siempre) es la única con análisis completo y siempre puede usar claude-cli y
codex-cli; las demás, solo si ella se lo permite. «Cuentas» (solo administración) activa, desactiva
y da permisos; la cuenta principal decide además quién usa las CLI, si el registro está abierto y
cuántas tareas van a la vez.

Sin JavaScript y con CSP estricta. Los emails se envían únicamente al pulsar «Enviar» en un
borrador o en una conversación.
"""
from __future__ import annotations

import copy
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import logging
import threading
import time
from datetime import datetime, timedelta
from email.utils import parseaddr
from html import escape
from pathlib import Path

from flask import (Flask, abort, flash, g, make_response, redirect, render_template, request, send_file,
                   send_from_directory, session, url_for)
from markdown_it import MarkdownIt
from markupsafe import Markup
from werkzeug.exceptions import RequestEntityTooLarge, SecurityError
from werkzeug.local import LocalProxy
from werkzeug.middleware.proxy_fix import ProxyFix

import accounts as accounts_module
import briefing
import common
import lead_score
import mailer
import phones
import prospect_context
import tasks
import sequence
import settings_store
import social
from accounts import AccountError, Accounts
from autopilot import analysis_progress
from crm import (ATTACH_EXTENSIONS, ATTACH_MAX_BYTES, ATTACH_MAX_FILES, CRM, CRMError, MANUAL, OUTCOMES, STAGES,
                 channel_of, mail_key, manual_label, pause_message, size_label, sync_mail, sync_status)
from discovery import CategoryCache, is_directory, load_settings, website_url
from llm import CLI_PROVIDERS, api_provider, cli_allowed
from review_queue import DECISIONS, DISCOVER_BELOW, ReviewQueue

PAGE_SIZE = 100
SHEETS = {
    "hoy": "Hoy",
    "prospectos": "Prospectos",
    "enviar": "Para enviar",
    "seguimientos": "Seguimientos",
    "conversaciones": "Conversaciones",
    "enviados": "Enviados",
    "lotes": "Lotes",
    "ajustes": "Ajustes",
    "admin": "Cuentas",
}
NAV = (
    ("Bandeja", ("hoy", "enviar", "seguimientos", "conversaciones")),
    ("Prospección", ("prospectos", "enviados", "lotes")),
    ("Configuración", ("ajustes",)),
)
ADMIN_NAV = NAV[:-1] + (("Configuración", ("ajustes", "admin")),)
ICONS = {"hoy": "sun", "prospectos": "users", "enviar": "send", "seguimientos": "clock",
         "conversaciones": "chat", "enviados": "mail", "lotes": "layers", "ajustes": "sliders", "admin": "shield"}
# Lo que se ve sin haber entrado.
PUBLIC = {"entrar", "registro", "configurar", "healthz", "static", "favicon"}
SESSION_DAYS = 14
# Formularios que pueden llevar adjuntos: aceptan peticiones de hasta este tamaño (el resto, MAX_CONTENT_LENGTH).
UPLOAD_ENDPOINTS = {"send_message", "save_message", "responder"}
UPLOAD_MAX = ATTACH_MAX_BYTES + 2 * 1024 * 1024
# Cada cuánto se lee el buzón solo si config/outreach.yaml no dice nada (replies.sync_minutes; 0 = nunca).
SYNC_MINUTES = 15
LOG = logging.getLogger("prospecting")


def sync_minutes(outreach: dict) -> int:
    raw = (outreach.get("replies") or {}).get("sync_minutes")
    try:
        return max(0, int(SYNC_MINUTES if raw is None or raw == "" else raw))
    except (TypeError, ValueError):
        return SYNC_MINUTES
ACCOUNT_ANALYSIS_MESSAGE = ("El análisis completo todavía solo está en la cuenta principal. Prepara el primer mensaje "
                            "con «Redactar con IA» o a mano.")
# Puertos de correo que se admiten en las cuentas (nada de apuntar el SMTP a otros servicios del servidor).
# La cuenta principal puede usar cualquiera (p. ej. un servidor de correo en su red).
SMTP_PORTS = (25, 465, 587, 2525)
IMAP_PORTS = (993,)  # la bandeja lee el buzón siempre con SSL
HOST = re.compile(r"(?=.{1,253}\Z)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+\Z")
FOLDER = re.compile(r"[\w .\-/\[\]]{1,100}\Z")
# Claves de Ajustes › Conexiones: (clave, etiqueta, tipo, ayuda). Las de tipo «secret» no se vuelven a
# enseñar: vacío al guardar es «dejar la que hay». Se guardan cifradas en la cuenta (accounts.SECRETS).
# Un buzón de correo: envío (SMTP) y respuestas (IMAP). El buzón 1 usa estos nombres; los demás, con _2, _3...
SMTP_ROWS = (
    ("mail_from", "Remitente", "text", "Nombre y dirección: «Ana Pérez <ana@tudominio.es>»."),
    ("smtp_host", "Servidor SMTP", "text", "Por ejemplo, smtp.tudominio.es."),
    ("smtp_security", "Seguridad", "choice", "SSL va por el puerto 465 y STARTTLS por el 587."),
    ("smtp_port", "Puerto", "text", "Vacío: el de la seguridad elegida."),
    ("smtp_user", "Usuario", "text", "Vacío: la dirección del remitente."),
    ("smtp_password", "Contraseña", "secret", ""),
)
IMAP_ROWS = (
    ("imap_host", "Servidor IMAP", "text", "Por ejemplo, imap.tudominio.es. Siempre con SSL."),
    ("imap_port", "Puerto", "text", "Vacío: 993."),
    ("imap_user", "Usuario", "text", "Vacío: el del envío."),
    ("imap_password", "Contraseña", "secret", "Vacía: la del envío."),
    ("imap_folder", "Carpeta de entrada", "text", "Vacío: INBOX."),
    ("imap_sent_folder", "Carpeta de enviados", "text", "Si la pones, se guarda allí una copia de cada envío."),
)
MAILBOX_HELP = ("Su propio servidor, usuario y contraseña: nunca se mezclan con los de otro buzón. Para un alias del "
                "mismo buzón, repite servidor, usuario y contraseña con otro remitente. Mejor un dominio tuyo: en frío, "
                "Gmail y Hotmail entregan mal.")
TEST_ROWS = (
    ("test_to", "Mandar todo a", "text", "Con una dirección aquí, todo lo que envíes, desde cualquier buzón, llega "
                                         "a ella con una nota de a quién iba. Vacío para enviar de verdad."),
)
AI_ROWS = (
    ("anthropic_key", "Clave de Anthropic", "secret", "Empieza por sk-ant-. Para los modelos anthropic/…"),
    ("openai_key", "Clave de OpenAI", "secret", "Empieza por sk-. Para los modelos openai/…"),
)
CLAUDE_ROWS = (
    ("claude_token", "Token de Claude Code", "secret",
     "Para claude-cli en el servidor: el que da «claude setup-token». Vacío: la sesión con la que entraste con "
     "«claude» en el servidor. Lo usan también las cuentas a las que permitas claude-cli, sin verlo."),
)
DATAFORSEO_ROWS = (
    ("dataforseo_user", "Usuario de la API", "text", "El email con el que entras en DataForSEO."),
    ("dataforseo_password", "Contraseña de la API", "secret",
     "La de «API Access» en tu panel de DataForSEO (no es la de entrar)."),
)


def mailbox_fields(number: int) -> tuple:
    """Los campos del buzón `number`, con su sufijo (smtp_host, smtp_host_2...)."""
    tail = mailer.suffix(number)
    return tuple((f"{name}{tail}", label, kind, help_row) for name, label, kind, help_row in SMTP_ROWS + IMAP_ROWS)


KEY_ROWS = {row[0]: row for row in AI_ROWS + CLAUDE_ROWS + DATAFORSEO_ROWS + TEST_ROWS
            + tuple(r for n in range(1, mailer.MAX_MAILBOXES + 1) for r in mailbox_fields(n))}
# Solo los ve y los pone la cuenta principal: el token de su Claude Code y un puerto IMAP que no sea el 993.
OWNER_ROWS = frozenset({"claude_token"} | {f"imap_port{mailer.suffix(n)}" for n in range(1, mailer.MAX_MAILBOXES + 1)})
SMTP_NAMES = {name for name, *_ in SMTP_ROWS}
MAIL_KEYS = frozenset(row[0] for n in range(1, mailer.MAX_MAILBOXES + 1) for row in mailbox_fields(n)) | {"test_to"}


def key_label(name: str) -> str:
    """Cómo se nombra una clave en «Guardado: ...»: los campos de un buzón dicen de qué parte y de qué buzón."""
    base, _, number = name.rpartition("_")
    if not (number.isdigit() and base in accounts_module.MAILBOX_SECRETS):
        base, number = name, "1"
    label = KEY_ROWS[name][1] if name in KEY_ROWS else name
    if base not in accounts_module.MAILBOX_SECRETS:
        return label
    return f"{label} ({'envío' if base in SMTP_NAMES else 'respuestas'}, buzón {number})"


def page_keys(section: str, owner: bool) -> list[str]:
    """Las claves que se cambian en una página de Ajustes."""
    rows = {"ia": AI_ROWS + CLAUDE_ROWS, "dataforseo": DATAFORSEO_ROWS,
            "correo": tuple(r for n in range(1, mailer.MAX_MAILBOXES + 1) for r in mailbox_fields(n)) + TEST_ROWS
            }.get(section, ())
    return [row[0] for row in rows if owner or row[0] not in OWNER_ROWS]
SECURITY_CHOICES = (("ssl", "SSL"), ("starttls", "STARTTLS"))
# Indicaciones libres para «Redactar con IA» (caracteres).
MAX_INSTRUCTIONS = 500
CSP = ("default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; frame-src 'self'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")
# La barra de tareas va en un iframe de la propia bandeja.
TASK_CSP = CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
# Cada cuántos segundos se recarga la barra de tareas mientras hay algo en marcha, y cuánto tiempo
# siguen a la vista las terminadas (arriba y en el sitio donde se lanzaron).
TASK_REFRESH = 3
TASK_SHOWN_TOP = 90
TASK_SHOWN_HERE = 600
TASK_KINDS = {"run": "lote", "review": "revisor", "worker": "analisis", "scan": "escaneo"}
# Vista previa del HTML de un email (en un iframe con sandbox): sus imágenes y estilos en línea, sin scripts.
PREVIEW_CSP = ("default-src 'none'; img-src https: http: data:; style-src 'unsafe-inline'; font-src https: data:; "
               "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
PREVIEW_SAMPLE = ("Hola, equipo de Can Xumeu:\n\nAsí se verá la firma debajo de un email. El cuerpo va siempre en "
                  "texto normal; lo de abajo sale de Ajustes › Firma.\n\n¿Os parece bien?")
# Fases del embudo (la barra de Hoy y Prospectos). Cada una agrupa etapas de crm.STAGES.
PHASES = (
    ("revisar", "Por revisar", ("puntuado", "pendiente_ia", "dudoso"), "slate"),
    ("aprobado", "Aprobados", ("aprobado",), "indigo"),
    ("analisis", "En análisis", ("en_cola", "analizando", "analizado", "analisis_fallido"), "violet"),
    ("borrador", "Borrador", ("listo", "sin_email"), "teal"),
    ("secuencia", "En secuencia", ("secuencia", "cerrado"), "amber"),
    ("respondio", "Respondió", ("respondio",), "emerald"),
    ("boceto", "Boceto", ("boceto",), "lime"),
    ("ganado", "Ganado", ("ganado",), "navy"),
)
PHASE_STAGES = {key: stages for key, _, stages, _ in PHASES}
CLOSED_STAGES = ("perdido", "baja", "descartado_ia", "descartado", "fuera", "descubierto")
STAGE_TONES = {
    "baja": "rose", "ganado": "navy", "boceto": "lime", "perdido": "slate", "respondio": "emerald", "cambio_email": "amber",
    "secuencia": "amber",
    "cerrado": "slate", "listo": "teal", "sin_email": "amber", "analizando": "violet", "en_cola": "violet",
    "analisis_fallido": "rose", "analizado": "slate", "aprobado": "indigo", "dudoso": "amber",
    "descartado_ia": "slate", "descartado": "slate", "pendiente_ia": "slate", "puntuado": "slate",
    "fuera": "slate", "descubierto": "slate",
}
AI_TONES = {"analizar": "indigo", "dudoso": "amber", "descartar": "slate"}
THREAD_FILTERS = {"": "Todas", "replied": "Con respuesta", "active": "En secuencia", "paused": "Pausadas",
                  "closed": "Cerradas"}
THREAD_LABELS = {"draft": "Borrador", "active": "En secuencia", "replied": "Respondió", "paused": "Pausada",
                 "closed": "Cerrada"}
THREAD_TONES = {"draft": "slate", "active": "amber", "replied": "emerald", "paused": "slate", "closed": "slate"}
OUTCOME_TONES = {"interesado": "emerald", "boceto": "lime", "no_ahora": "amber", "no_interesa": "slate", "ganado": "navy",
                 "perdido": "slate", "baja": "rose", "rebote": "rose", "sin_respuesta": "slate", "cambio": "amber"}
VERDICTS = {
    "no_website": "Sin web propia",
    "redesign": "Web nueva",
    "improve": "Mejoras",
    "keep": "Correcta",
    "unverified": "Por valorar",
    "skipped": "Sin revisar",
}
AI_LABELS = {"analizar": "Analizar", "descartar": "Descartar", "dudoso": "Dudoso"}
AI_RANK = {"analizar": 3, "dudoso": 2, None: 1, "descartar": 0}
BAND_LABELS = dict(lead_score.BANDS)
SORTS = {
    "puntos": lambda r: ((r["priority"] or 0), AI_RANK.get(r["ai"], 1), r["ai_hook_strength"] or 0),
    "negocio": lambda r: (r["name"] or "").lower(),
    "etapa": lambda r: list(STAGES).index(r["stage"]),
    "sector": lambda r: (r["sector"] or "zz").lower(),
    "resenas": lambda r: (r["reviews"] or 0),
    "actividad": lambda r: (r["t_updated"] or r["assessed_at"] or ""),
}
ASSET_PATTERN = re.compile(r"[a-f0-9]{24}/[a-f0-9]{32}/(?:mobile|desktop)-fold\.png\Z")
LEAD_PATTERN = re.compile(r"[a-f0-9]{24}\Z")
SLUG_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,120}\Z")
EVIDENCE_TAG = re.compile(r"\[(?:V: [^\]<]{1,400}|D|N/V)\]")
MARKDOWN = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table")


def render_markdown(text: str) -> Markup:
    html = MARKDOWN.render(text)
    return Markup(EVIDENCE_TAG.sub(lambda m: f'<span class="evidence-tag">{m.group(0)}</span>', html))


def pipeline(rows: list[dict]) -> dict:
    """Recuento por fase del embudo, con el peso (1-100) de cada tramo de la barra."""
    counts = {key: 0 for key in STAGES}
    for row in rows:
        counts[row["stage"]] = counts.get(row["stage"], 0) + 1
    phases = [{"key": key, "label": label, "tone": tone, "count": sum(counts[s] for s in stages)}
              for key, label, stages, tone in PHASES]
    total = sum(p["count"] for p in phases)
    for phase in phases:
        phase["weight"] = max(3, round(100 * phase["count"] / total)) if phase["count"] else 0
    closed = [{"key": s, "label": STAGES[s], "count": counts[s]} for s in CLOSED_STAGES if counts[s]]
    return {"phases": phases, "total": total, "closed": closed}


ANGLE_CODE = re.compile(r"\s*\((?:[A-Z]?\d+)\)")


def angle_text(angle: str | None) -> str:
    """«3 (no es intuitiva: ...), con el móvil (5) como segunda» -> «No es intuitiva: ..., con el móvil como segunda»."""
    text = (angle or "").strip()
    head = re.match(r"[A-Z]?\d+\s*\(", text)
    if head:
        depth, end = 1, len(text)
        for i in range(head.end(), len(text)):
            depth += {"(": 1, ")": -1}.get(text[i], 0)
            if depth == 0:
                end = i
                break
        text = text[head.end():end] + text[end + 1:]
    text = ANGLE_CODE.sub("", text).strip()
    return text[:1].upper() + text[1:]


def role_model(role: str, default: str, effort: str = "", env=None) -> dict:
    """Proveedor y modelo de un papel tal y como los resolverá la herramienta (sin claves): lo de Ajustes
    o, vacío, el valor por defecto del papel. `env` son las variables de la cuenta (accounts.env); de ahí
    solo cuentan las claves de API y TANDEM_ALLOW_CLI (si la cuenta puede usar claude-cli y codex-cli)."""
    from llm import DEFAULT_EFFORT, DEFAULT_MODELS, PROVIDERS, WRITER_MODELS, keyless_session, parse_spec, role_spec
    env = {} if env is None else env
    spec, origin = role_spec(role, default, env)
    provider, model = parse_spec(spec)
    if not provider and role in ("REVIEWER", "WRITER") and not cli_allowed(env):
        # Sin modelo configurado y sin CLI: la API que tenga clave.
        provider = api_provider(env)
        model = (WRITER_MODELS if role == "WRITER" else {}).get(provider) or DEFAULT_MODELS.get(provider, "")
        origin = "tu clave de API" if provider else ""
    if session := keyless_session(provider, env):
        # Igual que LLM.build: con las CLI, sin la clave de la API se usa la sesión.
        provider, origin = session, f"{origin}, sin clave de {provider}: la sesión"
    chosen = effort.strip().lower() or DEFAULT_EFFORT.get(role, "")
    effort_origin = "autopilot.effort" if effort.strip() else ("Valor por defecto de Tándem" if chosen
                                                                else "Valor por defecto de Codex")
    cli_off = provider in CLI_PROVIDERS and not cli_allowed(env)
    providers = CLI_PROVIDERS if role == "ANALYSIS" else PROVIDERS
    return {"provider": provider, "model": model, "origin": origin if provider else "",
            "valid": not provider or (provider in providers and not cli_off), "cli_off": cli_off,
            "effort": chosen if provider == "codex-cli" else "",
            "effort_origin": effort_origin if provider == "codex-cli" else ""}


def analysis_file(slug: str) -> Path | None:
    if not SLUG_PATTERN.fullmatch(slug or ""):
        return None
    base = (common.PROSPECTS / slug).resolve()
    if base.parent != common.PROSPECTS.resolve():
        return None
    path = base / "analysis.md"
    return path if path.is_file() else None


class Mailboxes:
    """El correo de una cuenta como transporte de CRM.send: sus buzones, en orden. Envía desde el que diga el
    CRM (`sender`, su dirección) o, sin él, desde el primero. Con `check_hosts` (las cuentas que no son la
    principal) vuelve a comprobar antes de cada envío que el servidor resuelve a una dirección pública."""

    def __init__(self, configs, check_hosts: bool = False):
        self.configs = list(configs)
        self.check_hosts = check_hosts

    @property
    def senders(self) -> list[str]:
        return [cfg.from_email for cfg in self.configs]

    def config(self, sender: str = ""):
        if not sender:
            return self.configs[0]
        for cfg in self.configs:
            if cfg.from_email == sender.lower():
                return cfg
        raise mailer.MailError(f"{sender} no está entre tus buzones.")

    def __call__(self, to, subject, body, in_reply_to, references, html="", attachments=(), sender=""):
        cfg = self.config(sender)
        if self.check_hosts:
            # El envío también deja una copia por IMAP si hay carpeta de enviados.
            hosts = [cfg.smtp_host] + ([cfg.imap_host] if cfg.imap_host and cfg.sent_folder else [])
            if not all(public_host(host) for host in hosts):
                raise mailer.MailError("El servidor de correo no resuelve a una dirección pública.")
        message = mailer.build(cfg, to, subject, body, in_reply_to, references, html, attachments)
        return mailer.send(cfg, message), cfg.from_email


def mail_setup(env, check_hosts: bool = False) -> tuple[Mailboxes | None, list, str]:
    """(transporte, buzones, lo que está mal) del correo de una cuenta, con sus claves (accounts.env). Un
    buzón mal escrito no deja sin correo a los demás."""
    configs, errors = mailer.mailboxes(env)
    return (Mailboxes(configs, check_hosts) if configs else None), configs, " ".join(errors)


def check_keys(form, current: dict[str, str], names=None, trusted: bool = False) -> tuple[dict[str, str], dict[str, str]]:
    """(valores a guardar, errores por clave) de una página de Ajustes con claves: `names` son las suyas (por
    defecto, todas) y las demás ni se tocan ni se comprueban. Una clave secreta vacía se queda como está salvo
    que se marque «Quitar»; un campo que no viene en el formulario, también. «Quitar este buzón»
    (quitar_buzon_N) borra todos los campos del buzón N. `trusted` (la cuenta principal): sus servidores de
    correo pueden estar en su red y usar cualquier puerto."""
    names = list(KEY_ROWS) if names is None else [name for name in names if name in KEY_ROWS]
    values = {name: current.get(name, "") for name in KEY_ROWS}
    errors: dict[str, str] = {}
    for name in names:
        if name not in form:
            continue
        raw = (form.get(name) or "").strip()
        if KEY_ROWS[name][2] == "secret" and not raw:
            raw = "" if form.get(f"quitar_{name}") else current.get(name, "")
        if len(raw) > 500 or any(ch in raw for ch in "\r\n\0"):
            errors[name] = "Demasiado largo o con saltos de línea."
        values[name] = raw
    mailboxes = [n for n in range(1, mailer.MAX_MAILBOXES + 1) if any(row[0] in names for row in mailbox_fields(n))]
    for number in mailboxes:
        if form.get(f"quitar_buzon_{number}"):
            for name, *_ in mailbox_fields(number):
                values[name], _ = "", errors.pop(name, None)
    user = values["dataforseo_user"]
    if "dataforseo_user" in names and user and (len(user) > 200 or " " in user):
        errors["dataforseo_user"] = "Sin espacios: es el email de tu cuenta de DataForSEO."
    for name in ("anthropic_key", "openai_key", "dataforseo_password", "claude_token"):
        if name in names and values[name] and any(ch.isspace() for ch in values[name]):
            errors[name] = "Sin espacios: pega la clave tal cual."
    if "test_to" in names and values["test_to"] and not accounts_module.EMAIL.fullmatch(values["test_to"]):
        errors["test_to"] = "Pon una dirección válida o déjalo vacío."
    senders: dict[str, int] = {}
    for number in mailboxes:
        check_mailbox(values, errors, mailer.suffix(number), senders, number, trusted)
    return {name: values[name] for name in names}, errors


def check_mailbox(values: dict, errors: dict, tail: str, senders: dict[str, int], number: int,
                  trusted: bool = False) -> None:
    """Comprueba los campos de un buzón (`tail`: "" el primero, "_2" el segundo...)."""
    def key(name: str) -> str:
        return name + tail

    def port_ok(raw: str, allowed: tuple) -> bool:
        return raw.isdigit() and (int(raw) in allowed or (trusted and 1 <= int(raw) <= 65535))

    if values[key("mail_from")]:
        _, address = parseaddr(values[key("mail_from")])
        if not accounts_module.EMAIL.fullmatch(address or ""):
            errors[key("mail_from")] = "Pon tu nombre y tu dirección, p. ej. «Ana Pérez <ana@tudominio.es>»."
        elif address.lower() in senders:
            errors[key("mail_from")] = f"Esa dirección ya es la del buzón {senders[address.lower()]}."
        else:
            senders[address.lower()] = number
    if values[key("smtp_user")] and len(values[key("smtp_user")]) > 200:
        errors[key("smtp_user")] = "Demasiado largo."
    for name in ("smtp_host", "imap_host"):
        host = values[key(name)].lower().rstrip(".")
        values[key(name)] = host
        if host and not (HOST.fullmatch(host) or (trusted and host == "localhost")):
            errors[key(name)] = "Pon el nombre del servidor, p. ej. smtp.tudominio.es."
        elif host and not trusted and not public_host(host):
            errors[key(name)] = "Ese servidor no existe o no es público."
    if values[key("smtp_security")] not in ("", "ssl", "starttls"):
        errors[key("smtp_security")] = "Elige SSL o STARTTLS."
    values[key("smtp_security")] = (values[key("smtp_security")] or "ssl") if values[key("smtp_host")] else ""
    for name, allowed in (("smtp_port", SMTP_PORTS), ("imap_port", IMAP_PORTS)):
        port = values[key(name)]
        if port and not port_ok(port, allowed):
            errors[key(name)] = ("Pon un puerto entre 1 y 65535." if trusted else
                                 "Puertos admitidos: " + ", ".join(map(str, allowed)) + ".")
    for name in ("imap_folder", "imap_sent_folder"):
        if values[key(name)] and not FOLDER.fullmatch(values[key(name)]):
            errors[key(name)] = "Solo letras, números, espacios y . - / [ ]."
    if (values[key("smtp_host")] or values[key("smtp_password")]) and not (values[key("smtp_host")] and values[key("mail_from")]):
        errors.setdefault(key("smtp_host") if not values[key("smtp_host")] else key("mail_from"),
                          "Para enviar hacen falta el servidor SMTP y el remitente.")
    if values[key("imap_host")] and not (values[key("imap_password")] or values[key("smtp_password")]):
        errors[key("imap_password")] = "Falta la contraseña (o la del SMTP)."


def public_host(host: str) -> bool:
    """Si un servidor de correo resuelve solo a direcciones públicas (no a la red del servidor)."""
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except (OSError, UnicodeError):
        return False
    return bool(found) and all(ipaddress.ip_address(ip.split("%")[0]).is_global for ip in found)


class Space:
    """Lo que la bandeja usa de una cuenta: su cola, su CRM, su configuración, sus claves y su correo."""

    def __init__(self, account, queue: ReviewQueue, settings: dict, outreach: dict | None,
                 store: settings_store.Store, env, transport=None, mailboxes=None, mail_error: str = ""):
        self.account = account
        self.owner = bool(account.owner)
        self.queue = queue
        # Copias propias: «Ajustes» las recarga en su sitio tras guardar, sin tocar las del llamador.
        self.settings = copy.deepcopy(settings)
        self.store = store
        self.crm = CRM(queue, copy.deepcopy(outreach) if outreach is not None else None, self.settings)
        self.env = env
        self.transport, self.mailboxes, self.mail_error = transport, list(mailboxes or []), mail_error
        self.thresholds: dict = {}
        self.refresh_thresholds()

    @property
    def mail_cfg(self):
        """El primer buzón (el remitente que se enseña y el modo prueba, que vale para todos)."""
        return self.mailboxes[0] if self.mailboxes else None

    @property
    def senders(self) -> list[str]:
        """Las direcciones de los buzones desde los que se puede enviar, en orden."""
        return list(getattr(self.transport, "senders", None) or [])

    @property
    def receiving(self) -> list:
        """Los buzones que leen respuestas por IMAP, uno por buzón de entrada (un alias no se lee dos veces)."""
        seen, out = set(), []
        for cfg in self.mailboxes:
            if cfg.can_receive and mail_key(cfg) not in seen:
                seen.add(mail_key(cfg))
                out.append(cfg)
        return out

    @property
    def log_path(self) -> Path:
        return self.queue.root / "bandeja-procesos.log"

    @property
    def cli(self) -> bool:
        """claude-cli y codex-cli: la cuenta principal siempre; las demás, si ella se lo permite en Cuentas."""
        return self.account.cli_access

    def refresh_thresholds(self) -> None:
        rules = self.settings.get("scoring", {})
        self.thresholds.update(warm=int(rules.get("warm", 60)), hot=int(rules.get("hot", 80)),
                               review=int((self.settings.get("reviewer") or {}).get("min_score") or 85))

    def reload(self) -> None:
        """Tras guardar en Ajustes: la bandeja usa lo nuevo sin reiniciar (los procesos lanzados leen los archivos)."""
        fresh = load_settings(self.store.paths["ibiza"])
        self.settings.clear()
        self.settings.update(fresh)
        self.crm.cfg.clear()
        self.crm.cfg.update(self.store.plain("outreach"))
        self.refresh_thresholds()

    def set_env(self, env, mail: bool = True) -> None:
        """Claves nuevas de la cuenta: rehace el correo (salvo `mail=False`: las pruebas dan su transporte)."""
        self.env = env
        if mail:
            self.transport, self.mailboxes, self.mail_error = mail_setup(env, check_hosts=not self.owner)


def create_app(queue: ReviewQueue, settings: dict, transport=None, mail_cfg=None, outreach: dict | None = None,
               suggester=None, spawner=None, drafter=None, store: settings_store.Store | None = None,
               config_path: Path | None = None, accounts: Accounts | None = None, poll_mail: bool = False,
               followup_writer=None, import_env: bool = False) -> Flask:
    """`queue`, `settings`, `outreach`, `store`, `transport` y `mail_cfg` son los de la cuenta principal
    (`store`, por defecto config/ibiza.yaml, o `config_path` si la bandeja se lanzó con --config, y
    config/outreach.yaml). `accounts` son las cuentas (por defecto, en <queue.root>/cuentas). Las demás
    cuentas tienen su propio espacio (accounts.workspace). `drafter(card, ai, channel=, instructions=)`
    sustituye a la IA en «Redactar con IA» del primer mensaje, `followup_writer(card, ai, thread, messages,
    msg, instructions=)` a la de los seguimientos y `suggester` a la de «Sugerir respuesta» (pruebas). Con
    `poll_mail`, un hilo lee el buzón de cada cuenta cada replies.sync_minutes (lo usa `serve`). Con
    `import_env` (también `serve`), al crear la cuenta principal en /configurar se pasa a sus Ajustes, una
    sola vez, lo que hubiera en el entorno (accounts.import_env)."""
    templates = Path(__file__).resolve().parent.parent / "templates"
    app = Flask(__name__, template_folder=str(templates), static_folder=str(templates / "review-static"))
    accounts = accounts or Accounts(queue.root / "cuentas", owner_data=queue.root, owner_search=config_path)
    app.config.update(
        SECRET_KEY=accounts.session_key(),
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=os.environ.get("TANDEM_SECURE_COOKIE", "").strip() == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=SESSION_DAYS),
        TRUSTED_HOSTS=["127.0.0.1", "localhost",
                       *[h.strip() for h in os.environ.get("TANDEM_TRUSTED_HOSTS", "").split(",") if h.strip()]],
        MAX_CONTENT_LENGTH=400_000,
    )
    if os.environ.get("TANDEM_PROXY", "").strip() == "1":
        # Detrás de un proxy (Coolify, Traefik...): la IP real del visitante, para el límite de intentos.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.extensions["tandem_accounts"] = accounts
    # Enlace de un solo uso para crear la cuenta principal (se escribe en el registro al arrancar).
    app.config["SETUP_TOKEN"] = secrets.token_urlsafe(24) if accounts.owner() is None else ""

    @app.get("/healthz")
    def healthz():
        return "ok"

    owner_store = store or settings_store.Store(ibiza=config_path)
    # El correo de cada cuenta, también el de la principal, sale de sus claves de Ajustes y se hace al abrir su
    # espacio. Las pruebas dan su propio transporte.
    own_mail = transport is None and mail_cfg is None
    owner_parts = {"queue": queue, "settings": settings, "outreach": outreach, "store": owner_store,
                   "transport": transport, "mailboxes": [mail_cfg] if mail_cfg else []}
    spaces: dict[str, Space] = {}
    spaces_lock = threading.Lock()

    def space_for(account) -> Space:
        with spaces_lock:
            found = spaces.get(account.id)
            if found is not None:
                found.account = account
                return found
            if account.owner:
                found = Space(account, owner_parts["queue"], owner_parts["settings"], owner_parts["outreach"],
                              owner_parts["store"], {}, owner_parts["transport"], owner_parts["mailboxes"])
                found.set_env(accounts.env(account), mail=own_mail)
                if found.mail_error:
                    LOG.warning("Correo de la cuenta principal: %s", found.mail_error)
            else:
                place = accounts.workspace(account)
                if not place.search.exists():
                    accounts._prepare(account)
                account_store = settings_store.Store(place.search, place.outreach, place.profile, owner=False,
                                                     cli=account.cli_access)
                found = Space(account, ReviewQueue(place.root), load_settings(place.search),
                              account_store.plain("outreach"), account_store, {})
                found.set_env(accounts.env(account))
            spaces[account.id] = found
            return found

    def space() -> Space:
        return g.space

    def poll_mail_once(now: float, last: dict[str, float]) -> list[str]:
        """Lee el buzón de las cuentas a las que les toca. Devuelve los id de las que se han leído."""
        done = []
        for account in accounts.all():
            if not account.active:
                continue
            try:
                current = space_for(account)
            except Exception:  # una cuenta a medio preparar no para las demás
                LOG.exception("Buzón: no se pudo abrir la cuenta %s", account.id)
                continue
            boxes, minutes = current.receiving, sync_minutes(current.crm.cfg)
            if not (minutes and boxes) or (account.id in last and now - last[account.id] < minutes * 60):
                continue
            last[account.id] = now
            read = False
            for cfg in boxes:
                if not current.owner and not public_host(cfg.imap_host):
                    continue
                try:
                    result = sync_mail(current.crm, cfg)
                except mailer.MailError as exc:  # queda apuntado y se ve en Lotes
                    LOG.warning("Buzón %s de %s: %s", cfg.from_email, account.email, exc)
                    continue
                except Exception:
                    LOG.exception("Buzón %s de %s: la lectura falló", cfg.from_email, account.email)
                    continue
                read = True
                if result.get("stored"):
                    LOG.info("Buzón %s de %s: %s mensajes nuevos de prospectos.", cfg.from_email, account.email,
                             result["stored"])
            if read:
                done.append(account.id)
        return done

    app.extensions["tandem_poll_mail"] = poll_mail_once
    if poll_mail:
        def poller():
            last: dict[str, float] = {}
            pause = threading.Event()
            pause.wait(30)  # que arranque la bandeja antes
            while True:
                try:
                    poll_mail_once(time.monotonic(), last)
                except Exception:
                    LOG.exception("Buzón: la lectura automática falló")
                pause.wait(60)

        threading.Thread(target=poller, name="tandem-buzon", daemon=True).start()

    # Lo de la cuenta que ha entrado, con los mismos nombres que usaba la bandeja de una sola cuenta.
    queue = LocalProxy(lambda: g.space.queue)
    crm = LocalProxy(lambda: g.space.crm)
    store = LocalProxy(lambda: g.space.store)
    settings = LocalProxy(lambda: g.space.settings)

    children: list[tuple[subprocess.Popen, bool]] = []

    def spawn(*args: str, lead_id: str = "", label: str = "") -> str:
        """Lanza prospecting_bot.py en segundo plano y apunta la tarea para seguirla en la bandeja.
        Un trabajador de la cola no se apunta si ya hay un proceso con el bloqueo: lo hace ese.
        Devuelve el motivo si no se lanza (vacío si se lanza)."""
        current = space()
        args = list(args)
        if not current.owner:
            if args[0] in ("worker", "analyze"):
                return ACCOUNT_ANALYSIS_MESSAGE
            if args[0] == "run":
                if not (current.env.get("DATAFORSEO_USERNAME") and current.env.get("DATAFORSEO_PASSWORD")):
                    return "Para buscar negocios, pon tu usuario y contraseña de DataForSEO en Ajustes › DataForSEO."
                if not current.settings.get("zones"):
                    return "Añade al menos una zona de búsqueda en Ajustes › Búsqueda."
                if "--no-analyze" not in args:
                    args.append("--no-analyze")
            if args[0] == "review":
                if not current.cli and not api_provider(current.env):
                    return "Para el revisor IA, pon tu clave de Anthropic u OpenAI en Ajustes › Inteligencia artificial."
                if "--no-enqueue" not in args:
                    args.append("--no-enqueue")
            reap()
            if sum(1 for _, owner in children if not owner) >= accounts.max_tasks():
                return "El servidor está ocupado con otras tareas. Prueba otra vez en unos minutos."
        # Sus claves de Ajustes (nunca las del entorno del servidor) y si puede usar las CLI.
        env = accounts.process_env(current.account)
        kind = TASK_KINDS.get(args[0], "")
        if kind and not (kind == "analisis" and any(t["kind"] in ("analisis", "lote") for t in crm.tasks.active())):
            origin = url_for("lead", lead_id=lead_id) if lead_id else url_for("lotes")
            env[tasks.ENV] = str(crm.tasks.create(kind, label, lead_id, origin))
        if spawner:
            spawner(tuple(args))
            return ""
        with current.log_path.open("a", encoding="utf-8") as log:
            children.append((subprocess.Popen(
                [sys.executable, str(common.ROOT / "tools" / "prospecting_bot.py"),
                 "--data-dir", str(current.queue.root.resolve()),
                 "--config", str(current.store.paths["ibiza"].resolve()), *args],
                cwd=common.ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                start_new_session=True), current.owner))
        return ""

    def reap() -> None:
        """Recoge los procesos lanzados que ya terminaron (si no, un proceso muerto parecería vivo)."""
        for child in list(children):
            if child[0].poll() is not None:
                children.remove(child)

    @app.after_request
    def headers(response):
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if response.mimetype == "text/html":
            response.headers["Cache-Control"] = "no-store"
        return response

    def token() -> str:
        if "token" not in session:
            session["token"] = secrets.token_urlsafe(32)
        return session["token"]

    def check_token() -> None:
        sent = request.form.get("token", "")
        expected = session.get("token")
        if not expected or not sent.isascii() or not secrets.compare_digest(sent, expected):
            abort(403)

    @app.before_request
    def gate():
        """Quién ha entrado y su espacio. Sin sesión válida, solo se ven las páginas de entrada."""
        g.account = g.space = None
        if request.endpoint in UPLOAD_ENDPOINTS:
            request.max_content_length = UPLOAD_MAX
        if isinstance(request.routing_exception, SecurityError):
            # Un dominio que no está en TANDEM_TRUSTED_HOSTS: sin rutas, url_for daba un 500.
            return "Este dominio no está permitido (TANDEM_TRUSTED_HOSTS).", 400
        uid = session.get("uid")
        account = accounts.get(uid) if isinstance(uid, str) else None
        if uid and (account is None or not account.active or session.get("ver") != account.session_version):
            session.clear()
            account = None
        if account is not None:
            g.account = account
            g.space = space_for(account)
        elif request.endpoint not in PUBLIC:
            if request.method == "GET":
                target = request.full_path.rstrip("?")
                return redirect(url_for("entrar", next=target) if target not in ("/", "") else url_for("entrar"))
            return redirect(url_for("entrar"), code=303)
        return None

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_exc):
        """Adjuntos que se pasan: vuelve al mensaje con el aviso en vez de una página de error."""
        if g.get("account") is None or request.endpoint not in UPLOAD_ENDPOINTS:
            return "La petición es demasiado grande.", 413
        flash(f"No se ha guardado nada: los adjuntos pasan de {size_label(ATTACH_MAX_BYTES)} entre todos. "
              "Para algo más grande, mejor un enlace.")
        args = request.view_args or {}
        if "thread_id" in args:
            return redirect(url_for("hilo", thread_id=args["thread_id"]) + "#responder", code=303)
        msg = space().crm.message(args.get("message_id") or 0)
        thread = space().crm.thread(msg["thread_id"]) if msg else None
        if not thread:
            return redirect(url_for("hoy"), code=303)
        return redirect(url_for("lead", lead_id=thread["lead_id"]) + f"#m{msg['id']}", code=303)

    def client_ip() -> str:
        return request.remote_addr or ""

    def sign_in(account) -> None:
        session.clear()
        session.permanent = True
        session["uid"] = account.id
        session["ver"] = account.session_version
        token()

    def counts() -> dict:
        follow = crm.followups(0)
        replied = [t for t in crm.threads("replied") if t["last_direction"] == "in"]
        ready = [d for d in crm.outbox() if d["to_addr"] and not d["suppressed"]]
        first, total = crm.sent_today()
        return {"enviar": len(ready), "seguimientos": len(follow["vencidos"]) + len(follow["hoy"]),
                "conversaciones": len(replied), "sent_today": total, "first_today": first,
                "limits": crm.limits(), "jobs": crm.pending_jobs()}

    def brand_sub() -> str:
        """«Prospección · Ibiza»: la región de la cuenta (search.region) o su única zona."""
        region = str((settings.get("search") or {}).get("region") or "").strip()
        zones = list(settings.get("zones") or {})
        place = region or (zones[0] if len(zones) == 1 else "")
        return "Prospección" + (f" · {place}" if place else "")

    @app.context_processor
    def globals_():
        current = g.get("space")
        if current is None:  # páginas de entrada
            return {"token": token(), "account": None}
        cfg = current.mail_cfg
        return {"sheets": SHEETS, "nav": ADMIN_NAV if current.account.admin else NAV, "icons": ICONS, "token": token(),
                "stages": STAGES, "account": current.account, "owner": current.owner, "brand_sub": brand_sub(),
                "stage_tones": STAGE_TONES, "ai_tones": AI_TONES, "thread_filters": THREAD_FILTERS,
                "thread_labels": THREAD_LABELS, "thread_tones": THREAD_TONES, "outcome_tones": OUTCOME_TONES, "outcomes": OUTCOMES, "briefing_outcomes": briefing.OUTCOMES, "verdicts": VERDICTS,
                "ai_labels": AI_LABELS, "band_labels": BAND_LABELS, "thresholds": current.thresholds,
                "mail_ready": current.transport is not None,
                "test_mode": bool(cfg and cfg.test_to), "mail_from": cfg.from_email if cfg else "",
                "mail_senders": current.senders, "mail_paused": current.crm.paused_senders(),
                "signature_labels": sequence.SIGNATURE_LABELS, "manual_draft": MANUAL, "cli_allowed": current.cli,
                "can_analyze": current.owner,
                "analysis_off": "El análisis completo todavía solo está en la cuenta principal",
                "fmt": fmt_time, "ago": ago, "angle_text": angle_text, "phone_kind": phones.kind, "phone_pretty": phones.pretty,
                "social_pretty": social.pretty, "social_label": social.network_label, "manual_label": manual_label,
                "manual_channels": sequence.MANUAL_CHANNELS, "channel_labels": sequence.CHANNEL_LABELS,
                "attach_accept": ",".join(sorted(ATTACH_EXTENSIONS)),
                "plain": prospect_context.plain, "verdict_labels": prospect_context.VERDICTS,
                "attach_limits": f"Hasta {ATTACH_MAX_FILES} archivos y {size_label(ATTACH_MAX_BYTES)} entre todos.",
                "objective_label": lambda key: str(sequence.objective(crm.cfg, key)[1].get("label") or key), "pct": lambda part, whole: max(0, min(100, round(100 * part / whole))) if whole else 0}

    def next_url(default: str) -> str:
        """Vuelve a la página que envió el formulario, solo si es de esta misma bandeja."""
        target = request.form.get("next", "")
        if target.startswith("/") and not target.startswith("//") and "\\" not in target:
            return target
        return default

    def lead_context(lead_id: str) -> dict | None:
        """Lo que enseñan la ficha y el panel lateral de un prospecto."""
        card = queue.card(lead_id)
        if card is None:
            return None
        business, review = card["business"], card["review"]
        business["listing_url"] = website_url(business.get("listing_url") or "")
        review["website"] = website_url(review.get("website") or "")
        captures = {kind: url_for("capture", path=f"{lead_id}/{review['capture_id']}/{kind}-fold.png")
                    for kind in review.get("screenshots") or [] if review.get("capture_id")}
        return {"card": card, "business": business, "review": review, "lead": review.get("lead") or {},
                "captures": captures, "ai": crm.review(lead_id), "contacts": crm.contacts(lead_id),
                "thread": crm.current_thread(lead_id)}

    def fmt_time(iso: str | None, with_time: bool = True) -> str:
        when = crm.local(iso) if iso and "T" in iso else None
        if when is None:
            return iso[8:10] + "/" + iso[5:7] if iso and len(iso) >= 10 else ""
        return when.strftime("%d/%m %H:%M" if with_time else "%d/%m/%Y")

    def ago(iso: str | None) -> str:
        """Hace cuánto, como en Linear: «hace 5 min», «hace 3 h», «hace 2 d» o la fecha."""
        when = crm.local(iso) if iso and "T" in iso else None
        if when is None:
            return fmt_time(iso)
        seconds = (datetime.now(when.tzinfo) - when).total_seconds()
        if seconds < 60:
            return "ahora"
        if seconds < 3600:
            return f"hace {int(seconds // 60)} min"
        if seconds < 86400:
            return f"hace {int(seconds // 3600)} h"
        if seconds < 7 * 86400:
            return f"hace {int(seconds // 86400)} d"
        return when.strftime("%d/%m")

    def page(name: str, sheet: str, **context):
        reap()
        pause = crm.analysis_pause()
        taskbar = bool(crm.tasks.recent(seconds=TASK_SHOWN_TOP)) or bool(pause and pause["pending"])
        return render_template(name, sheet=sheet, tabs=counts(), taskbar=taskbar, **context)

    # --- tareas en segundo plano -----------------------------------------------------

    def lead_analysis(lead_id: str) -> list[dict]:
        """El análisis completo de una ficha, como tarea: va por la cola, no por una tarea propia."""
        jobs = [j for j in crm.jobs(limit=200) if j["lead_id"] == lead_id and j["latest"]]
        if not jobs:
            return []
        job = jobs[0]
        finished = job["status"] in ("done", "failed")
        if finished and tasks._age(job["finished_at"]) > TASK_SHOWN_HERE:
            return []
        steps = analysis_progress(job["slug"])["steps"] if SLUG_PATTERN.fullmatch(job["slug"] or "") else []
        queued = [j for j in crm.jobs(limit=200) if j["status"] == "queued"]
        pause = crm.analysis_pause() if job["status"] == "queued" else None
        if pause:
            # Encolado detrás de un fallo sin resolver: no empieza hasta que se reintente o se salte.
            return [{"id": f"job{job['id']}", "kind": "analisis", "label": "Análisis completo", "lead_id": lead_id,
                     "origin": url_for("analysis_queue"), "status": "paused", "active": False,
                     "status_label": tasks.STATUS["paused"], "step": "", "done": None, "total": None, "percent": None,
                     "elapsed": None, "summary": "En cola, pero no empieza todavía. " + pause_message(pause), "error": ""}]
        if job["status"] == "queued":
            position = next((i for i, j in enumerate(sorted(queued, key=lambda j: j["id"]), 1) if j["id"] == job["id"]), 1)
            step = "Esperando turno en la cola" + (f" ({position}º)" if len(queued) > 1 else "")
        elif job["status"] == "running":
            step = (steps[-1] if steps else "Empezando") + f" · {len(steps)} pasos hechos"
        else:
            step = ""
        active = not finished
        return [{"id": f"job{job['id']}", "kind": "analisis", "label": "Análisis completo", "lead_id": lead_id,
                 "origin": url_for("lead", lead_id=lead_id), "status": job["status"], "active": active,
                 "status_label": tasks.STATUS.get(job["status"], job["status"]), "step": step, "done": None, "total": None,
                 "percent": None, "elapsed": int(tasks._age(job["started_at"] or job["created_at"]) if active else
                                                 max(0.0, tasks._age(job["started_at"]) - tasks._age(job["finished_at"]))),
                 "summary": job.get("note") or ("Análisis terminado: el informe y el borrador están en la ficha."
                                                if job["status"] == "done" else ""),
                 "error": job["error"] or ""}]

    def with_detail(rows: list[dict]) -> list[dict]:
        """Añade el paso del análisis en curso a la tarea que lo está haciendo (cola o lote)."""
        running = next((j for j in crm.jobs(limit=20) if j["status"] == "running"), None)
        steps = analysis_progress(running["slug"])["steps"] if running and SLUG_PATTERN.fullmatch(running["slug"] or "") else []
        for row in rows:
            row.setdefault("detail", "")
            if steps and row["active"] and (row["step"] or "").startswith("Análisis completo"):
                row["detail"] = f"{steps[-1]} ({len(steps)} pasos hechos)"
            if not row.get("origin"):
                row["origin"] = url_for("lead", lead_id=row["lead_id"]) if row.get("lead_id") else url_for("lotes")
        return rows

    def pause_row() -> list[dict]:
        """La cola de análisis en pausa con trabajos esperando, como una tarea que no se va hasta resolverla."""
        pause = crm.analysis_pause()
        if not pause or not pause["pending"]:
            return []
        waiting = f"{pause['pending']} esperando"
        return [{"id": "pausa", "kind": "analisis", "label": "Cola de análisis", "lead_id": "",
                 "origin": url_for("analysis_queue"), "status": "paused", "active": False,
                 "status_label": tasks.STATUS["paused"], "step": f"{waiting} · falló {pause['name']}", "done": None,
                 "total": None, "percent": None, "elapsed": None, "started_at": pause["since"],
                 "summary": f"{waiting}. " + pause_message(pause), "error": ""}]

    def task_rows(lead_id: str = "", here: bool = False) -> list[dict]:
        if lead_id:
            rows = lead_analysis(lead_id) + crm.tasks.recent(lead_id=lead_id, seconds=TASK_SHOWN_HERE, limit=5)
        else:
            recent = crm.tasks.recent(general=True, seconds=TASK_SHOWN_HERE, limit=5) if here else \
                crm.tasks.recent(seconds=TASK_SHOWN_TOP, limit=10)
            paused = pause_row()
            # Mientras la cola siga en pausa, la fila de la pausa sustituye a los avisos de pausa de cada intento.
            rows = paused + [r for r in recent if not (paused and r["status"] == "paused")]
        order = {"running": 0, "queued": 0, "paused": 1}
        return with_detail(sorted(rows, key=lambda r: 0 if r["active"] else order.get(r["status"], 2)))

    @app.get("/tareas/barra")
    def task_bar():
        reap()
        lead_id = request.args.get("lead", "")
        if lead_id and queue.card(lead_id) is None:
            abort(404)
        here = bool(lead_id) or request.args.get("sitio") == "1"
        rows = task_rows(lead_id, here)
        active = any(r["active"] for r in rows)
        response = make_response(render_template("crm/tareas_barra.html", rows=rows, here=here, active=active,
                                                 refresh=TASK_REFRESH if active else 0))
        response.headers["Content-Security-Policy"] = TASK_CSP
        return response

    @app.get("/tareas")
    def tareas():
        reap()
        rows = with_detail(pause_row() + crm.tasks.recent(limit=40))
        log_path = space().log_path
        try:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
        except OSError:
            lines = []
        return page("crm/tareas.html", "lotes", rows=rows, log_lines=lines, log_name=log_path.name,
                    refresh=TASK_REFRESH * 2 if any(r["active"] for r in rows) else 0)

    # --- hojas -------------------------------------------------------------------

    @app.get("/")
    def hoy():
        return page("crm/hoy.html", "hoy", suggestions=crm.suggestions(), kpis=crm.kpis(),
                    last_lot=crm.last_run("lote"), pipe=pipeline(crm.lead_rows()))

    @app.get("/prospectos")
    def prospectos():
        rows = crm.lead_rows()
        stage = request.args.get("etapa", "")
        sector = request.args.get("sector", "")
        web = request.args.get("web", "")
        email = request.args.get("email", "")
        query = request.args.get("q", "").strip().lower()
        show_all = request.args.get("todo") == "1"
        phase = request.args.get("fase", "")
        if (stage and stage not in STAGES) or (phase and phase not in PHASE_STAGES):
            abort(404)
        if stage:
            rows = [r for r in rows if r["stage"] == stage]
        elif phase:
            rows = [r for r in rows if r["stage"] in PHASE_STAGES[phase]]
        elif not show_all:  # el embudo y lo que descartó la IA (por si rescatas algo); nada cerrado
            rows = [r for r in rows if r["stage"] not in CLOSED_STAGES or r["stage"] == "descartado_ia"]
        if sector:
            rows = [r for r in rows if (r["sector"] or "") == sector]
        if web:
            rows = [r for r in rows if (r["web_status"] or "") == web]
        if email == "con":
            rows = [r for r in rows if r["email"]]
        elif email == "sin":
            rows = [r for r in rows if not r["email"]]
        if query:
            rows = [r for r in rows if query in " ".join(str(r[k] or "") for k in ("name", "email", "category", "town")).lower()]
        sort = request.args.get("orden", "puntos")
        if sort not in SORTS:
            sort = "puntos"
        desc = request.args.get("dir", "desc") != "asc"
        rows.sort(key=SORTS[sort], reverse=desc)
        number = request.args.get("pagina", 1, type=int)
        pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
        number = min(max(1, number), pages)
        all_rows = crm.lead_rows()
        stage_counts = {key: sum(1 for r in all_rows if r["stage"] == key) for key in STAGES}
        sectors = sorted({r["sector"] for r in all_rows if r["sector"]})
        args = {k: v for k, v in request.args.items() if k not in ("orden", "dir", "pagina", "sel") and v}
        shown = rows[(number - 1) * PAGE_SIZE: number * PAGE_SIZE]
        # Panel lateral: el prospecto elegido (?sel=) o, si no hay, el primero de la lista con ficha.
        sel = request.args.get("sel", "")
        if not LEAD_PATTERN.fullmatch(sel):
            sel = next((r["id"] for r in shown if r["assessed"]), "")
        selected = lead_context(sel) if sel else None
        if selected:
            selected["row"] = next((r for r in all_rows if r["id"] == sel), {})
        return page("crm/prospectos.html", "prospectos", rows=shown, total=len(rows), offset=(number - 1) * PAGE_SIZE,
                    number=number, pages=pages, sort=sort, desc=desc, args=args, stage=stage, phase=phase,
                    sector=sector, web=web, email=email, query=request.args.get("q", ""), show_all=show_all,
                    stage_counts=stage_counts, sectors=sectors, pipe=pipeline(all_rows), sel=sel if selected else "",
                    selected=selected, here=request.full_path.rstrip("?"))

    @app.get("/enviar")
    def enviar():
        return page("crm/enviar.html", "enviar", drafts=crm.outbox())

    @app.get("/seguimientos")
    def seguimientos():
        return page("crm/seguimientos.html", "seguimientos", buckets=crm.followups(7))

    @app.get("/conversaciones")
    def conversaciones():
        status = request.args.get("estado", "")
        if status not in THREAD_FILTERS:
            abort(404)
        return page("crm/conversaciones.html", "conversaciones", threads=crm.threads(status), status=status)

    @app.get("/enviados")
    def enviados():
        return page("crm/enviados.html", "enviados", messages=crm.sent())

    @app.get("/lotes")
    def lotes():
        current = space()
        boxes = current.receiving
        states = [(cfg, sync_status(crm, cfg)) for cfg in boxes]
        read = [state["at"] for _, state in states if state["at"]]
        # La lectura más antigua: si un buzón lleva tiempo sin leerse, que se vea.
        synced_at = min(read) if len(read) == len(states) and read else ""
        failed = [(cfg, state["error"]) for cfg, state in states if state["error"] and state["error_at"] > state["at"]]
        sync_error = " ".join((f"{cfg.from_email}: {error}" if len(states) > 1 else error) for cfg, error in failed)
        writer = crm.cfg.get("writer") or {}
        autopilot = settings.get("autopilot") or {}
        env = current.env
        search_file, outreach_file = ("config/ibiza.yaml", "config/outreach.yaml") if current.owner else \
            ("Ajustes › Inteligencia artificial", "Ajustes › Inteligencia artificial")
        models = [
            ("Revisor IA", "decide qué merece el análisis completo" if current.owner else "decide qué merece la pena",
             f"reviewer.model ({search_file})",
             role_model("REVIEWER", str((settings.get("reviewer") or {}).get("model") or ""), env=env)),
            ("Análisis completo", "triaje, valoración y secuencia de emails", f"autopilot.model ({search_file})",
             role_model("ANALYSIS", str(autopilot.get("model") or ""), str(autopilot.get("effort") or ""), env=env)),
            ("Redactar y sugerir respuestas", "«Redactar con IA» en la ficha y «Sugerir respuesta» en las conversaciones",
             f"writer.model ({outreach_file})", role_model("WRITER", str(writer.get("model") or ""), env=env)),
            ("Valoración visual", "mira las capturas durante el escaneo", f"vision.model ({search_file})",
             role_model("VISION", str((settings.get("vision") or {}).get("model") or ""), env=env)),
        ]
        if not current.owner:
            models = [m for m in models if m[0] != "Análisis completo"]
        sectors = sorted((settings.get("sectors") or {}).items(), key=lambda item: (item[1].get("tier", "C"), item[0]))
        lot = settings.get("lot") or {}
        unscanned = queue.unscanned()
        below = int(lot.get("discover_below", DISCOVER_BELOW) or 0)
        return page("crm/lotes.html", "lotes", **analysis_queue_context(), runs=crm.runs(), events=crm.events(limit=40),
                    sync=synced_at, can_sync=bool(boxes), models=models,
                    sync_error=sync_error, sync_every=sync_minutes(crm.cfg),
                    lot=lot, zones=list(settings.get("zones") or {}), sector_list=sectors,
                    unscanned=unscanned, will_discover=not below or unscanned < below,
                    reviewer=settings.get("reviewer") or {}, here_live=bool(task_rows(here=True)))

    def analysis_queue_context() -> dict:
        jobs = crm.jobs()
        for job in jobs:
            slug = job["slug"]
            if job["latest"] and job["status"] in ("queued", "running", "failed") and SLUG_PATTERN.fullmatch(slug or ""):
                job["progress"] = analysis_progress(slug)
        return {"jobs": jobs, "pending": crm.pending_jobs(), "paused_job": crm.paused_analysis()}

    @app.get("/lotes/analisis")
    def analysis_queue():
        return page("crm/analysis_queue.html", "lotes", **analysis_queue_context(), here_live=bool(task_rows(here=True)))

    @app.post("/lotes/analisis")
    def resume_analysis_queue():
        check_token()
        action = request.form.get("accion")
        if action not in ("procesar", "saltar", "reintentar"):
            abort(400)
        if not space().owner:
            flash(ACCOUNT_ANALYSIS_MESSAGE)
        elif action == "procesar" and crm.paused_analysis():
            flash("Elige si quieres saltar o reintentar el análisis que falló.")
        else:
            if action != "procesar":
                job_id = request.form.get("trabajo", type=int)
                if job_id is None or not crm.resume_analysis_queue(job_id, retry=action == "reintentar"):
                    flash("La cola ha cambiado. Revisa su estado antes de seguir.")
                    return redirect(url_for("analysis_queue"), code=303)
            if crm.pending_jobs():
                flash(spawn("worker", "--wait") or {"procesar": "Cola de análisis lanzada.",
                       "saltar": "Cola reanudada. El análisis fallido queda en el historial.",
                       "reintentar": "Cola reanudada. Se empieza por el análisis que falló."}[action])
            elif action == "saltar":
                flash("El análisis fallido queda en el historial.")
        return redirect(url_for("analysis_queue"), code=303)

    # --- ficha -------------------------------------------------------------------

    @app.get("/lead/<lead_id>")
    def lead(lead_id: str):
        if not LEAD_PATTERN.fullmatch(lead_id):
            abort(404)
        card = queue.card(lead_id)
        if card is None:
            abort(404)
        # prospects/ es de la cuenta principal: las demás no leen ni importan nada de ahí.
        own_analysis = bool(card["analysis"]) and space().owner
        if own_analysis and card["analysis"]["status"] == "done":
            crm.sync_draft(lead_id, card["analysis"]["slug"])
        context = lead_context(lead_id)
        card, thread = context["card"], context["thread"]
        messages = crm.messages(thread["id"]) if thread else []
        for msg in messages:
            if msg["direction"] == "out" and msg["status"] in ("draft", "failed"):
                decorate(msg, thread)
        analysis_html = None
        analysis_draft = None
        if own_analysis:
            path = analysis_file(card["analysis"]["slug"])
            if path:
                analysis_html = render_markdown(path.read_text(encoding="utf-8"))
            if thread and thread["status"] == "draft" and thread["draft_file"] == MANUAL and card["analysis"].get("slug"):
                found = sequence.latest_draft(card["analysis"]["slug"])
                analysis_draft = found.name if found else None
        row = next((r for r in crm.lead_rows() if r["id"] == lead_id), {})
        context["lead_live"] = bool(task_rows(lead_id))
        context.update(briefing_context(lead_id, thread, card["business"].get("name") or ""))
        context["known"] = prospect_known(card, context["ai"], thread, messages) if thread else None
        return page("crm/lead.html", "prospectos", **context, messages=messages, analysis_html=analysis_html,
                    events=crm.events(lead_id), stage=row.get("stage", ""), row=row, analysis_draft=analysis_draft,
                    here=request.full_path.rstrip("?"), default_channel=crm.default_channel(lead_id),
                    profiles=crm.lead_profiles(lead_id), channel_ready=crm.channel_ready(lead_id),
                    max_instructions=MAX_INSTRUCTIONS, objective_options=objective_options(),
                    default_objective=sequence.objective(crm.cfg)[0], **composer(thread))

    def objective_options() -> list[tuple[str, str, str]]:
        """(clave, nombre, para qué) de cada objetivo de config/outreach.yaml."""
        return [(key, str(item.get("label") or key), " ".join(str(item.get("goal") or "").split()))
                for key, item in sequence.objectives(crm.cfg).items()]

    def decorate(msg: dict, thread: dict) -> None:
        """Lint, vista previa y, en WhatsApp y redes, lo que impide abrirlo (el chat se abre fuera de la bandeja)."""
        msg["hard"], msg["soft"] = crm.lint_problems(msg)
        msg["preview"] = crm.preview(msg["id"])
        msg["empty"] = bool(msg["step"] and msg["step"] > 1 and not (msg["body"] or "").strip())
        if msg["empty"]:  # hueco de un seguimiento aún sin redactar: no se envía, pero no es un error que marcar
            msg["hard"], msg["soft"] = [], []
        if msg["kind"] in sequence.MANUAL_CHANNELS:
            msg["blocked"] = crm.check_manual(msg, thread, msg["preview"]["to"]) + msg["hard"]
            msg["soft"] = crm.manual_warnings(msg["kind"], msg["preview"]["to"]) + msg["soft"]
        else:
            msg["hard"] = crm.discarded_problem(thread) + msg["hard"]
            if msg["direction"] == "out" and msg["status"] in ("draft", "failed"):
                msg["sender"] = crm.sender_choice(thread, space().senders)

    def composer(thread: dict | None) -> dict:
        """Lo que necesita el cuadro «Escribir» de una conversación (ficha e hilo). En WhatsApp y redes no
        hay: la conversación sigue en el móvil o en la red."""
        if not thread or thread["status"] == "draft" or channel_of(thread) in sequence.MANUAL_CHANNELS:
            return {"draft": None, "reply": None}
        draft = crm.reply_draft(thread["id"])
        reply = crm.reply_defaults(thread)
        reply["sender"] = crm.sender_choice(thread, space().senders)
        if draft:
            draft["attachments"] = crm.attachments(draft["id"])
            draft["hard"], draft["soft"] = crm.lint_problems(draft)
            draft["preview"] = crm.preview(draft["id"])
            reply.update(to=draft["to_addr"] or reply["to"], subject=draft["subject"] or reply["subject"],
                         signature=reply["signature"] if draft.get("signature") is None else draft["signature"])
        return {"draft": draft, "reply": reply}

    @app.post("/lead/<lead_id>/preparar")
    def prepare(lead_id: str):
        """Primer mensaje sin análisis completo, por email, WhatsApp o redes: en blanco («Escribirlo yo»),
        redactado con IA (con indicaciones opcionales) o, en WhatsApp, la versión que dejó el análisis.

        Sin canal elegido: el primero de writer.channels con dirección publicada (ver CRM.default_channel).
        `reemplazar` deja sustituir la secuencia del análisis (sigue en su archivo y se puede recuperar)."""
        check_token()
        if not LEAD_PATTERN.fullmatch(lead_id):
            abort(404)
        card = queue.card(lead_id) or abort(404)
        mode = request.form.get("modo")
        channel = request.form.get("canal") or crm.default_channel(lead_id)
        objective = request.form.get("objetivo", "").strip().lower()
        if mode not in ("manual", "ia", "version_wa") or channel not in sequence.CHANNELS:
            abort(400)
        if objective and objective not in sequence.objectives(crm.cfg):
            abort(400)
        instructions = " ".join(request.form.get("indicaciones", "").split())[:MAX_INSTRUCTIONS]
        replace = request.form.get("reemplazar") == "1"
        ai = crm.review(lead_id)
        slug = (card.get("analysis") or {}).get("slug") or ""
        angle = (ai or {}).get("hook") or ""
        what = {"whatsapp": "WhatsApp", "social": "Mensaje por redes"}.get(channel, "Email 1")
        try:
            if mode == "manual":
                crm.start_draft(lead_id, slug, angle=angle, note="Escrito a mano en la bandeja.", channel=channel,
                                replace=replace, objective=objective)
                flash(f"{what} en blanco listo. " + ("La línea final se añade sola." if channel in sequence.MANUAL_CHANNELS
                                                     else "Escribe el asunto y el cuerpo. La firma y el pie se añaden al enviar."))
            elif mode == "version_wa":
                thread = crm.current_thread(lead_id)
                if not thread or not (thread["whatsapp"] or "").strip():
                    raise CRMError("El análisis no dejó versión WhatsApp.")
                crm.start_draft(lead_id, slug, body=thread["whatsapp"], note="Versión WhatsApp del análisis.",
                                angle=thread["angle"] or angle, channel="whatsapp", replace=True,
                                objective=thread["objective"] or "")
                flash("Ahora el borrador es el WhatsApp del análisis. Los emails siguen en su archivo.")
            else:
                options = {"channel": channel, "instructions": instructions, "objective": objective}
                if drafter:
                    result = drafter(card, ai, **options)
                else:
                    import first_email
                    writer = crm.cfg.get("writer") or {}
                    thread = crm.current_thread(lead_id)
                    known = prospect_known(card, ai, thread, crm.messages(thread["id"]) if thread else [])
                    result = first_email.draft(card, ai, crm.cfg, default=str(writer.get("model") or ""),
                                               cli_model=str(writer.get("cli_model") or "sonnet"),
                                               profile=store.read_profile(), env=space().env, known=known, **options)
                note = result.get("note", "") + (f" · Indicaciones: {instructions}" if instructions else "")
                crm.start_draft(lead_id, slug, result.get("subjects") or [], result["body"], note[:900], angle,
                                channel=channel, replace=replace, objective=objective, instructions=instructions)
                skipped = str(result.get("skipped") or "").strip()
                flash(f"{what} redactado con IA. Revísalo entero antes de enviar: el lint marca lo que no puede salir."
                      + (f" De tus indicaciones ha dejado fuera: {skipped}" if skipped else ""))
        except CRMError as exc:
            flash(str(exc))
        except Exception as exc:  # el modelo puede fallar: la ficha sigue disponible
            flash(f"No se pudo redactar con IA: {exc}"[:300])
        return redirect(url_for("lead", lead_id=lead_id) + "#secuencia", code=303)

    @app.post("/lead/<lead_id>/importar")
    def import_sequence(lead_id: str):
        """Sustituye el email preparado en la bandeja por la secuencia que dejó el análisis."""
        check_token()
        card = queue.card(lead_id) or abort(404)
        slug = (card.get("analysis") or {}).get("slug") or ""
        if slug and space().owner and crm.sync_draft(lead_id, slug, force=True):
            flash("Secuencia del análisis cargada en lugar de tu borrador.")
        else:
            flash("No hay una secuencia del análisis que cargar.")
        return redirect(url_for("lead", lead_id=lead_id) + "#secuencia", code=303)

    @app.post("/lead/<lead_id>/decision")
    def decision(lead_id: str):
        check_token()
        action = request.form.get("decision")
        if action not in DECISIONS:
            abort(400)
        if not queue.decide(lead_id, action):
            abort(404)
        thread = crm.current_thread(lead_id)
        draft = bool(thread and thread["status"] == "draft")
        flash({"interested": "Guardado como «Me interesa».", "later": "Guardado para después.",
               "discarded": "Descartado. Su borrador sale de «Para enviar» y se guarda por si cambias de idea."
               if draft else "Descartado.",
               "pending": "Ha vuelto a pendiente."}[action])
        return redirect(next_url(url_for("lead", lead_id=lead_id)), code=303)

    def briefing_context(lead_id: str, thread: dict | None, name: str) -> dict:
        """El briefing de la ficha: cuando la conversación está en «Interesado», «Boceto» o «Ganado», o ya
        hay algo apuntado (así no se pierde de vista si luego cambia el estado)."""
        saved = crm.briefing(lead_id)
        outcome = (thread or {}).get("outcome") or ""
        if outcome not in briefing.OUTCOMES and not (saved["answers"] or saved["notes"]):
            return {"brief": None, "brief_error": ""}
        try:
            sections = briefing.load()
        except briefing.BriefingError as exc:
            return {"brief": None, "brief_error": str(exc)}
        if not sections:
            return {"brief": None, "brief_error": "No hay preguntas: config/briefing.yaml no está o está vacío."}
        view = briefing.state(sections, saved, name)
        view["focus"] = briefing.focus(view, outcome)
        return {"brief": view, "brief_error": ""}

    def prospect_known(card: dict, ai: dict | None, thread: dict | None, messages: list[dict]) -> dict:
        """Lo que se sabe del negocio para escribirle (prospect_context): lo leen las IAs que redactan y se enseña
        junto al cuadro de escribir. El análisis (prospects/) solo en la cuenta principal."""
        slug = ""
        if space().owner:
            slug = (card.get("analysis") or {}).get("slug") or (thread or {}).get("slug") or ""
        view = briefing_context(card["id"], thread, (card.get("business") or {}).get("name") or "")["brief"]
        return prospect_context.build(card, ai, thread, messages, slug=slug,
                                      briefing=view["summary_text"] if view else "", today=crm.today())

    @app.post("/lead/<lead_id>/briefing")
    def guardar_briefing(lead_id: str):
        """Respuestas y notas del briefing. Solo se guardan en la bandeja: no se envía nada."""
        check_token()
        if not LEAD_PATTERN.fullmatch(lead_id):
            abort(404)
        card = queue.card(lead_id) or abort(404)
        try:
            sections = briefing.load()
        except briefing.BriefingError as exc:
            flash(f"No se ha guardado: {exc}")
            return redirect(url_for("lead", lead_id=lead_id) + "#briefing", code=303)
        before = crm.briefing(lead_id)
        answers = briefing.clean(sections, request.form, before["answers"])
        notes = briefing.clean_notes(request.form.get("notas", ""))
        view = briefing.state(sections, {"answers": answers, "notes": notes}, card["business"].get("name") or "")
        done = briefing.progress(view)
        if crm.save_briefing(lead_id, answers, notes, f"Briefing guardado: {done}."):
            flash(f"Briefing guardado: {done}.")
        else:
            flash("El briefing no tenía cambios.")
        return redirect(url_for("lead", lead_id=lead_id) + "#briefing", code=303)

    @app.post("/lead/<lead_id>/analizar")
    def analyze(lead_id: str):
        check_token()
        if queue.card(lead_id) is None:
            abort(404)
        if not space().owner:
            flash(ACCOUNT_ANALYSIS_MESSAGE)
        elif crm.enqueue(lead_id, "manual"):
            pause = crm.analysis_pause()
            if pause:  # el trabajador no haría nada: se explica en vez de lanzarlo
                flash("Análisis completo en cola, pero no empieza todavía. " + pause_message(pause))
            else:
                flash(spawn("worker") or "Análisis completo en cola: aquí debajo ves por dónde va.")
        else:
            flash("Ya estaba en cola o tiene un fallo pendiente de resolver en Lotes.")
        return redirect(url_for("lead", lead_id=lead_id), code=303)

    @app.post("/lead/<lead_id>/revisar")
    def ai_review(lead_id: str):
        check_token()
        if queue.card(lead_id) is None:
            abort(404)
        reason = spawn("review", "--lead", lead_id, "--no-enqueue", lead_id=lead_id,
                       label=f"Revisor IA · {queue.card(lead_id)['business'].get('name') or lead_id}")
        flash(reason or "Revisor IA lanzado: aquí debajo ves cómo va.")
        return redirect(url_for("lead", lead_id=lead_id), code=303)

    @app.post("/lead/<lead_id>/web")
    def set_website(lead_id: str):
        """La web buena del negocio cuando el escaneo no la encontró o se quedó con otra (p. ej. su Facebook).
        Se guarda aparte de la de Google (un lote nuevo no la pisa) y se vuelve a escanear la ficha."""
        check_token()
        if not LEAD_PATTERN.fullmatch(lead_id):
            abort(404)
        card = queue.card(lead_id) or abort(404)
        raw = "" if request.form.get("volver") else request.form.get("web", "").strip()
        url = website_url(raw) if raw else ""
        if raw and (not url or is_directory(url) or social.parse(url)):
            flash("Eso no parece la web propia del negocio. Pon su dirección (p. ej. cocibiza.com); "
                  "Instagram, Facebook y portales no cuentan como web.")
            return redirect(url_for("lead", lead_id=lead_id) + "#datos", code=303)
        if not raw and not (request.form.get("volver") and card["business"].get("manual_url")):
            flash("Escribe la dirección de su web.")
            return redirect(url_for("lead", lead_id=lead_id) + "#datos", code=303)
        queue.set_website(lead_id, url)
        name = card["business"].get("name") or lead_id
        reason = spawn("scan", "--lead", lead_id, lead_id=lead_id, label=f"Escaneo de su web · {name}")
        if reason:
            flash(f"Web guardada, pero no se pudo escanear ahora: {reason}")
        elif url:
            flash(f"Web guardada: {url}. La escaneo (capturas, emails y puntuación) y paso el revisor IA; aquí debajo ves "
                  "cómo va.")
        else:
            flash("Vuelve a usarse la web de la ficha de Google. La escaneo de nuevo.")
        return redirect(url_for("lead", lead_id=lead_id), code=303)

    @app.post("/lead/<lead_id>/email")
    def set_email(lead_id: str):
        check_token()
        email = request.form.get("email", "").strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", email):
            flash("Esa dirección no parece válida.")
            return redirect(url_for("lead", lead_id=lead_id), code=303)
        source = request.form.get("source", "").strip()[:300] or "añadido a mano"
        crm.save_contacts(lead_id, [{"email": email, "kind": "manual", "source_url": source, "how": "manual"}]
                          + [c for c in crm.contacts(lead_id) if c["email"] != email])
        thread = crm.current_thread(lead_id)
        if thread and thread["status"] == "draft" and channel_of(thread) == "email":
            for msg in crm.messages(thread["id"]):
                if msg["step"] == 1 and msg["status"] in ("draft", "failed"):
                    crm.save_draft(msg["id"], email, msg["subject"] or "", msg["body"] or "")
        flash(f"Email de contacto: {email}.")
        return redirect(url_for("lead", lead_id=lead_id), code=303)

    # --- borradores y envío -------------------------------------------------------

    def back_to(msg: dict) -> str:
        thread = crm.thread(msg["thread_id"])
        if request.form.get("next") == "hilo":
            return url_for("hilo", thread_id=thread["id"])
        return url_for("lead", lead_id=thread["lead_id"]) + f"#m{msg['id']}"

    def uploaded() -> list[tuple[str, bytes]]:
        """Archivos del campo «adjuntos» del formulario (los vacíos sin nombre son el campo sin usar)."""
        return [(f.filename, f.read()) for f in request.files.getlist("adjuntos") if f and f.filename]

    def attach_changes(message_id: int) -> str:
        """Quita el adjunto del botón pulsado («quitar_adjunto») y guarda los nuevos. Devuelve qué ha cambiado."""
        notes = []
        remove = request.form.get("quitar_adjunto", "")
        if remove.isdigit():
            notes.append(f"Adjunto «{crm.remove_attachment(message_id, int(remove))}» quitado.")
        added = crm.add_attachments(message_id, uploaded())
        if added:
            notes.append(f"{'Adjunto' if len(added) == 1 else 'Adjuntos'}: {', '.join(added)}.")
        return " ".join(notes)

    def sent_text(out: dict, current: Space) -> str:
        text = f"Enviado a {out['to']}"
        if len(current.senders) > 1 and out.get("from"):
            text += f" desde {out['from']}"
        if out.get("attachments"):
            text += f" con {len(out['attachments'])} {'adjunto' if len(out['attachments']) == 1 else 'adjuntos'}"
        if current.mail_cfg and current.mail_cfg.test_to:
            text += " (modo prueba: ha ido a tu dirección de prueba)"
        text += "."
        if out.get("forced"):
            text += " Sin restricciones: se saltó " + " ".join(out["forced"])
        return text

    def chosen_sender(thread_id: int) -> None:
        """El buzón elegido en «Desde» (si el formulario lo trae): antes del primer email o, si el de la
        conversación ya no está, con cuál seguirla."""
        if "desde" in request.form:
            crm.set_sender(thread_id, request.form.get("desde", ""), space().senders)

    def edited(msg: dict) -> str:
        chosen_sender(msg["thread_id"])
        subject = request.form.get("subject_custom", "").strip() or request.form.get("subject", "").strip()
        crm.save_draft(msg["id"], request.form.get("to", msg["to_addr"] or ""), subject or (msg["subject"] or ""),
                       request.form.get("body", msg["body"] or ""))
        return attach_changes(msg["id"])

    @app.post("/mensaje/<int:message_id>/guardar")
    def save_message(message_id: int):
        check_token()
        msg = crm.message(message_id) or abort(404)
        try:
            changes = edited(msg)
            flash(f"Borrador guardado. {changes}".strip())
        except CRMError as exc:
            flash(str(exc))
        return redirect(back_to(msg), code=303)

    @app.post("/mensaje/<int:message_id>/enviar")
    def send_message(message_id: int):
        check_token()
        msg = crm.message(message_id) or abort(404)
        current = space()
        try:
            if "body" in request.form:
                edited(msg)  # lo escrito y los adjuntos se guardan aunque luego no se pueda enviar
            else:
                chosen_sender(msg["thread_id"])
            if current.transport is None:
                flash("Guardado. " + mail_missing())
                return redirect(back_to(msg), code=303)
            out = crm.send(message_id, current.transport, force=request.form.get("sin_restricciones") == "1")
            flash(sent_text(out, current))
        except CRMError as exc:
            flash(f"No se ha enviado: {exc}")
        return redirect(back_to(msg), code=303)

    @app.get("/adjunto/<int:attachment_id>")
    def attachment(attachment_id: int):
        """Descarga un adjunto (de la cuenta que ha entrado: cada una tiene su base de datos y su carpeta)."""
        item = crm.attachment(attachment_id) or abort(404)
        if not item["path"].is_file():
            abort(404)
        response = send_file(item["path"], mimetype=item["mime"] or "application/octet-stream", as_attachment=True,
                             download_name=item["name"], max_age=0)
        response.cache_control.private = True
        return response

    @app.post("/mensaje/<int:message_id>/whatsapp")
    @app.post("/mensaje/<int:message_id>/enviado")
    def manual_sent(message_id: int):
        """Pablo ya lo ha enviado desde su móvil (WhatsApp) o desde su cuenta (Instagram, Facebook). Se
        registra el texto guardado, que es el que llevaba el enlace o el cuadro para copiar (lo que se haya
        tecleado después sin guardar no salió)."""
        check_token()
        msg = crm.message(message_id) or abort(404)
        try:
            out = crm.mark_manual_sent(message_id)
            flash(f"Mensaje por {out['network']} registrado como enviado a {out['shown']}. Cuando contesten, márcalo "
                  "en la conversación.")
        except CRMError as exc:
            flash(f"No se ha registrado: {exc}")
        return redirect(back_to(msg), code=303)

    @app.post("/mensaje/<int:message_id>/redactar")
    def draft_followup(message_id: int):
        """Redacta con IA un seguimiento (email 2 o 3) con lo que ya se le ha escrito, la ficha y, en la cuenta
        principal, el análisis. Sustituye el texto del borrador; enviarlo sigue siendo cosa de Pablo."""
        check_token()
        msg = crm.message(message_id) or abort(404)
        instructions = " ".join(request.form.get("indicaciones", "").split())[:MAX_INSTRUCTIONS]
        try:
            thread = crm.followup_thread(msg)
            card = queue.card(thread["lead_id"])
            if card is None:
                raise CRMError("No existe ese negocio.")
            ai = crm.review(thread["lead_id"])
            history = crm.messages(thread["id"])
            if followup_writer:
                result = followup_writer(card, ai, thread, history, msg, instructions=instructions)
            else:
                import followup_email
                writer = crm.cfg.get("writer") or {}
                current = space()
                # El análisis (prospects/) es de la cuenta principal: las demás no lo leen.
                analysis = followup_email.analysis_text(thread["slug"] or "") if current.owner else ""
                result = followup_email.draft(card, ai, crm.cfg, history, msg["step"], msg["kind"] == "cierre",
                                              default=str(writer.get("model") or ""),
                                              cli_model=str(writer.get("cli_model") or "sonnet"),
                                              objective=thread["objective"] or "", instructions=instructions,
                                              analysis=analysis, profile=store.read_profile(), env=current.env,
                                              known=prospect_known(card, ai, thread, history))
            note = result.get("note", "") + (f" · Indicaciones: {instructions}" if instructions else "")
            crm.write_followup(message_id, result["body"], note[:900])
            skipped = str(result.get("skipped") or "").strip()
            flash(f"Email {msg['step']} redactado con IA. Revísalo antes de enviarlo: el lint marca lo que no puede salir."
                  + (f" De tus indicaciones ha dejado fuera: {skipped}" if skipped else ""))
        except CRMError as exc:
            flash(str(exc))
        except Exception as exc:  # el modelo puede fallar: el borrador sigue como estaba
            flash(f"No se pudo redactar con IA: {exc}"[:300])
        return redirect(back_to(msg), code=303)

    @app.post("/mensaje/<int:message_id>/saltar")
    def skip_message(message_id: int):
        check_token()
        msg = crm.message(message_id) or abort(404)
        try:
            crm.skip(message_id)
            flash("Email saltado: no se enviará.")
        except CRMError as exc:
            flash(str(exc))
        return redirect(back_to(msg), code=303)

    # --- conversaciones -----------------------------------------------------------

    @app.get("/hilo/<int:thread_id>")
    def hilo(thread_id: int):
        thread = crm.thread(thread_id) or abort(404)
        status = request.args.get("estado", "")
        if status not in THREAD_FILTERS:
            abort(404)
        messages = crm.messages(thread_id)
        for msg in messages:
            if msg["direction"] == "out" and msg["status"] in ("draft", "failed") and msg["step"]:
                decorate(msg, thread)
        card = queue.card(thread["lead_id"])
        known = prospect_known(card, crm.review(thread["lead_id"]), thread, messages) if card else None
        return page("crm/hilo.html", "conversaciones", thread=thread, messages=messages, **composer(thread), known=known,
                    moved=crm.moved(thread), max_instructions=MAX_INSTRUCTIONS,
                    pending=[m for m in messages if m["direction"] == "out" and m["status"] == "draft" and m["step"]],
                    can_suggest=True, threads=crm.threads(status), status=status)

    @app.template_global()
    def in_list(threads: list[dict], thread_id: int) -> bool:
        return any(t["id"] == thread_id for t in threads)

    @app.post("/hilo/<int:thread_id>/responder")
    def responder(thread_id: int):
        """Mensaje libre en una conversación: Para, asunto, firma y cuerpo los decides tú."""
        check_token()
        thread = crm.thread(thread_id) or abort(404)
        body = request.form.get("body", "")
        fields = {"subject": request.form.get("subject"), "to": request.form.get("to"),
                  "signature": request.form.get("signature")}
        fields = {k: v for k, v in fields.items() if v is not None}
        back = url_for("hilo", thread_id=thread_id) + "#responder"
        if request.form.get("next") == "lead":
            back = url_for("lead", lead_id=thread["lead_id"]) + "#escribir"
        current = space()
        try:
            # «Quitar» un adjunto guarda el borrador sin enviarlo.
            chosen_sender(thread_id)
            if request.form.get("accion") == "guardar" or "quitar_adjunto" in request.form:
                changes = attach_changes(crm.save_reply_draft(thread_id, body, **fields))
                flash(f"Mensaje guardado como borrador. {changes}".strip())
            elif current.transport is None:
                attach_changes(crm.save_reply_draft(thread_id, body, **fields))
                flash("Guardado. " + mail_missing())
            else:
                out = crm.reply(thread_id, body, current.transport, files=uploaded(), **fields)
                flash(sent_text(out, current))
                back = back.rsplit("#", 1)[0]
        except CRMError as exc:
            flash(f"No se ha enviado: {exc}")
        return redirect(back, code=303)

    @app.get("/mensaje/<int:message_id>/vista")
    def message_html(message_id: int):
        """Versión HTML de un email (la que llevan las firmas HTML), para el iframe de la vista previa."""
        msg = crm.message(message_id) or abort(404)
        html = msg.get("html") if msg["status"] == "sent" else crm.preview(message_id)["html"]
        if not html:
            abort(404)
        return preview_response(html)

    def preview_response(html: str):
        response = make_response(html)
        response.mimetype = "text/html"
        response.headers["Content-Security-Policy"] = PREVIEW_CSP
        return response

    @app.post("/hilo/<int:thread_id>/sugerir")
    def sugerir(thread_id: int):
        """«Redactar con IA» del cuadro «Escribir»: el siguiente mensaje según en qué punto está la conversación
        (responder, retomar tras un silencio, un «ahora no» o un mensaje en frío), con lo que se sabe del negocio
        y las indicaciones de Pablo. Lo deja en el borrador; enviarlo sigue siendo cosa de Pablo."""
        check_token()
        thread = crm.thread(thread_id) or abort(404)
        back = url_for("hilo", thread_id=thread_id) + "#responder"
        if request.form.get("next") == "lead":
            back = url_for("lead", lead_id=thread["lead_id"]) + "#escribir"
        if channel_of(thread) in sequence.MANUAL_CHANNELS:
            flash(f"Esta conversación va por {manual_label(channel_of(thread), thread['to_addr'] or '')}: sigue desde "
                  "allí y marca aquí cómo va.")
            return redirect(url_for("hilo", thread_id=thread_id), code=303)
        instructions = " ".join(request.form.get("indicaciones", "").split())[:MAX_INSTRUCTIONS]
        import replies
        try:
            messages = crm.messages(thread_id)
            card = queue.card(thread["lead_id"])
            known = prospect_known(card, crm.review(thread["lead_id"]), thread, messages) if card else None
            if known:
                replies.check(known, instructions)
            if suggester:
                result = suggester(thread, messages, known=known, instructions=instructions)
            else:
                writer = crm.cfg.get("writer") or {}
                current = space()
                # El análisis (prospects/) es de la cuenta principal: las demás no lo leen.
                seen = thread if current.owner else {**thread, "slug": ""}
                result = replies.suggest(seen, messages, cli_model=writer.get("cli_model") or "sonnet",
                                         default=str(writer.get("model") or ""), cfg=crm.cfg,
                                         profile=store.read_profile(), env=current.env, known=known,
                                         instructions=instructions)
            note = f"{result['type']}: {result['note']}" + (f" · Indicaciones: {instructions}" if instructions else "")
            crm.save_reply_draft(thread_id, result["reply"], note[:900])
            skipped = str(result.get("skipped") or "").strip()
            flash("Borrador listo en el cuadro «Escribir». Revísalo antes de enviar: los [huecos] no dejan enviarlo."
                  + (f" De tus indicaciones ha dejado fuera: {skipped}" if skipped else ""))
        except replies.NothingToWrite as exc:
            flash(str(exc))
        except Exception as exc:  # el modelo puede fallar: la conversación sigue disponible
            flash(f"No se pudo redactar con IA: {exc}"[:300])
        return redirect(back, code=303)

    @app.post("/hilo/<int:thread_id>/estado")
    def estado(thread_id: int):
        check_token()
        crm.thread(thread_id) or abort(404)
        outcome = request.form.get("outcome", "")
        remind = request.form.get("remind_at", "")
        if remind and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", remind):
            abort(400)
        try:
            crm.set_outcome(thread_id, outcome, remind)
            flash(f"Marcado: {OUTCOMES.get(outcome) or 'sin estado'}."
                  + (" En su ficha tienes el briefing con lo que hay que preguntarle." if outcome in briefing.OUTCOMES else ""))
        except CRMError as exc:
            flash(str(exc))
        return redirect(next_url(url_for("hilo", thread_id=thread_id)), code=303)

    @app.post("/hilo/<int:thread_id>/pausa")
    def pausa(thread_id: int):
        check_token()
        try:
            crm.pause(thread_id, request.form.get("pausar") == "1")
        except CRMError as exc:
            flash(str(exc))
        return redirect(url_for("hilo", thread_id=thread_id), code=303)

    # --- lotes y correo -----------------------------------------------------------

    def mail_missing() -> str:
        current = space()
        return (f"El correo no funciona: {current.mail_error}" if current.mail_error else
                "Para enviar, configura tu correo (SMTP) en Ajustes › Correo.")

    @app.post("/lotes/sincronizar")
    def sincronizar():
        check_token()
        current = space()
        boxes = current.receiving
        if not boxes:
            flash("Para leer las respuestas, configura el IMAP de tu buzón en Ajustes › Correo.")
        for cfg in boxes:
            name = f"{cfg.from_email}: " if len(boxes) > 1 else ""
            if not current.owner and not public_host(cfg.imap_host):
                flash(f"{name}el servidor IMAP no resuelve a una dirección pública.")
                continue
            try:
                result = sync_mail(crm, cfg)
                flash(name + (result.get("note") or f"Buzón leído: {result['read']} mensajes, "
                                                    f"{result['stored']} de prospectos."))
            except mailer.MailError as exc:
                flash(f"{name}{exc}")
        return redirect(next_url(url_for("lotes")), code=303)

    def custom_lot(form) -> list[str]:
        """Argumentos de `prospecting_bot.py run` para un lote a medida. Lanza CRMError si algo no vale."""
        args = ["run"]
        for name, flag, hi in (("limite", "--limit", 500), ("api", "--max-api-calls", 500)):
            raw = form.get(name, "").strip()
            if not raw.isdigit() or not 1 <= int(raw) <= hi:
                raise CRMError(f"{'Webs a revisar' if name == 'limite' else 'Peticiones a DataForSEO'}: entre 1 y {hi}.")
            args += [flag, raw]
        for name, flag, known in (("zona", "--zone", settings.get("zones") or {}),
                                  ("sector", "--sector", settings.get("sectors") or {})):
            chosen = [v for v in form.getlist(name) if v in known]
            if not chosen:
                raise CRMError(f"Elige al menos {'una zona' if name == 'zona' else 'un sector'}.")
            if len(chosen) < len(known):
                for value in chosen:
                    args += [flag, value]
        for name, flag in (("capturas", "--no-browser"), ("revisor", "--no-review"), ("analisis", "--no-analyze")):
            if not form.get(name):
                args.append(flag)
        if form.get("refrescar"):
            args.append("--refresh")
        args.append("--discover" if form.get("descubrir") else "--no-discover")
        return args

    @app.post("/lotes/lanzar")
    def lanzar():
        check_token()
        kind = request.form.get("tipo")
        try:
            if kind == "lote":
                if reason := spawn("run"):
                    raise CRMError(reason)
                lot = settings.get("lot") or {}
                flash(f"Lote lanzado: hasta {lot.get('limit', 45)} webs y {lot.get('max_api_calls', 45)} peticiones a "
                      "DataForSEO (se cambian en Ajustes › Búsqueda).")
            elif kind == "lote_medida":
                args = custom_lot(request.form)
                if reason := spawn(*args):
                    raise CRMError(reason)
                flash("Lote a medida lanzado: " + " ".join(args[1:]))
            elif kind == "revisor":
                args = ["review"]
                if request.form.get("medida"):
                    for name, flag, lo, hi in (("min_score", "--min-score", 0, 100), ("max", "--limit", 1, 500)):
                        raw = request.form.get(name, "").strip()
                        if raw:
                            if not raw.isdigit() or not lo <= int(raw) <= hi:
                                raise CRMError(f"{'Puntuación mínima' if name == 'min_score' else 'Máximo'}: entre {lo} y {hi}.")
                            args += [flag, raw]
                    if request.form.get("rehacer"):
                        args.append("--rehacer")
                    if not request.form.get("encolar"):
                        args.append("--no-enqueue")
                if reason := spawn(*args):
                    raise CRMError(reason)
                flash("Revisor IA lanzado" + (f": {' '.join(args[1:])}." if len(args) > 1 else " sobre lo pendiente."))
            elif kind == "cola":
                if not space().owner:
                    flash(ACCOUNT_ANALYSIS_MESSAGE)
                elif not crm.paused_analysis() and crm.pending_jobs():
                    if reason := spawn("worker", "--wait"):
                        flash(reason)
                return redirect(url_for("analysis_queue"), code=303)
            else:
                abort(400)
        except CRMError as exc:
            flash(f"No se ha lanzado: {exc}")
        return redirect(url_for("lotes"), code=303)

    # --- ajustes ----------------------------------------------------------------------

    @app.get("/favicon.ico")
    def favicon():
        return redirect(url_for("static", filename="favicon.png"), code=301)

    @app.get("/ajustes")
    def ajustes():
        return redirect(url_for("ajustes_seccion", section="busqueda"))

    def key_rows(current: Space, section: str, values: dict | None = None) -> list[dict]:
        """Grupos de claves de una página de Ajustes › Conexiones. Las secretas solo enseñan si están puestas y
        sus 4 últimos caracteres. En Correo, cada buzón guardado es un grupo y, plegado, hay uno vacío para
        añadir otro (abierto si aún no hay ninguno)."""
        stored = accounts.secrets(current.account.id)
        values = {**stored, **(values or {})}
        groups: list[tuple[str, str, tuple, int, str]] = []
        if section == "correo":
            used = [n for n in range(1, mailer.MAX_MAILBOXES + 1)
                    if any(values.get(name) for name, *_ in mailbox_fields(n))]
            for number in used:
                sender = values.get(f"mail_from{mailer.suffix(number)}", "")
                groups.append((f"Buzón {number}" + (f" · {sender}" if sender else ""), "", mailbox_fields(number),
                               number, "extra"))
            spare = next((n for n in range(1, mailer.MAX_MAILBOXES + 1) if n not in used), 0)
            if spare:
                groups.append(("Añadir otro buzón" if used else "Tu buzón", MAILBOX_HELP, mailbox_fields(spare), spare,
                               "new" if used else "first"))
            groups.append(("Modo prueba", "Para probar la bandeja sin escribir a nadie de verdad.", TEST_ROWS, 0, ""))
        elif section == "ia":
            groups.append(("Claves de la API", "Para los modelos anthropic/… y openai/… de arriba. Basta con la del "
                                               "proveedor que uses, y lo que gasta lo paga tu cuenta.", AI_ROWS, 0, ""))
            if current.owner:
                groups.append(("Claude Code en el servidor", "", CLAUDE_ROWS, 0, ""))
        elif section == "dataforseo":
            groups.append(("Acceso a la API", "Para buscar negocios con «Lanzar lote». Cada búsqueda de un sector en "
                                              "una zona es una petición y la paga tu cuenta de DataForSEO.",
                           DATAFORSEO_ROWS, 0, ""))
        out = []
        for title, help_text, rows, number, kind in groups:
            shown = []
            for name, label, kind_row, help_row in rows:
                if name in OWNER_ROWS and not current.owner:
                    continue
                secret = kind_row == "secret"
                base = name.rsplit("_", 1)[0] if number > 1 else name
                part = ("Envío (SMTP)" if base in SMTP_NAMES else "Respuestas (IMAP)") if number else ""
                shown.append({"name": name, "label": label, "kind": kind_row, "help": help_row, "part": part,
                              "set": bool(stored.get(name)), "value": "" if secret else values.get(name, ""),
                              "hint": accounts_module.masked(stored[name]) if secret and stored.get(name) else ""})
            out.append({"title": title, "help": help_text, "rows": shown, "number": number, "new": kind == "new",
                        "extra": kind == "extra"})
        return out

    def mailbox_rows(current: Space) -> list[dict]:
        """Los buzones de la cuenta tal como los usa la bandeja: remitente, si lee respuestas, si empieza
        conversaciones nuevas, lo que ha enviado hoy y sus conversaciones abiertas."""
        stats, paused = current.crm.mailbox_stats(), current.crm.paused_senders()
        return [{"number": cfg.number, "email": cfg.from_email, "header": cfg.from_header, "smtp": cfg.smtp_host,
                 "receives": cfg.can_receive, "paused": cfg.from_email in paused,
                 "today": stats.get(cfg.from_email, {}).get("today", 0),
                 "open": stats.get(cfg.from_email, {}).get("open", 0)} for cfg in current.mailboxes]

    def connection_gaps(current: Space) -> dict[str, str]:
        """Lo que le falta a cada página de Conexiones para que funcione, para marcarlo en el menú."""
        env = current.env
        gaps = {}
        if not current.mailboxes:
            gaps["correo"] = "Sin buzón: no se puede enviar"
        if not current.cli and not api_provider(env):
            gaps["ia"] = "Sin clave: no hay IA"
        if not (env.get("DATAFORSEO_USERNAME") and env.get("DATAFORSEO_PASSWORD")):
            gaps["dataforseo"] = "Sin cuenta: no se pueden lanzar lotes"
        return gaps

    def refresh_env(current: Space, changed: list[str]) -> None:
        """Tras guardar claves: rehace el entorno (y el correo) de la cuenta. Si la principal cambia el token de
        Claude Code, también el de las cuentas a las que deja usar claude-cli."""
        current.set_env(accounts.env(current.account), mail=own_mail or not current.owner)
        if current.owner and "claude_token" in changed:
            with spaces_lock:
                others = [s for key, s in spaces.items() if key != current.account.id]
            for other in others:
                other.set_env(accounts.env(other.account))

    def settings_page(section: str, values: dict | None = None, errors: dict | None = None, form=None, status: int = 200,
                      **extra):
        current = space()
        context = {"section": section, "sections": settings_store.SECTIONS,
                   "section_groups": settings_store.SECTION_GROUPS,
                   "section_group": next(title for title, keys in settings_store.SECTION_GROUPS if section in keys),
                   "groups": store.groups(section), "values": values or {}, "errors": errors or {},
                   "files": {name: store.shown(name) for name in store.paths} if current.owner else {},
                   "weekdays": settings_store.WEEKDAYS, "offers": settings_store.OFFERS, "tiers": settings_store.TIERS,
                   "form": form, "gaps": connection_gaps(current), **extra}
        if section == "busqueda":
            context["zones"] = store.zones()
        if section == "sectores":
            context["sec"] = store.sectors()
        if section == "mensajes":
            context["msg"] = store.messages()
            context["max_goal"] = settings_store.MAX_GOAL
        if section == "perfil":
            context["profile_text"] = form.get("perfil", "") if form else store.read_profile()
            context["max_profile"] = settings_store.MAX_PROFILE
            context["profile_file"] = store.profile.name
        if section in settings_store.KEY_SECTIONS:
            context["key_groups"] = key_rows(current, section, values if form else None)
            context["security_choices"] = SECURITY_CHOICES
            context["smtp_ports"] = SMTP_PORTS
        if section == "correo":
            context["mailboxes"] = mailbox_rows(current)
            context["mail_error"] = current.mail_error
            context["max_mailboxes"] = mailer.MAX_MAILBOXES
        return page("crm/ajustes.html", "ajustes", **context), status

    @app.get("/ajustes/<section>")
    def ajustes_seccion(section: str):
        if section in settings_store.MOVED_SECTIONS:
            return redirect(url_for("ajustes_seccion", section=settings_store.MOVED_SECTIONS[section]), code=301)
        if section not in settings_store.SECTIONS:
            abort(404)
        if section in settings_store.ACCOUNT_SECTIONS:
            return settings_page(section)
        return settings_page(section, store.values(section))

    def check_page_keys(section: str, form) -> tuple[dict[str, str], dict[str, str]]:
        current = space()
        return check_keys(form, accounts.secrets(current.account.id), page_keys(section, current.owner),
                          trusted=current.owner)

    def save_keys(values: dict[str, str]) -> list[str]:
        """Guarda las claves ya comprobadas y avisa de lo que ha cambiado (y de si el correo no funcionará)."""
        current = space()
        changed = accounts.set_secrets(current.account.id, values)
        refresh_env(current, changed)
        if current.mail_error and any(name in MAIL_KEYS for name in changed):
            flash(f"El correo no funcionará así: {current.mail_error}")
        return [key_label(name) for name in changed]

    def save_account_section(section: str):
        """Correo, DataForSEO, perfil y cuenta: no viven en los YAML."""
        current = space()
        form = request.form
        if section == "perfil":
            try:
                changed = store.save_profile(form.get("perfil", ""))
            except (OSError, settings_store.SettingsError) as exc:
                flash(f"No se ha guardado: {exc}")
                return settings_page(section, form=form, errors={"perfil": str(exc)}, status=400)
            flash("Perfil guardado." if changed else "Sin cambios.")
        elif section in settings_store.KEY_SECTIONS:
            values, errors = check_page_keys(section, form)
            if errors:
                flash("No se ha guardado nada: revisa los campos marcados.")
                return settings_page(section, values=values, errors=errors, form=form, status=400)
            changed = save_keys(values)
            flash(("Guardado: " + ", ".join(changed) + ".") if changed else "Sin cambios.")
        else:
            action = form.get("accion")
            try:
                if action == "datos":
                    accounts.update(current.account.id, form.get("nombre", ""), form.get("email", ""))
                    flash("Datos guardados.")
                elif action == "clave":
                    if form.get("nueva", "") != form.get("repite", ""):
                        raise AccountError("Las dos contraseñas nuevas no coinciden.")
                    account = accounts.change_password(current.account.id, form.get("actual", ""), form.get("nueva", ""))
                    sign_in(account)  # esta sesión sigue; las demás se cierran
                    flash("Contraseña cambiada. Las demás sesiones abiertas se han cerrado.")
                else:
                    abort(400)
            except AccountError as exc:
                flash(str(exc))
                return settings_page(section, form=form, errors={action: str(exc)}, status=400)
        return redirect(url_for("ajustes_seccion", section=section), code=303)

    @app.post("/ajustes/buzones")
    def mailbox_pause():
        """Pausa o reanuda un buzón para conversaciones nuevas (mailboxes.paused en outreach.yaml). Pausado,
        sigue enviando y leyendo las conversaciones que ya empezó."""
        check_token()
        current = space()
        address = (request.form.get("buzon") or "").strip().lower()
        if address not in current.senders:
            abort(400)
        paused = current.crm.paused_senders()
        pause = address not in paused
        doc = store.load("outreach")
        settings_store.set_value(doc, ("mailboxes", "paused"), sorted(paused | {address} if pause else paused - {address}))
        try:
            store.save("outreach", doc)
        except (OSError, settings_store.SettingsError) as exc:
            flash(f"No se ha guardado: {exc}")
        else:
            current.reload()
            flash(f"{address} pausado: ya no empieza conversaciones nuevas, pero sigue con las suyas." if pause
                  else f"{address} vuelve a empezar conversaciones nuevas.")
            if pause and not current.crm.active_senders(current.senders):
                flash("Ahora no queda ningún buzón activo: no saldrá ningún primer email hasta que reanudes uno.")
        return redirect(url_for("ajustes_seccion", section="correo") + "#buzones", code=303)

    @app.post("/ajustes/<section>")
    def ajustes_guardar(section: str):
        check_token()
        if section not in settings_store.SECTIONS:
            abort(404)
        if section in settings_store.ACCOUNT_SECTIONS:
            return save_account_section(section)
        submitted = {f.name: (request.form.getlist(f.name) if f.kind == "weekdays" else
                              [request.form.get(f"{f.name}-start", ""), request.form.get(f"{f.name}-end", "")]
                              if f.kind == "window" else (f.name in request.form) if f.kind == "bool"
                              else request.form.get(f.name, "")) for f in store.fields(section)}
        keys: dict[str, str] = {}
        if section in settings_store.KEY_SECTIONS:  # «ia»: los modelos van al YAML y las claves, a la cuenta
            keys, errors = check_page_keys(section, request.form)
            if errors:
                flash("No se ha guardado nada: revisa los campos marcados.")
                return settings_page(section, {**submitted, **keys}, errors, request.form, 400)
        try:
            changed, errors, warnings = store.apply(section, request.form)
        except (OSError, settings_store.SettingsError) as exc:
            changed, errors, warnings = [], {"_": str(exc)}, []
        if errors:
            flash("No se ha guardado nada: revisa los campos marcados.")
            return settings_page(section, {**submitted, **keys}, errors, request.form, 400)
        if keys:
            changed += save_keys(keys)
        space().reload()
        if section == "sectores":
            known = CategoryCache(queue.root / "categories.json").load(None)
            from discovery import unknown_categories
            for key, bad in unknown_categories(settings, known).items():
                warnings.append(f"DataForSEO no reconoce en «{key}»: {', '.join(bad)}. Compruébalo con "
                                "«prospecting_bot.py categories --search ...».")
        for note in warnings:
            flash(note)
        flash(("Guardado: " + ", ".join(changed) + ".") if changed else "Sin cambios.")
        return redirect(url_for("ajustes_seccion", section=section), code=303)

    @app.get("/ajustes/firma/vista")
    def signature_preview():
        kind = request.args.get("cual", "completa")
        if kind not in sequence.SIGNATURES:
            abort(404)
        text, html = sequence.render(PREVIEW_SAMPLE, kind, crm.cfg, "vuestra web")
        if not html:
            html = ('<!doctype html><html><head><meta charset="utf-8"></head><body><pre style="white-space:pre-wrap;'
                    'font:14px/1.6 system-ui,sans-serif;margin:0">' + escape(text) + "</pre></body></html>")
        return preview_response(html)

    @app.get("/captures/<path:path>")
    def capture(path: str):
        if not ASSET_PATTERN.fullmatch(path):
            abort(404)
        response = send_from_directory(queue.assets, path, mimetype="image/png", max_age=86400)
        response.cache_control.public = False  # son de una cuenta: ningún proxy las guarda
        response.cache_control.private = True
        return response

    # --- cuentas: entrar, registrarse, salir --------------------------------------------

    def safe_next(raw: str) -> str:
        if raw.startswith("/") and not raw.startswith("//") and "\\" not in raw and not raw.startswith("/salir"):
            return raw
        return url_for("hoy")

    def auth_page(name: str, status: int = 200, **context):
        return render_template(name, owner_missing=accounts.owner() is None,
                               signup_open=accounts.signup_open(), **context), status

    @app.route("/entrar", methods=["GET", "POST"])
    def entrar():
        if g.account is not None:
            return redirect(url_for("hoy"))
        target = request.values.get("next", "")
        if request.method == "GET":
            return auth_page("crm/entrar.html", next=target, email="")
        check_token()
        email = request.form.get("email", "")
        try:
            account = accounts.authenticate(email, request.form.get("password", ""), client_ip())
        except AccountError as exc:
            status = 429 if isinstance(exc, accounts_module.Throttled) else 400
            return auth_page("crm/entrar.html", status, next=target, email=email.strip(), error=str(exc))
        sign_in(account)
        return redirect(safe_next(target), code=303)

    @app.route("/registro", methods=["GET", "POST"])
    def registro():
        if g.account is not None:
            return redirect(url_for("hoy"))
        if not accounts.signup_open():
            return auth_page("crm/registro.html", 403 if request.method == "POST" else 200, closed=True)
        if request.method == "GET":
            return auth_page("crm/registro.html", values={})
        check_token()
        form = request.form
        values = {"name": form.get("name", "").strip(), "email": form.get("email", "").strip()}
        try:
            if form.get("password", "") != form.get("repite", ""):
                raise AccountError("Las dos contraseñas no coinciden.")
            account = accounts.register(values["email"], values["name"], form.get("password", ""),
                                        form.get("acepto") == "1", client_ip())
        except AccountError as exc:
            status = 429 if isinstance(exc, accounts_module.Throttled) else 400
            return auth_page("crm/registro.html", status, values=values, error=str(exc))
        sign_in(account)
        flash("Cuenta creada. Antes de nada: tu buzón en Ajustes › Correo, tu clave de IA en Ajustes › Inteligencia "
              "artificial y quién eres en Ajustes › Perfil.")
        return redirect(url_for("ajustes_seccion", section="correo"), code=303)

    @app.post("/salir")
    def salir():
        check_token()
        session.clear()
        return redirect(url_for("entrar"), code=303)

    @app.route("/configurar", methods=["GET", "POST"])
    def configurar():
        """Crea la cuenta principal con el enlace de un solo uso que se escribe en el registro al arrancar."""
        expected = app.config.get("SETUP_TOKEN") or ""
        given = request.values.get("clave", "")
        if (not expected or accounts.owner() is not None or not given.isascii()
                or not secrets.compare_digest(given, expected)):
            abort(404)
        if request.method == "GET":
            return auth_page("crm/configurar.html", clave=given, values={})
        check_token()
        form = request.form
        values = {"name": form.get("name", "").strip(), "email": form.get("email", "").strip()}
        try:
            if form.get("password", "") != form.get("repite", ""):
                raise AccountError("Las dos contraseñas no coinciden.")
            account = accounts.create(values["email"], values["name"], form.get("password", ""), owner=True,
                                      accepted_terms=True)
        except AccountError as exc:
            return auth_page("crm/configurar.html", 400, clave=given, values=values, error=str(exc))
        app.config["SETUP_TOKEN"] = ""
        sign_in(account)
        imported = accounts.import_env() if import_env else []
        flash("Cuenta principal creada: usa tus datos de siempre (pipeline/review/ y config/). Tus claves y tu correo "
              "se ponen en Ajustes › Conexiones.")
        if imported:
            flash("He pasado a Ajustes lo que tenías en las variables de entorno (" + ", ".join(imported) + "). Desde "
                  "ahora se cambia ahí: ya puedes quitarlo del entorno.")
        return redirect(url_for("hoy"), code=303)

    # --- administración ---------------------------------------------------------------

    def require_admin() -> None:
        if not (g.account and g.account.admin):
            abort(404)

    @app.get("/admin")
    def admin():
        require_admin()
        names = accounts.secret_names()
        rows = []
        for account in accounts.all():
            have = names.get(account.id, set())
            rows.append({"account": account, "self": account.id == g.account.id,
                         "dataforseo": {"dataforseo_user", "dataforseo_password"} <= have,
                         "ai": bool({"anthropic_key", "openai_key"} & have), "cli": account.cli_access,
                         "smtp": any({f"smtp_host{mailer.suffix(n)}", f"mail_from{mailer.suffix(n)}"} <= have
                                     for n in range(1, mailer.MAX_MAILBOXES + 1))})
        return page("crm/admin.html", "admin", rows=rows, signup=accounts.signup_open(),
                    registro=accounts.option("registro"), tareas=accounts.max_tasks(),
                    max_tareas=accounts_module.MAX_TASKS, principal=bool(g.account.owner))

    @app.post("/admin/opciones")
    def admin_options():
        """Lo que decide la cuenta principal para toda la instalación: si el registro está abierto y cuántos lotes
        o revisiones de las demás cuentas van a la vez."""
        check_token()
        require_admin()
        if not g.account.owner:
            abort(403)
        registro = request.form.get("registro", "")
        tareas = request.form.get("tareas", "").strip()
        if registro not in ("abierto", "cerrado") or not tareas.isdigit() \
                or not 1 <= int(tareas) <= accounts_module.MAX_TASKS:
            flash(f"Elige si el registro está abierto y entre 1 y {accounts_module.MAX_TASKS} tareas a la vez.")
            return redirect(url_for("admin"), code=303)
        accounts.set_option("registro", registro)
        accounts.set_option("tareas", tareas)
        flash(f"Guardado: registro {registro} y {tareas} {'tarea' if tareas == '1' else 'tareas'} a la vez.")
        return redirect(url_for("admin"), code=303)

    @app.post("/admin/<account_id>")
    def admin_action(account_id: str):
        check_token()
        require_admin()
        action = request.form.get("accion")
        target = accounts.get(account_id) if re.fullmatch(r"[0-9a-f]{16}", account_id) else None
        if target is None:
            abort(404)
        if target.id == g.account.id:
            flash("Tu propia cuenta no se cambia desde aquí.")
            return redirect(url_for("admin"), code=303)
        try:
            if action in ("activar", "desactivar"):
                accounts.set_status(target.id, action == "activar")
                with spaces_lock:
                    spaces.pop(target.id, None)
                flash(f"{target.name}: cuenta {'activada' if action == 'activar' else 'desactivada (se ha cerrado su sesión)'}.")
            elif action in ("admin", "quitar_admin"):
                accounts.set_role(target.id, action == "admin")
                flash(f"{target.name}: {'ahora administra' if action == 'admin' else 'ya no administra'}.")
            elif action in ("cli", "quitar_cli"):
                if not g.account.owner:
                    abort(403)  # usar las CLI es usar la suscripción de la cuenta principal: solo ella lo decide
                accounts.set_cli(target.id, action == "cli")
                with spaces_lock:
                    spaces.pop(target.id, None)
                flash(f"{target.name}: " + ("ya puede usar claude-cli y codex-cli, con tu sesión del servidor."
                                            if action == "cli" else "ya no puede usar claude-cli ni codex-cli."))
            else:
                abort(400)
        except AccountError as exc:
            flash(str(exc))
        return redirect(url_for("admin"), code=303)

    return app
