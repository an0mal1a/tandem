"""Ajustes que se cambian desde la bandeja (Ajustes): búsqueda y zonas, sectores, revisor y análisis,
modelos de IA, envío, mensajes y firma.

Escribe directamente en config/ibiza.yaml y config/outreach.yaml, así que el bot, el cron y la
bandeja leen siempre lo mismo. Usa ruamel.yaml en modo ida y vuelta para conservar los
comentarios, solo toca las claves que cambian y valida el archivo antes de sustituirlo. Las
listas largas en una línea (las categorías) se vuelven a partir como estaban.
"""
from __future__ import annotations

import copy
import io
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import (DoubleQuotedScalarString, FoldedScalarString, LiteralScalarString,
                                      ScalarString, SingleQuotedScalarString)

import common
import sequence
from llm import CLI_PROVIDERS, EFFORTS, PROVIDERS, cli_allowed

WIDTH = 104
WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
OFFERS = {"web,software": "Web, y software si encaja", "software,web": "Software, y web si encaja",
          "web": "Solo web", "software": "Solo software"}
TIERS = ("A", "B", "C")
CATEGORY = re.compile(r"[a-z0-9_]{2,60}\Z")
CATEGORY_PATTERN = re.compile(r"[a-z0-9_*]{2,60}\Z")
SECTOR_KEY = re.compile(r"[a-z][a-z0-9_]{1,39}\Z")
ZONE_NAME = re.compile(r"[\wÁÉÍÓÚÜÑáéíóúüñ .'-]{2,40}\Z")
COORDS = re.compile(r"(-?\d{1,2}(?:\.\d+)?),\s*(-?\d{1,3}(?:\.\d+)?),\s*(\d{1,3}(?:\.\d+)?)\Z")
MODEL_NAME = re.compile(r"[\w.:\-]*\Z")
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d\Z")
# Objetivos del primer contacto (Ajustes › Mensajes).
MAX_OBJECTIVES = 10
MAX_GOAL = 1200


class SettingsError(ValueError):
    pass


class CLIDisabled(SettingsError):
    """Modelo claude-cli/codex-cli en una cuenta que no puede usarlos."""


@dataclass(frozen=True)
class Field:
    name: str                     # nombre en el formulario
    file: str                     # ibiza | outreach
    path: tuple[str, ...]         # dónde vive en el YAML
    label: str
    kind: str = "int"             # int float bool text textarea html footer model choice days weekdays window
    help: str = ""
    lo: float | None = None
    hi: float | None = None
    choices: tuple = ()
    providers: tuple = PROVIDERS  # para kind=model
    empty: bool = False           # admite vacío
    default: object = None
    unit: str = ""
    owner_only: bool = False      # solo en la cuenta principal (análisis completo)
    account_help: str = ""        # ayuda en las cuentas sin claude-cli ni codex-cli (si cambia)


def _f(*args, **kwargs) -> Field:
    return Field(*args, **kwargs)


EFFORT_CHOICES = (("", "El de Codex"),) + tuple((e, e) for e in EFFORTS)

SECTIONS = {
    "busqueda": ("Búsqueda", "Dónde busca negocios cada lote y cuánto gasta. Lo usan «Lanzar lote» y el cron."),
    "sectores": ("Sectores", "A quién se busca y cuánto encaja cada sector. Se aplica desde el próximo lote."),
    "revisor": ("Revisor y análisis", "Qué pasa por el revisor IA, qué se analiza a fondo y cómo se puntúa cada "
                                      "ficha."),
    "mensajes": ("Mensajes", "Cómo prepara la IA el primer contacto: qué busca y qué ofrece cada objetivo, y cuál "
                             "se usa por defecto. Lo leen «Redactar con IA» en la ficha y el análisis completo. Las "
                             "reglas de no ofender, sin seguridad, sin cifras y una sola pregunta valen siempre."),
    "envio": ("Envío", "Topes diarios y legales, calendario de la secuencia y avisos de respuesta."),
    "firma": ("Firma y pie legal", "Lo que la bandeja añade debajo de cada email al enviarlo."),
    "correo": ("Correo", "Los buzones desde los que envías y en los que lees las respuestas. Se guardan cifrados y "
                         "solo los usa tu cuenta."),
    "ia": ("Inteligencia artificial", "Qué modelo hace cada tarea y con qué clave. Las claves se guardan cifradas y "
                                      "solo las usa tu cuenta."),
    "dataforseo": ("DataForSEO", "La cuenta con la que «Lanzar lote» busca negocios en las fichas de Google. Se "
                                 "guarda cifrada y solo la usa tu cuenta."),
    "perfil": ("Perfil", "Quién eres y qué vendes. Lo leen «Redactar con IA» y «Sugerir respuesta»: no se inventa "
                         "nada que no esté aquí."),
    "cuenta": ("Cuenta", "Tu nombre, tu email de acceso y tu contraseña."),
}
# El menú de Ajustes, por bloques.
SECTION_GROUPS = (
    ("Prospección", ("busqueda", "sectores", "revisor")),
    ("Mensajes y envío", ("mensajes", "envio", "firma")),
    ("Conexiones", ("correo", "ia", "dataforseo")),
    ("Tu cuenta", ("perfil", "cuenta")),
)
# Secciones que no viven en los YAML: las guarda la bandeja (review_web.py).
ACCOUNT_SECTIONS = ("correo", "dataforseo", "perfil", "cuenta")
# Secciones con claves de la cuenta (cifradas). «ia» tiene además los modelos, que sí van en los YAML.
KEY_SECTIONS = ("correo", "ia", "dataforseo")
# Nombres de antes (enlaces guardados): llevan a la sección donde está ahora lo mismo.
MOVED_SECTIONS = {"lotes": "busqueda", "claves": "correo"}
MAX_PROFILE = 8000

GROUPS: dict[str, list[tuple[str, str, list[Field]]]] = {
    "busqueda": [
        ("Lote por defecto", "Los usan «Lanzar lote» y el cron. En «Lotes» puedes lanzar uno a medida sin cambiarlos.", [
            _f("lot_limit", "ibiza", ("lot", "limit"), "Webs a revisar por lote", lo=1, hi=500, default=45,
               help="Las fichas que no encajan con los sectores se descartan sin descargar nada y no cuentan."),
            _f("lot_api", "ibiza", ("lot", "max_api_calls"), "Peticiones a DataForSEO por lote", lo=1, hi=500, default=45,
               help="Tope de gasto. Cada búsqueda de un sector en una zona es una petición."),
            _f("lot_discover", "ibiza", ("lot", "discover_below"), "Buscar fichas nuevas solo si quedan menos de",
               lo=0, hi=100000, default=100, unit="por revisar",
               help="Con más fichas sin revisar, el lote no busca nuevas: revisa las que ya tienes, las que más "
                    "puntúan primero. 0 = busca siempre."),
            _f("listings", "ibiza", ("search", "listings_per_query"), "Fichas por búsqueda", lo=10, hi=1000, default=100,
               help="Cuántas fichas pide cada petición. Más fichas, mismo número de peticiones."),
            _f("region", "ibiza", ("search", "region"), "Región o ciudad", "text", empty=True,
               help="Se añade al buscar la web de cada negocio y el revisor IA la usa para situarse. Ejemplo: Valencia."),
        ]),
    ],
    "revisor": [
        ("Revisor IA", "Decide qué merece el análisis completo. Criterios en playbooks/reviewer.md. Su modelo se "
                       "elige en Inteligencia artificial.", [
            _f("rev_min", "ibiza", ("reviewer", "min_score"), "Puntuación mínima para revisar", lo=0, hi=100, default=85,
               help="0 = todo lo que encaja con algún sector.", unit="/100"),
            _f("rev_max", "ibiza", ("reviewer", "max_per_lot"), "Revisiones por lote", lo=1, hi=500, default=40),
            _f("rev_workers", "ibiza", ("reviewer", "workers"), "Revisiones en paralelo", lo=1, hi=10, default=3),
            _f("rev_auto", "ibiza", ("reviewer", "auto_analyze"), "Encolar el análisis completo de lo que aprueba", "bool",
               default=True, owner_only=True),
            _f("rev_daily", "ibiza", ("reviewer", "max_auto_analyses_per_day"), "Análisis automáticos al día", lo=0, hi=50,
               default=4, help="Lo aprobado que no cabe entra al día siguiente, solo. Los que pides tú con "
                               "«Analizar a fondo» no cuentan.", owner_only=True),
        ]),
        ("Análisis completo", "/analyze en modo no interactivo. Nunca envía nada: deja la secuencia como borrador. "
                              "Su modelo se elige en Inteligencia artificial.", [
            _f("an_lot", "ibiza", ("autopilot", "max_analyses_per_lot"), "Análisis por lote", lo=0, hi=50, default=3,
               help="Cuántos hace cada lote o «Procesar pendientes» antes de parar. 0 = sin tope: sigue hasta "
                    "vaciar la cola (solo para si un análisis falla).", owner_only=True),
            _f("an_timeout", "ibiza", ("autopilot", "timeout_minutes"), "Tiempo máximo por análisis", lo=5, hi=240,
               default=30, unit="min", owner_only=True),
            _f("an_budget", "ibiza", ("autopilot", "max_budget_usd"), "Tope por análisis", "float", lo=0, hi=100, default=0,
               unit="USD", help="Déjalo en 0 con una suscripción de Claude: el coste que calcula es teórico.",
               owner_only=True),
        ]),
        ("Puntuación", "Tramos de la puntuación por reglas (0-100).", [
            _f("hot", "ibiza", ("scoring", "hot"), "Caliente desde", lo=1, hi=100, default=80, unit="/100"),
            _f("warm", "ibiza", ("scoring", "warm"), "Templado desde", lo=1, hi=100, default=60, unit="/100"),
            _f("chain", "ibiza", ("scoring", "chain_min_listings"), "Fichas con el mismo nombre para ser cadena",
               lo=2, hi=50, default=3),
        ]),
    ],
    "ia": [
        ("Qué modelo hace cada tarea", "Como «proveedor/modelo».", [
            _f("rev_model", "ibiza", ("reviewer", "model"), "Revisor IA", "model", empty=True,
               help="Decide qué merece la pena de cada lote. Por ejemplo codex-cli/gpt-6-luna o claude-cli/haiku. "
                    "Vacío: codex-cli/gpt-6-luna.",
               account_help="Decide qué merece la pena de cada lote. «anthropic/modelo» u «openai/modelo». Vacío: "
                            "el modelo barato de la API cuya clave hayas puesto."),
            _f("writer", "outreach", ("writer", "model"), "Redactar y sugerir respuestas", "model", empty=True,
               help="«Redactar con IA» en la ficha y «Sugerir respuesta» en las conversaciones. Vacío: claude-cli/sonnet.",
               account_help="«Redactar con IA» en la ficha y «Sugerir respuesta» en las conversaciones. Vacío: el "
                            "modelo de redacción de la API cuya clave hayas puesto."),
            _f("vision", "ibiza", ("vision", "model"), "Valoración visual de las capturas", "model", empty=True,
               help="Mira las capturas durante el escaneo. Por ejemplo codex-cli/gpt-6-luna. Vacío: sin valoración "
                    "visual."),
            _f("an_model", "ibiza", ("autopilot", "model"), "Análisis completo", "model", empty=True,
               providers=CLI_PROVIDERS,
               help="Solo con claude-cli o codex-cli: codex-cli/gpt-6-luna, claude-cli/opus... Vacío: "
                    "codex-cli/gpt-6-luna. Los datos de DataForSEO de la fase 2 los trae el bot antes de empezar.",
               owner_only=True),
            _f("an_effort", "ibiza", ("autopilot", "effort"), "Razonamiento del análisis (solo Codex)", "choice",
               choices=EFFORT_CHOICES, default="medium", owner_only=True),
        ]),
    ],
    "envio": [
        ("Topes", "Protegen el dominio y el volumen legal. La bandeja no deja pasar de aquí.", [
            _f("first", "outreach", ("limits", "daily_first_touch"), "Primeros emails al día", lo=0, hi=200, default=15),
            _f("total", "outreach", ("limits", "daily_total"), "Envíos al día en total", lo=0, hi=500, default=30),
            _f("cold", "outreach", ("limits", "cold_max_per_year"), "Emails al año a quien no ha respondido", lo=1, hi=12,
               default=3, help="Secuencia y mensajes libres juntos, por dirección. La LSSI pide consentimiento para "
                               "el email comercial: más de 3 al mismo destinatario sin él pasa a infracción grave. "
                               "Súbelo solo si asumes ese riesgo."),
            _f("free", "outreach", ("limits", "block_free_email_domains"), "No enviar a Gmail, Hotmail y similares",
               "bool", default=False, help="Desmarcado, solo se avisan como «gratuito»."),
            _f("wa_cold", "outreach", ("limits", "whatsapp_cold_max_per_year"), "WhatsApp al año a quien no ha respondido",
               lo=1, hi=3, default=1, help="Por número. La LSSI lo trata como el email comercial y WhatsApp bloquea "
                                          "los números que se denuncian como spam: uno y sin seguimientos."),
            _f("social_cold", "outreach", ("limits", "social_cold_max_per_year"),
               "Mensajes por redes al año a quien no ha respondido", lo=1, hi=3, default=1,
               help="Por perfil de Instagram o Facebook. Las redes limitan las cuentas que escriben a desconocidos: "
                    "uno y sin seguimientos."),
        ]),
        ("Secuencia", "Cuándo tocan los seguimientos. Las fechas se calculan al enviar el email 1.", [
            _f("days", "outreach", ("sequence", "days"), "Días desde el email 1", "days", default=[0, 4, 11],
               help="Uno por email, empezando por 0. Ejemplo: 0, 4, 11."),
            _f("weekdays", "outreach", ("sequence", "send_weekdays"), "Días buenos para enviar", "weekdays",
               default=[1, 2, 3], help="Un seguimiento que cae otro día pasa al siguiente día bueno."),
            _f("window", "outreach", ("sequence", "send_window"), "Franja de envío", "window", default=["09:00", "13:00"],
               help="Hora de Ibiza. Fuera de ella la bandeja avisa, no bloquea.",
               account_help="Hora de Madrid. Fuera de ella la bandeja avisa, no bloquea."),
        ]),
        ("Respuestas", "", [
            _f("sla", "outreach", ("replies", "answer_within_hours"), "Avisar si una respuesta lleva sin contestar",
               lo=1, hi=168, default=4, unit="h"),
            _f("not_now", "outreach", ("replies", "not_now_days"), "«Ahora no» sin fecha: recordar a los", lo=1, hi=730,
               default=90, unit="días"),
            _f("ooo", "outreach", ("replies", "out_of_office_days"), "Respuesta de ausencia: aplazar seguimientos",
               lo=1, hi=60, default=7, unit="días"),
            _f("sync_every", "outreach", ("replies", "sync_minutes"), "Leer el buzón solo cada", lo=0, hi=1440,
               default=15, unit="min", help="Mientras la bandeja esté en marcha, aunque no la tengas abierta. "
                                            "0 = solo con «Leer respuestas» en Lotes."),
        ]),
    ],
    "firma": [
        ("Firma completa", "Va en el email 1 y, si la eliges, en los mensajes libres.", [
            _f("sig", "outreach", ("sender", "signature"), "Texto", "textarea", empty=True,
               help="La ven quienes no muestran HTML. Vacío con HTML: se saca del HTML."),
            _f("sig_html", "outreach", ("sender", "signature_html"), "HTML (opcional)", "html", empty=True,
               help="Pega el HTML de tu firma. Se quitan scripts, formularios y eventos. Las imágenes tienen que estar "
                    "en una URL pública (https); Gmail y Outlook pueden ocultarlas hasta que el destinatario las "
                    "permita. Vacío = el email sale solo en texto plano, que es lo que mejor entrega en frío."),
        ]),
        ("Firma corta", "Va en los seguimientos (emails 2 y 3, mismo hilo).", [
            _f("short", "outreach", ("sender", "short_signature"), "Texto", "textarea", empty=True),
            _f("short_html", "outreach", ("sender", "short_signature_html"), "HTML (opcional)", "html", empty=True),
        ]),
        ("Pie legal", "Va en todo email comercial: quién escribe, de dónde sale la dirección y cómo darse de baja "
                      "(LSSI art. 20-21 y RGPD art. 14).", [
            _f("name", "outreach", ("sender", "name"), "Tu nombre", "text",
               help="Se usa como firma si las dos de arriba están vacías."),
            _f("intro", "outreach", ("sender", "intro"), "Qué haces, en media frase", "text", empty=True,
               help="Con esto se presenta la IA al redactar: «Soy Ana, hago webs para clínicas en Valencia»."),
            _f("footer", "outreach", ("sender", "footer"), "Pie", "footer",
               help="{source} se cambia por «vuestra web», «vuestra ficha de Google»... según dónde salió el email."),
            _f("wa_footer", "outreach", ("sender", "whatsapp_footer"), "Línea final del WhatsApp", "footer",
               help="Va debajo de cada WhatsApp: de dónde sale el número ({source}) y cómo pedir que no escribas más."),
            _f("social_footer", "outreach", ("sender", "social_footer"), "Línea final del mensaje por redes", "footer",
               help="Va debajo de cada mensaje por Instagram o Facebook: cómo pedir que no escribas más. {source} es "
                    "la red («Instagram» o «Facebook»)."),
        ]),
    ],
}


def fields(section: str) -> list[Field]:
    return [f for _, _, group in GROUPS.get(section, []) for f in group]


# --- lectura y escritura conservando comentarios -----------------------------------------

def _rt() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def get(data, path: tuple, default=None):
    node = data
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return default
        node = node[key]
    return node


def _plain(value):
    """Valor de ruamel como tipos de Python, para comparar."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, ScalarString):
        return str(value)
    return value


def _is_flow(node) -> bool:
    try:
        return bool(node.fa.flow_style())
    except AttributeError:
        return False


def _tail_slot(node):
    """(contenedor, clave, posición) donde ruamel guarda los comentarios que siguen al último elemento."""
    while True:
        if isinstance(node, CommentedMap) and len(node):
            key, pos = list(node)[-1], 2
        elif isinstance(node, CommentedSeq) and len(node):
            key, pos = len(node) - 1, 0
        else:
            return None
        child = node[key]
        slot = node.ca.items.get(key)
        empty = slot is None or len(slot) <= pos or slot[pos] is None
        if empty and isinstance(child, (CommentedMap, CommentedSeq)) and len(child) and not _is_flow(child):
            node = child
            continue
        return node, key, pos


def _detach_tail(node):
    """Quita y devuelve el bloque de comentarios que va detrás del último elemento (no el de fin de línea)."""
    found = _tail_slot(node)
    if not found:
        return None
    parent, key, pos = found
    slot = parent.ca.items.get(key)
    token = slot[pos] if slot and len(slot) > pos else None
    if token is None:
        return None
    value = token.value
    if value.startswith("\n"):
        slot[pos] = None
        return token
    eol, _, rest = value.partition("\n")
    if not rest.strip():
        return None
    tail = copy.copy(token)
    tail.value = "\n" + rest
    token.value = eol + "\n"
    return tail


def _attach_tail(node, token) -> None:
    if token is None:
        return
    found = _tail_slot(node)
    if not found:
        return
    parent, key, pos = found
    slot = parent.ca.items.setdefault(key, [None, None, None, None])
    while len(slot) <= pos:
        slot.append(None)
    if slot[pos] is None:
        slot[pos] = token
    else:
        slot[pos].value = slot[pos].value.rstrip("\n") + "\n" + token.value[1:]


def _scalar(text: str, like=None):
    """Un texto con el estilo de `like` y entre comillas si PyYAML lo leería como otra cosa
    (09:30 sería un número sexagesimal; yes, un booleano)."""
    if isinstance(like, (DoubleQuotedScalarString, SingleQuotedScalarString)):
        return type(like)(text)
    try:
        same = yaml.safe_load(text) == text
    except yaml.YAMLError:
        same = False
    return text if same and text else DoubleQuotedScalarString(text)


def _styled(old, new):
    """Mismo estilo que el valor anterior: comillas, bloque | o lista en una línea."""
    if isinstance(new, str):
        if "\n" in new:
            return LiteralScalarString(new.rstrip("\n") + "\n")
        if isinstance(old, LiteralScalarString) and new:
            return LiteralScalarString(new + "\n")
        return _scalar(new, old)
    if isinstance(new, list):
        like = next((v for v in old or [] if isinstance(v, ScalarString)), None)
        seq = CommentedSeq([_scalar(v, like) if isinstance(v, str) else v for v in new])
        if old is None or _is_flow(old):
            seq.fa.set_flow_style()
        return seq
    if isinstance(new, dict):
        mapping = CommentedMap(new)
        if old is not None and _is_flow(old):
            mapping.fa.set_flow_style()
        return mapping
    return new


def _replace_seq(seq: CommentedSeq, new: list) -> None:
    """Cambia los elementos de una lista sin perder sus comentarios."""
    like = next((v for v in seq if isinstance(v, ScalarString)), None)
    styled = [_scalar(v, like) if isinstance(v, str) else v for v in new]
    tail = _detach_tail(seq)
    for i in reversed(range(len(seq))):
        if _plain(seq[i]) not in new:
            del seq[i]
    current = [_plain(v) for v in seq]
    if current + [v for v in new if v not in current] != list(new):  # cambia el orden: se reescribe
        seq.clear()
        seq.extend(styled)
    else:
        for item, value in zip(new, styled):
            if item not in current:
                seq.append(value)
    _attach_tail(seq, tail)


def append_key(mapping: CommentedMap, key, value) -> None:
    tail = _detach_tail(mapping)
    mapping[key] = value
    _attach_tail(mapping, tail)


def delete_key(mapping: CommentedMap, key) -> None:
    last = list(mapping)[-1] == key
    tail = _detach_tail(mapping) if last else None
    del mapping[key]
    _attach_tail(mapping, tail)


def set_value(data: CommentedMap, path: tuple, value) -> bool:
    """Pone un valor si ha cambiado. Devuelve True si cambia algo."""
    node = data
    for key in path[:-1]:
        if key not in node or not isinstance(node[key], dict):
            append_key(node, key, CommentedMap())
        node = node[key]
    key = path[-1]
    old = node.get(key) if key in node else None
    if key in node and _plain(old) == value:
        return False
    if isinstance(old, CommentedSeq) and isinstance(value, list):
        _replace_seq(old, value)
    elif isinstance(old, CommentedMap) and isinstance(value, dict):
        for k in [k for k in old if k not in value]:
            delete_key(old, k)
        for k, v in value.items():
            set_value(old, (k,), v)
    elif key in node:
        node[key] = _styled(old, value)
    else:
        append_key(node, key, _styled(None, value))
    return True


FLOW_LINE = re.compile(r"^(\s*[\w-]+: \[)([^\]#\"']*)\](\s*(?:#.*)?)$")


def _wrap(text: str) -> str:
    """Parte las listas en una línea que pasan de WIDTH, alineadas tras el corchete (como estaban)."""
    out = []
    for line in text.split("\n"):
        found = FLOW_LINE.match(line)
        if len(line) <= WIDTH or not found:
            out.append(line)
            continue
        head, items, rest = found.group(1), [i.strip() for i in found.group(2).split(",")], found.group(3)
        pad = " " * len(head)
        current = head
        for i, item in enumerate(items):
            piece = item + ("," if i < len(items) - 1 else "]")
            fresh = current in (head, pad)
            if not fresh and len(current) + 1 + len(piece) > WIDTH:
                out.append(current)
                current = pad + piece
            else:
                current += ("" if fresh else " ") + piece
        out.append(current + rest)
    return "\n".join(out)


class Store:
    """Los archivos que se editan desde la bandeja: búsqueda (config/ibiza.yaml en la cuenta principal),
    outreach.yaml y el perfil. Con `owner=False` (otra cuenta) no hay análisis completo. `cli`: si la cuenta
    puede elegir claude-cli y codex-cli (por defecto, la principal sí y las demás no)."""

    def __init__(self, ibiza: Path | None = None, outreach: Path | None = None, profile: Path | None = None,
                 owner: bool = True, cli: bool | None = None):
        self.paths = {"ibiza": Path(ibiza or common.CONFIG / "ibiza.yaml"),
                      "outreach": Path(outreach or common.CONFIG / "outreach.yaml")}
        self.profile = Path(profile or common.CONFIG / "profile.md")
        self.owner = owner
        self.cli = owner if cli is None else cli

    def groups(self, section: str) -> list[tuple[str, str, list[Field]]]:
        out = []
        for title, help_text, group in GROUPS.get(section, []):
            shown = [f if self.cli or not f.account_help else replace(f, help=f.account_help)
                     for f in group if self.owner or not f.owner_only]
            if shown:
                out.append((title, help_text, shown))
        return out

    def fields(self, section: str) -> list[Field]:
        return [f for _, _, group in self.groups(section) for f in group]

    def read_profile(self) -> str:
        try:
            return self.profile.read_text(encoding="utf-8")
        except OSError:
            return ""

    def save_profile(self, text: str) -> bool:
        """Guarda el perfil (Markdown). Devuelve False si no cambia."""
        text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").strip().split("\n")) + "\n"
        if len(text) > MAX_PROFILE:
            raise SettingsError(f"Máximo {MAX_PROFILE} caracteres.")
        if text == self.read_profile():
            return False
        self.profile.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{self.profile.name}.", dir=self.profile.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
            os.replace(tmp, self.profile)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return True

    def shown(self, name: str) -> str:
        try:
            return self.paths[name].resolve().relative_to(common.ROOT.resolve()).as_posix()
        except ValueError:
            return str(self.paths[name])

    def plain(self, name: str) -> dict:
        return yaml.safe_load(self.paths[name].read_text(encoding="utf-8")) or {}

    def load(self, name: str) -> CommentedMap:
        return _rt().load(self.paths[name].read_text(encoding="utf-8")) or CommentedMap()

    def save(self, name: str, data: CommentedMap) -> None:
        buffer = io.StringIO()
        _rt().dump(data, buffer)
        text = _wrap(buffer.getvalue())
        try:
            yaml.safe_load(text)
        except yaml.YAMLError as exc:  # nunca se deja un archivo que el bot no pueda leer
            raise SettingsError(f"No se ha guardado: el resultado no sería un YAML válido ({exc}).") from exc
        path = self.paths[name]
        fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    # --- valores para el formulario ---------------------------------------------------

    def values(self, section: str) -> dict:
        plain = {name: self.plain(name) for name in self.paths}
        out = {}
        for f in self.fields(section):
            value = get(plain[f.file], f.path, f.default)
            out[f.name] = "" if value is None else value
        return out

    # --- guardar ----------------------------------------------------------------------

    def apply(self, section: str, form) -> tuple[list[str], dict[str, str], list[str]]:
        """(etiquetas cambiadas, errores por campo, avisos). Con errores no se escribe nada."""
        if section == "sectores":
            return self.apply_sectors(form)
        if section == "mensajes":
            return self.apply_messages(form)
        values, errors, warnings = {}, {}, []
        current = self.values(section)
        for f in self.fields(section):
            try:
                values[f.name], notes = parse(f, form, self.cli)
                warnings += notes
            except CLIDisabled as exc:
                # Un modelo CLI que ya estaba y no has tocado no impide guardar lo demás.
                if form.get(f.name, "").strip() == str(current.get(f.name, "")).strip():
                    values[f.name] = current[f.name]
                else:
                    errors[f.name] = str(exc)
            except SettingsError as exc:
                errors[f.name] = str(exc)
        if section == "revisor" and "hot" in values and "warm" in values and values["warm"] >= values["hot"]:
            errors["warm"] = "Tiene que quedar por debajo de «caliente»."
        zones = None
        if section == "busqueda":
            zones, zone_errors = self._zones(form)
            errors.update(zone_errors)
        if section == "envio" and "first" in values and "total" in values and values["first"] > values["total"]:
            errors["first"] = "No puede pasar del total diario."
        if section == "firma":
            for text, html in (("sig", "sig_html"), ("short", "short_html")):
                if not values.get(text) and not values.get(html) and not values.get("name"):
                    errors[text] = "Pon una firma o tu nombre."
        if errors:
            return [], errors, warnings
        docs = {name: self.load(name) for name in self.paths}
        changed = {name: [] for name in self.paths}
        for f in self.fields(section):
            if set_value(docs[f.file], f.path, values[f.name]):
                changed[f.file].append(f.label)
        if zones is not None and self._set_zones(docs["ibiza"], zones):
            changed["ibiza"].append("Zonas")
        for name, labels in changed.items():
            if labels:
                self.save(name, docs[name])
        return [label for labels in changed.values() for label in labels], {}, warnings

    # --- zonas ------------------------------------------------------------------------

    def zones(self) -> list[tuple[str, str]]:
        return [(str(k), str(v)) for k, v in (self.plain("ibiza").get("zones") or {}).items()]

    def _zones(self, form) -> tuple[dict | None, dict]:
        if "zone-count" not in form:
            return None, {}
        errors, zones = {}, {}
        for i in range(int(form.get("zone-count") or 0)):
            key = form.get(f"zone-{i}-key", "")
            if form.get(f"zone-{i}-drop"):
                continue
            coords = form.get(f"zone-{i}-coords", "").strip()
            if not _coords_ok(coords):
                errors[f"zone-{i}"] = "Formato «latitud,longitud,radio_km», p. ej. 38.98,1.43,24."
            zones[key] = coords
        name, coords = form.get("zone-new-name", "").strip(), form.get("zone-new-coords", "").strip()
        if name or coords:
            if not ZONE_NAME.fullmatch(name):
                errors["zone-new"] = "Pon un nombre de zona (letras, de 2 a 40)."
            elif name in zones:
                errors["zone-new"] = "Ya hay una zona con ese nombre."
            elif not _coords_ok(coords):
                errors["zone-new"] = "Formato «latitud,longitud,radio_km», p. ej. 38.91,1.43,8."
            else:
                zones[name] = coords
        if not zones:
            errors["zone-new"] = "Tiene que quedar al menos una zona."
        return zones, errors

    def _set_zones(self, doc: CommentedMap, zones: dict) -> bool:
        current = doc.get("zones")
        if not isinstance(current, CommentedMap):
            doc["zones"] = current = CommentedMap()
        changed = False
        for key in [k for k in current if k not in zones]:
            delete_key(current, key)
            changed = True
        for key, coords in zones.items():
            if key in current:
                if str(current[key]) != coords:
                    current[key] = _scalar(coords, current[key])
                    changed = True
            else:
                append_key(current, key, DoubleQuotedScalarString(coords))
                changed = True
        return changed

    # --- sectores ---------------------------------------------------------------------

    def sectors(self) -> dict:
        plain = self.plain("ibiza")
        return {"sectors": plain.get("sectors") or {}, "tiers": plain.get("tiers") or {"A": 35, "B": 24, "C": 12},
                "exclude": plain.get("exclude_categories") or [], "competitors": plain.get("competitor_categories") or []}

    def apply_sectors(self, form) -> tuple[list[str], dict[str, str], list[str]]:
        errors, warnings = {}, []
        current = self.sectors()
        tiers = {}
        for tier in TIERS:
            try:
                tiers[tier] = _int(form.get(f"tier-{tier}", ""), 0, 35)
            except SettingsError as exc:
                errors[f"tier-{tier}"] = str(exc)
        sectors, dropped = {}, []
        for key in current["sectors"]:
            if form.get(f"s-{key}-drop"):
                dropped.append(key)
                continue
            sector, problems = _sector(form, f"s-{key}")
            sectors[key] = sector
            errors.update({f"s-{key}-{k}": v for k, v in problems.items()})
        new_key = form.get("s-new-key", "").strip().lower()
        if new_key or form.get("s-new-label", "").strip():
            if not SECTOR_KEY.fullmatch(new_key):
                errors["s-new-key"] = "Clave en minúsculas, sin espacios ni tildes (p. ej. gimnasios)."
            elif new_key in current["sectors"]:
                errors["s-new-key"] = "Ya existe un sector con esa clave."
            sector, problems = _sector(form, "s-new")
            errors.update({f"s-new-{k}": v for k, v in problems.items()})
            if new_key and "s-new-key" not in errors:
                sectors[new_key] = sector
        if not sectors:
            errors["s-new-key"] = "Tiene que quedar al menos un sector."
        lists = {}
        for name, path in (("exclude", "exclude_categories"), ("competitors", "competitor_categories")):
            try:
                lists[path] = _lines(form.get(name, ""), CATEGORY_PATTERN, "categoría")
            except SettingsError as exc:
                errors[name] = str(exc)
        if errors:
            return [], errors, warnings
        doc = self.load("ibiza")
        changed = []
        if set_value(doc, ("tiers",), tiers):
            changed.append("Puntos por nivel")
        node = doc.get("sectors")
        for key in dropped:
            delete_key(node, key)
            changed.append(f"Sector {key} quitado")
        for key, sector in sectors.items():
            if key not in node:
                fresh = CommentedMap()
                for k in ("label", "tier", "categories", "offer", "reviews_full", "pitch"):
                    fresh[k] = _styled(None, sector[k])
                append_key(node, key, fresh)
                changed.append(f"Sector {key} añadido")
                continue
            touched = [k for k, v in sector.items() if set_value(node[key], (k,), v)]
            if touched:
                changed.append(f"Sector {node[key].get('label') or key}")
        for path, items in lists.items():
            if set_value(doc, (path,), items):
                changed.append("Categorías excluidas" if path == "exclude_categories" else "Categorías de competencia")
        if changed:
            self.save("ibiza", doc)
        return changed, {}, warnings


    # --- mensajes: objetivos del primer contacto ------------------------------------------

    def messages(self) -> dict:
        """Objetivos del primer contacto de outreach.yaml (o los de serie) y la clave del de por defecto."""
        cfg = self.plain("outreach")
        return {"objectives": sequence.objectives(cfg), "default": sequence.objective(cfg)[0]}

    def apply_messages(self, form) -> tuple[list[str], dict[str, str], list[str]]:
        """Edita, quita y añade objetivos y elige el de por defecto (writer.objective). Las longitudes propias
        (words) de cada objetivo no se tocan."""
        errors: dict[str, str] = {}
        current = self.messages()["objectives"]
        objectives, dropped = {}, []
        for key in current:
            if form.get(f"o-{key}-drop"):
                dropped.append(key)
                continue
            item, problems = _objective(form, f"o-{key}")
            objectives[key] = item
            errors.update({f"o-{key}-{k}": v for k, v in problems.items()})
        new_label = " ".join(form.get("o-new-label", "").split())
        if new_label or form.get("o-new-goal", "").strip():
            item, problems = _objective(form, "o-new")
            key = objective_key(new_label)
            if "label" not in problems and not key:
                problems["label"] = "El nombre tiene que llevar alguna letra o número."
            elif "label" not in problems and key in current:
                problems["label"] = "Ya hay un objetivo con ese nombre."
            errors.update({f"o-new-{k}": v for k, v in problems.items()})
            if not problems:
                objectives[key] = item
        seen: dict[str, str] = {}
        for key, item in objectives.items():
            name = item["label"].lower()
            if name in seen and f"o-{key}-label" not in errors:
                errors[f"o-{key}-label" if key in current else "o-new-label"] = "Ya hay otro objetivo con ese nombre."
            seen.setdefault(name, key)
        if not objectives:
            errors["o-new-label"] = "Tiene que quedar al menos un objetivo."
        elif len(objectives) > MAX_OBJECTIVES:
            errors["o-new-label"] = f"Como mucho {MAX_OBJECTIVES} objetivos."
        default = form.get("default", "").strip().lower()
        if default in dropped:
            errors["default"] = "Es el de por defecto: elige otro antes de quitarlo."
        elif default not in objectives:
            errors["default"] = "Elige uno de la lista."
        if errors:
            return [], errors, []
        doc = self.load("outreach")
        node = doc.get("objectives")
        if not isinstance(node, CommentedMap):  # sin «objectives»: se escriben los de serie con los cambios
            node = CommentedMap()
            append_key(doc, "objectives", node)
        changed = []
        for key in dropped:
            if key in node:
                delete_key(node, key)
            changed.append(f"Objetivo «{current[key].get('label') or key}» quitado")
        for key, item in objectives.items():
            if key not in node:
                fresh = CommentedMap()
                fresh["label"] = _scalar(item["label"])
                fresh["goal"] = _folded(item["goal"])
                if item["intro"]:
                    fresh["intro"] = True
                words = (current.get(key) or {}).get("words")
                if isinstance(words, dict) and words:
                    fresh["words"] = CommentedMap({k: _styled(None, list(v)) for k, v in words.items()})
                append_key(node, key, fresh)
                changed.append(f"Objetivo «{item['label']}»" + ("" if key in current else " añadido"))
                continue
            entry = node[key]
            touched = set_value(entry, ("label",), item["label"])
            if " ".join(str(entry.get("goal") or "").split()) != item["goal"]:
                if "goal" in entry:
                    entry["goal"] = _folded(item["goal"])
                else:
                    append_key(entry, "goal", _folded(item["goal"]))
                touched = True
            if item["intro"] != bool(entry.get("intro")):
                if item["intro"]:
                    set_value(entry, ("intro",), True)
                else:
                    delete_key(entry, "intro")
                touched = True
            if touched:
                changed.append(f"Objetivo «{item['label']}»")
        if set_value(doc, ("writer", "objective"), default):
            changed.append("Objetivo por defecto")
        if changed:
            self.save("outreach", doc)
        return changed, {}, []


def objective_key(label: str) -> str:
    """Clave de un objetivo a partir de su nombre: «Pedir una reunión» -> pedir_una_reunion."""
    value = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", value).strip("_")[:30].strip("_")


def _objective(form, prefix: str) -> tuple[dict, dict]:
    problems = {}
    label = " ".join(form.get(f"{prefix}-label", "").split())
    if not 2 <= len(label) <= 60:
        problems["label"] = "Pon un nombre (de 2 a 60 caracteres)."
    goal = " ".join(form.get(f"{prefix}-goal", "").split())
    if len(goal) < 20:
        problems["goal"] = "Cuenta en una o dos frases qué buscas y qué ofreces."
    elif len(goal) > MAX_GOAL:
        problems["goal"] = f"Máximo {MAX_GOAL} caracteres."
    return {"label": label, "goal": goal, "intro": bool(form.get(f"{prefix}-intro"))}, problems


def _folded(text: str, width: int = 92) -> FoldedScalarString:
    """Texto largo en bloque plegado (>-), partido en líneas de unos `width` caracteres como los de serie."""
    folded = FoldedScalarString(text)
    breaks, start, last_space = [], 0, None
    for i, char in enumerate(text):
        if char != " ":
            continue
        if i - start > width and last_space is not None and last_space > start:
            breaks.append(last_space)
            start = last_space + 1
        last_space = i
    if len(text) - start > width and last_space is not None and last_space > start:
        breaks.append(last_space)
    folded.fold_pos = breaks
    return folded


def _sector(form, prefix: str) -> tuple[dict, dict]:
    problems = {}
    label = form.get(f"{prefix}-label", "").strip()
    if not 2 <= len(label) <= 80:
        problems["label"] = "Pon un nombre (de 2 a 80 caracteres)."
    tier = form.get(f"{prefix}-tier", "")
    if tier not in TIERS:
        problems["tier"] = "Nivel A, B o C."
    try:
        categories = _lines(form.get(f"{prefix}-categories", ""), CATEGORY, "categoría")
        if not categories:
            problems["categories"] = "Pon al menos una categoría de Google."
        elif len(categories) > 10:
            problems["categories"] = f"Máximo 10 por sector (hay {len(categories)}): DataForSEO no admite más por búsqueda."
    except SettingsError as exc:
        problems["categories"], categories = str(exc), []
    offer = form.get(f"{prefix}-offer", "web,software")
    if offer not in OFFERS:
        problems["offer"] = "Elige qué le venderías."
    try:
        reviews = _int(form.get(f"{prefix}-reviews_full", ""), 1, 5000)
    except SettingsError as exc:
        problems["reviews_full"], reviews = str(exc), 0
    pitch = " ".join(form.get(f"{prefix}-pitch", "").split())
    if len(pitch) > 300:
        problems["pitch"] = "Máximo 300 caracteres."
    return {"label": label, "tier": tier, "categories": categories, "offer": offer.split(","),
            "reviews_full": reviews, "pitch": pitch}, problems


# --- validación de cada tipo de campo ----------------------------------------------------

def _int(raw: str, lo: float | None, hi: float | None) -> int:
    try:
        value = int(str(raw).strip())
    except ValueError:
        raise SettingsError("Tiene que ser un número entero.") from None
    if lo is not None and value < lo:
        raise SettingsError(f"Como mínimo {lo:g}." if hi is None else f"Entre {lo:g} y {hi:g}.")
    if hi is not None and value > hi:
        raise SettingsError(f"Como máximo {hi:g}." if lo is None else f"Entre {lo:g} y {hi:g}.")
    return value


def _coords_ok(raw: str) -> bool:
    found = COORDS.fullmatch(raw)
    if not found:
        return False
    lat, lng, radius = (float(v) for v in found.groups())
    return -90 <= lat <= 90 and -180 <= lng <= 180 and 0 < radius <= 100


def _lines(raw: str, pattern: re.Pattern, what: str) -> list[str]:
    items = []
    for item in re.split(r"[\s,]+", raw.strip().lower()):
        if not item:
            continue
        if not pattern.fullmatch(item):
            raise SettingsError(f"«{item}» no parece una {what} de Google (minúsculas y guiones bajos, como dental_clinic).")
        if item not in items:
            items.append(item)
    return items


def _model(raw: str, field: Field, cli: bool | None = None) -> str:
    value = raw.strip()
    if not value:
        if field.empty:
            return ""
        raise SettingsError("Pon un modelo.")
    head, sep, name = value.partition("/")
    if sep and head.lower() not in PROVIDERS:
        raise SettingsError(f"Proveedor «{head}» desconocido: usa {', '.join(field.providers)}.")
    provider = head.lower() if sep else "claude-cli"
    if provider in CLI_PROVIDERS and not (cli_allowed() if cli is None else cli):
        raise CLIDisabled("Tu cuenta no puede usar claude-cli ni codex-cli (los permite la cuenta principal, en "
                          "Cuentas): usa anthropic/<modelo> u openai/<modelo>, con tu clave de aquí abajo.")
    if provider not in field.providers:
        raise SettingsError(f"Aquí solo vale {' o '.join(field.providers)}.")
    if not MODEL_NAME.fullmatch(name if sep else value):
        raise SettingsError("El nombre del modelo solo lleva letras, números, puntos y guiones.")
    return f"{provider}/{name}" if sep else value


def parse(field: Field, form, cli: bool | None = None) -> tuple[object, list[str]]:
    """Valor validado de un campo y avisos que no impiden guardar. `cli` dice si se admiten claude-cli y
    codex-cli (por defecto, lo que diga el proceso: llm.cli_allowed)."""
    raw = form.get(field.name, "")
    kind = field.kind
    if kind == "bool":
        return field.name in form, []
    if kind == "int":
        return _int(raw, field.lo, field.hi), []
    if kind == "float":
        try:
            value = float(str(raw).strip().replace(",", "."))
        except ValueError:
            raise SettingsError("Tiene que ser un número.") from None
        if (field.lo is not None and value < field.lo) or (field.hi is not None and value > field.hi):
            raise SettingsError(f"Entre {field.lo:g} y {field.hi:g}.")
        return (int(value) if value.is_integer() else value), []
    if kind == "text":
        value = " ".join(raw.split())
        if not value and not field.empty:
            raise SettingsError("No puede quedar vacío.")
        if len(value) > 200:
            raise SettingsError("Máximo 200 caracteres.")
        return value, []
    if kind == "textarea":
        value = "\n".join(line.rstrip() for line in raw.replace("\r\n", "\n").strip().split("\n"))
        if len(value) > 2000:
            raise SettingsError("Máximo 2000 caracteres.")
        if not value and not field.empty:
            raise SettingsError("No puede quedar vacío.")
        return value, []
    if kind == "html":
        value = raw.replace("\r\n", "\n").strip()
        if len(value) > 30000:
            raise SettingsError("Máximo 30 000 caracteres. Quita las imágenes incrustadas (base64) y enlázalas.")
        clean, notes = sequence.clean_html(value)
        return clean, [f"{field.label} de la firma: {note}" for note in notes]
    if kind == "footer":
        value = " ".join(raw.split())
        if not value:
            raise SettingsError("El pie es obligatorio en el email comercial: quién escribe y cómo darse de baja.")
        try:
            value.format(source="vuestra web")
        except (KeyError, IndexError, ValueError):
            raise SettingsError("Solo admite {source} entre llaves.") from None
        notes = [] if re.search(r"\bbaja\b|no (?:os )?vuelvo a escribir", value, re.I) else [
            "El pie no dice cómo darse de baja (p. ej. «contestad «baja»»): la LSSI lo exige."]
        return value, notes
    if kind == "model":
        return _model(raw, field, cli), []
    if kind == "choice":
        allowed = [c[0] if isinstance(c, tuple) else c for c in field.choices]
        if raw not in allowed:
            raise SettingsError("Elige una de las opciones.")
        return raw, []
    if kind == "days":
        try:
            days = [int(v) for v in re.split(r"[\s,;]+", raw.strip()) if v]
        except ValueError:
            raise SettingsError("Números separados por comas, p. ej. 0, 4, 11.") from None
        if not days or days[0] != 0:
            raise SettingsError("El primero es el email 1: día 0.")
        if len(days) > 3:
            raise SettingsError("Máximo 3 emails por secuencia (LSSI).")
        if any(b <= a for a, b in zip(days, days[1:])) or days[-1] > 90:
            raise SettingsError("De menor a mayor, sin repetir y hasta 90 días.")
        return days, []
    if kind == "weekdays":
        try:
            chosen = sorted({int(v) for v in form.getlist(field.name)})
        except ValueError:
            raise SettingsError("Día no válido.") from None
        if not chosen or chosen[0] < 0 or chosen[-1] > 6:
            raise SettingsError("Elige al menos un día.")
        return chosen, []
    if kind == "window":
        start, end = form.get(f"{field.name}-start", ""), form.get(f"{field.name}-end", "")
        if not (TIME.fullmatch(start) and TIME.fullmatch(end)):
            raise SettingsError("Horas en formato HH:MM.")
        if start >= end:
            raise SettingsError("La hora de inicio va antes que la de fin.")
        return [start, end], []
    raise SettingsError(f"Tipo de campo desconocido: {kind}")
