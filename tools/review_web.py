"""Bandeja local: prospectos, borradores, envío por SMTP, seguimientos y conversaciones.

Secciones (barra lateral):

    Hoy             qué toca hacer ahora, por urgencia, y el embudo de un vistazo
    Prospectos      todo el embudo: lista filtrable y ordenable con panel lateral (?sel=<id>)
    Para enviar     primeros emails listos para revisar y enviar
    Seguimientos    emails 2 y 3 que vencen, y recordatorios de «ahora no»
    Conversaciones  hilos con respuesta o en marcha
    Enviados        registro de todo lo enviado
    Lotes           cola de análisis, lotes del bot (también a medida) y sincronización del correo
    Ajustes         lotes, zonas, sectores, envío y firma (escribe en config/*.yaml)

En la ficha se puede preparar el primer email sin análisis completo (a mano o con IA) y, si ya
hay conversación, escribir un mensaje libre con su asunto y su firma.

Solo escucha en 127.0.0.1. Sin JavaScript y con CSP estricta. Los emails se envían únicamente
al pulsar «Enviar» en un borrador o en una conversación.
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import subprocess
import sys
from datetime import datetime
from html import escape
from pathlib import Path

from flask import (Flask, abort, flash, make_response, redirect, render_template, request, send_from_directory,
                   session, url_for)
from markdown_it import MarkdownIt
from markupsafe import Markup

import common
import lead_score
import mailer
import sequence
import settings_store
from autopilot import ANALYSIS_OFF_MESSAGE, analysis_progress
from crm import CRM, CRMError, MANUAL, OUTCOMES, STAGES, sync_mail
from discovery import CategoryCache, load_settings, website_url
from llm import CLI_PROVIDERS, cli_allowed
from review_queue import DECISIONS, ReviewQueue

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
}
NAV = (
    ("Bandeja", ("hoy", "enviar", "seguimientos", "conversaciones")),
    ("Prospección", ("prospectos", "enviados", "lotes")),
    ("Configuración", ("ajustes",)),
)
ICONS = {"hoy": "sun", "prospectos": "users", "enviar": "send", "seguimientos": "clock",
         "conversaciones": "chat", "enviados": "mail", "lotes": "layers", "ajustes": "sliders"}
CSP = ("default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; frame-src 'self'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")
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
    ("ganado", "Ganado", ("ganado",), "navy"),
)
PHASE_STAGES = {key: stages for key, _, stages, _ in PHASES}
CLOSED_STAGES = ("perdido", "baja", "descartado_ia", "descartado", "fuera", "descubierto")
STAGE_TONES = {
    "baja": "rose", "ganado": "navy", "perdido": "slate", "respondio": "emerald", "secuencia": "amber",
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
OUTCOME_TONES = {"interesado": "emerald", "no_ahora": "amber", "no_interesa": "slate", "ganado": "navy",
                 "perdido": "slate", "baja": "rose", "rebote": "rose", "sin_respuesta": "slate"}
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


def role_model(role: str, default: str, fallback: str = "", effort: str = "") -> dict:
    """Proveedor y modelo de un papel tal y como los resolverá la herramienta (sin claves)."""
    from llm import DEFAULT_EFFORT, PROVIDERS, parse_spec
    prefix = f"PROSPECTING_{role}_"
    provider = os.environ.get(prefix + "PROVIDER", "").strip().lower()
    model = os.environ.get(prefix + "MODEL", "").strip()
    origin = "variable de entorno"
    if not (provider or model):
        origin = "configuración"
        provider, model = parse_spec(default or fallback)
        if not provider and role == "REVIEWER":
            provider = os.environ.get("PROSPECTING_VISION_PROVIDER", "").strip().lower()
            model = os.environ.get("PROSPECTING_VISION_MODEL", "").strip()
            if provider or model:
                origin = "variables de valoración visual"
                provider = provider or ("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "openai")
    elif not provider:
        provider = (("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "openai")
                    if role == "VISION" else "claude-cli")
    effort_var = prefix + "EFFORT"
    chosen = os.environ.get(effort_var, "").strip().lower()
    effort_origin = effort_var
    if not chosen:
        chosen = effort.strip().lower() or DEFAULT_EFFORT.get(role, "")
        if effort.strip():
            effort_origin = "autopilot.effort"
        else:
            effort_origin = "Valor por defecto de Tándem" if chosen else "Valor por defecto de Codex"
    cli_off = provider in CLI_PROVIDERS and not cli_allowed()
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


def smtp_transport():
    cfg = mailer.MailConfig.from_env()
    if cfg is None:
        return None, None

    def transport(to, subject, body, in_reply_to, references, html=""):
        message = mailer.build(cfg, to, subject, body, in_reply_to, references, html)
        return mailer.send(cfg, message), cfg.from_email

    return transport, cfg


def create_app(queue: ReviewQueue, settings: dict, transport=None, mail_cfg=None, outreach: dict | None = None,
               suggester=None, spawner=None, drafter=None, store: settings_store.Store | None = None,
               config_path: Path | None = None) -> Flask:
    """`store` son los archivos que edita Ajustes (por defecto config/ibiza.yaml, o `config_path` si la
    bandeja se lanzó con --config, y config/outreach.yaml). `drafter(card, ai)` sustituye a la IA en
    «Redactar con IA» y `suggester` a la de «Sugerir respuesta» (pruebas)."""
    templates = Path(__file__).resolve().parent.parent / "templates"
    app = Flask(__name__, template_folder=str(templates), static_folder=str(templates / "review-static"))
    app.config.update(
        SECRET_KEY=os.environ.get("TANDEM_SECRET_KEY") or secrets.token_bytes(32),
        SESSION_COOKIE_SAMESITE="Strict",
        TRUSTED_HOSTS=["127.0.0.1", "localhost",
                       *[h.strip() for h in os.environ.get("TANDEM_TRUSTED_HOSTS", "").split(",") if h.strip()]],
        MAX_CONTENT_LENGTH=400_000,
    )
    auth_user, auth_pass = os.environ.get("TANDEM_AUTH_USER", ""), os.environ.get("TANDEM_AUTH_PASSWORD", "")
    if auth_user and auth_pass:
        @app.before_request
        def require_basic_auth():
            if request.path == "/healthz":
                return None
            given = request.authorization
            if (given and given.type == "basic"
                    and secrets.compare_digest((given.username or "").encode(), auth_user.encode())
                    and secrets.compare_digest((given.password or "").encode(), auth_pass.encode())):
                return None
            return make_response("Acceso restringido", 401, {"WWW-Authenticate": 'Basic realm="Tándem"'})

    @app.get("/healthz")
    def healthz():
        return "ok"

    # Copias propias: «Ajustes» las recarga en su sitio tras guardar, sin tocar las del llamador.
    settings = copy.deepcopy(settings)
    crm = CRM(queue, copy.deepcopy(outreach) if outreach is not None else None, settings)
    store = store or settings_store.Store(ibiza=config_path)
    if transport is None and mail_cfg is None:
        transport, mail_cfg = smtp_transport()
    thresholds: dict = {}

    def refresh_thresholds() -> None:
        rules = settings.get("scoring", {})
        thresholds.update(warm=int(rules.get("warm", 60)), hot=int(rules.get("hot", 80)),
                          review=int((settings.get("reviewer") or {}).get("min_score") or 85))

    def reload_config() -> None:
        """Tras guardar en Ajustes: la bandeja usa lo nuevo sin reiniciar (los procesos lanzados leen los archivos)."""
        fresh = load_settings(store.paths["ibiza"])
        settings.clear()
        settings.update(fresh)
        crm.cfg.clear()
        crm.cfg.update(store.plain("outreach"))
        refresh_thresholds()

    refresh_thresholds()
    log_path = queue.root / "bandeja-procesos.log"

    def spawn(*args: str) -> None:
        if spawner:
            spawner(args)
            return
        with log_path.open("a", encoding="utf-8") as log:
            subprocess.Popen([sys.executable, str(common.ROOT / "tools" / "prospecting_bot.py"),
                              "--data-dir", str(queue.root.resolve()), "--config", str(store.paths["ibiza"].resolve()), *args],
                             cwd=common.ROOT, env=os.environ.copy(), stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True)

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

    def counts() -> dict:
        follow = crm.followups(0)
        replied = [t for t in crm.threads("replied") if t["last_direction"] == "in"]
        ready = [d for d in crm.outbox() if d["to_addr"] and not d["suppressed"]]
        first, total = crm.sent_today()
        return {"enviar": len(ready), "seguimientos": len(follow["vencidos"]) + len(follow["hoy"]),
                "conversaciones": len(replied), "sent_today": total, "first_today": first,
                "limits": crm.limits(), "jobs": crm.pending_jobs()}

    @app.context_processor
    def globals_():
        return {"sheets": SHEETS, "nav": NAV, "icons": ICONS, "token": token(), "stages": STAGES,
                "stage_tones": STAGE_TONES, "ai_tones": AI_TONES, "thread_filters": THREAD_FILTERS,
                "thread_labels": THREAD_LABELS, "thread_tones": THREAD_TONES, "outcome_tones": OUTCOME_TONES, "outcomes": OUTCOMES, "verdicts": VERDICTS,
                "ai_labels": AI_LABELS, "band_labels": BAND_LABELS, "thresholds": thresholds, "mail_ready": transport is not None,
                "test_mode": bool(mail_cfg and mail_cfg.test_to), "mail_from": mail_cfg.from_email if mail_cfg else "",
                "signature_labels": sequence.SIGNATURE_LABELS, "manual_draft": MANUAL, "cli_allowed": cli_allowed(),
                "fmt": fmt_time, "ago": ago, "angle_text": angle_text, "pct": lambda part, whole: max(0, min(100, round(100 * part / whole))) if whole else 0}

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
        return render_template(name, sheet=sheet, tabs=counts(), **context)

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
        state = crm.sync_state(f"imap:{mail_cfg.imap_user}:{mail_cfg.imap_folder}") if mail_cfg else ""
        try:
            synced_at = (json.loads(state) or {}).get("at", "") if state else ""
        except (ValueError, AttributeError):
            synced_at = ""
        writer = crm.cfg.get("writer") or {}
        autopilot = settings.get("autopilot") or {}
        models = [
            ("Revisor IA", "decide qué merece el análisis completo", "reviewer.model (config/ibiza.yaml)",
             role_model("REVIEWER", str((settings.get("reviewer") or {}).get("model") or ""))),
            ("Análisis completo", "triaje, valoración y secuencia de emails", "autopilot.model (config/ibiza.yaml)",
             role_model("ANALYSIS", str(autopilot.get("model") or ""), "claude-cli/", str(autopilot.get("effort") or ""))),
            ("Sugerir respuesta", "borrador de respuesta en las conversaciones", "writer.model (config/outreach.yaml)",
             role_model("WRITER", str(writer.get("model") or ""), "claude-cli/" + str(writer.get("cli_model") or "sonnet"))),
            ("Valoración visual", "mira las capturas durante el escaneo", "vision.model (config/ibiza.yaml)",
             role_model("VISION", str((settings.get("vision") or {}).get("model") or ""))),
        ]
        sectors = sorted((settings.get("sectors") or {}).items(), key=lambda item: (item[1].get("tier", "C"), item[0]))
        return page("crm/lotes.html", "lotes", **analysis_queue_context(), runs=crm.runs(), events=crm.events(limit=40),
                    sync=synced_at, can_sync=bool(mail_cfg and mail_cfg.can_receive), models=models,
                    lot=settings.get("lot") or {}, zones=list(settings.get("zones") or {}), sector_list=sectors,
                    reviewer=settings.get("reviewer") or {})

    def analysis_queue_context() -> dict:
        jobs = crm.jobs()
        for job in jobs:
            slug = job["slug"]
            if job["latest"] and job["status"] in ("queued", "running", "failed") and SLUG_PATTERN.fullmatch(slug or ""):
                job["progress"] = analysis_progress(slug)
        return {"jobs": jobs, "pending": crm.pending_jobs(), "paused_job": crm.paused_analysis()}

    @app.get("/lotes/analisis")
    def analysis_queue():
        return page("crm/analysis_queue.html", "lotes", **analysis_queue_context())

    @app.post("/lotes/analisis")
    def resume_analysis_queue():
        check_token()
        action = request.form.get("accion")
        if action not in ("procesar", "saltar", "reintentar"):
            abort(400)
        if not cli_allowed():
            flash(ANALYSIS_OFF_MESSAGE)
        elif action == "procesar" and crm.paused_analysis():
            flash("Elige si quieres saltar o reintentar el análisis que falló.")
        else:
            if action != "procesar":
                job_id = request.form.get("trabajo", type=int)
                if job_id is None or not crm.resume_analysis_queue(job_id, retry=action == "reintentar"):
                    flash("La cola ha cambiado. Revisa su estado antes de seguir.")
                    return redirect(url_for("analysis_queue"), code=303)
            if crm.pending_jobs():
                spawn("worker", "--wait")
                flash({"procesar": "Cola de análisis lanzada.",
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
        if card["analysis"] and card["analysis"]["status"] == "done":
            crm.sync_draft(lead_id, card["analysis"]["slug"])
        context = lead_context(lead_id)
        card, thread = context["card"], context["thread"]
        messages = crm.messages(thread["id"]) if thread else []
        for msg in messages:
            if msg["direction"] == "out" and msg["status"] in ("draft", "failed"):
                msg["hard"], msg["soft"] = crm.lint_problems(msg)
                msg["preview"] = crm.preview(msg["id"])
        analysis_html = None
        analysis_draft = None
        if card["analysis"]:
            path = analysis_file(card["analysis"]["slug"])
            if path:
                analysis_html = render_markdown(path.read_text(encoding="utf-8"))
            if thread and thread["status"] == "draft" and thread["draft_file"] == MANUAL and card["analysis"].get("slug"):
                found = sequence.latest_draft(card["analysis"]["slug"])
                analysis_draft = found.name if found else None
        row = next((r for r in crm.lead_rows() if r["id"] == lead_id), {})
        return page("crm/lead.html", "prospectos", **context, messages=messages, analysis_html=analysis_html,
                    events=crm.events(lead_id), stage=row.get("stage", ""), row=row, analysis_draft=analysis_draft,
                    here=request.full_path.rstrip("?"), **composer(thread))

    def composer(thread: dict | None) -> dict:
        """Lo que necesita el cuadro «Escribir» de una conversación (ficha e hilo)."""
        if not thread or thread["status"] == "draft":
            return {"draft": None, "reply": None}
        draft = crm.reply_draft(thread["id"])
        reply = crm.reply_defaults(thread)
        if draft:
            draft["hard"], draft["soft"] = crm.lint_problems(draft)
            draft["preview"] = crm.preview(draft["id"])
            reply.update(to=draft["to_addr"] or reply["to"], subject=draft["subject"] or reply["subject"],
                         signature=reply["signature"] if draft.get("signature") is None else draft["signature"])
        return {"draft": draft, "reply": reply}

    @app.post("/lead/<lead_id>/preparar")
    def prepare(lead_id: str):
        """Primer email sin análisis completo: en blanco («Escribirlo yo») o redactado con IA."""
        check_token()
        if not LEAD_PATTERN.fullmatch(lead_id):
            abort(404)
        card = queue.card(lead_id) or abort(404)
        mode = request.form.get("modo")
        if mode not in ("manual", "ia"):
            abort(400)
        ai = crm.review(lead_id)
        slug = (card.get("analysis") or {}).get("slug") or ""
        angle = (ai or {}).get("hook") or ""
        try:
            if mode == "manual":
                crm.start_draft(lead_id, slug, angle=angle, note="Escrito a mano en la bandeja.")
                flash("Email 1 en blanco listo: escribe el asunto y el cuerpo. La firma y el pie se añaden al enviar.")
            else:
                if drafter:
                    result = drafter(card, ai)
                else:
                    import first_email
                    writer = crm.cfg.get("writer") or {}
                    result = first_email.draft(card, ai, crm.cfg, default=str(writer.get("model") or ""),
                                               cli_model=str(writer.get("cli_model") or "sonnet"))
                crm.start_draft(lead_id, slug, result["subjects"], result["body"], result.get("note", ""), angle)
                flash("Borrador redactado con IA. Revísalo entero antes de enviar: el lint marca lo que no puede salir.")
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
        if slug and crm.sync_draft(lead_id, slug, force=True):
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
        flash({"interested": "Guardado como «Me interesa».", "later": "Guardado para después.",
               "discarded": "Descartado.", "pending": "Ha vuelto a pendiente."}[action])
        return redirect(next_url(url_for("lead", lead_id=lead_id)), code=303)

    @app.post("/lead/<lead_id>/analizar")
    def analyze(lead_id: str):
        check_token()
        if queue.card(lead_id) is None:
            abort(404)
        if not cli_allowed():
            flash(ANALYSIS_OFF_MESSAGE)
        elif crm.enqueue(lead_id, "manual"):
            spawn("worker")
            flash("Análisis completo en cola. Puedes seguir el progreso desde Lotes.")
        else:
            flash("Ya estaba en cola o tiene un fallo pendiente de resolver en Lotes.")
        return redirect(url_for("lead", lead_id=lead_id), code=303)

    @app.post("/lead/<lead_id>/revisar")
    def ai_review(lead_id: str):
        check_token()
        if queue.card(lead_id) is None:
            abort(404)
        spawn("review", "--lead", lead_id, "--no-enqueue")
        flash("Revisor IA lanzado. Recarga en unos segundos.")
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
        if thread and thread["status"] == "draft":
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

    def edited(msg: dict) -> None:
        subject = request.form.get("subject_custom", "").strip() or request.form.get("subject", "").strip()
        crm.save_draft(msg["id"], request.form.get("to", msg["to_addr"] or ""), subject or (msg["subject"] or ""),
                       request.form.get("body", msg["body"] or ""))

    @app.post("/mensaje/<int:message_id>/guardar")
    def save_message(message_id: int):
        check_token()
        msg = crm.message(message_id) or abort(404)
        try:
            edited(msg)
            flash("Borrador guardado.")
        except CRMError as exc:
            flash(str(exc))
        return redirect(back_to(msg), code=303)

    @app.post("/mensaje/<int:message_id>/enviar")
    def send_message(message_id: int):
        check_token()
        msg = crm.message(message_id) or abort(404)
        if transport is None:
            flash("Configura el correo en .env (PROSPECTING_SMTP_HOST, PROSPECTING_MAIL_FROM...) y reinicia la bandeja.")
            return redirect(back_to(msg), code=303)
        try:
            if "body" in request.form:
                edited(msg)
            out = crm.send(message_id, transport)
            flash(f"Enviado a {out['to']}" + (" (modo prueba: ha ido a tu dirección de prueba)." if mail_cfg and mail_cfg.test_to else "."))
        except CRMError as exc:
            flash(f"No se ha enviado: {exc}")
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
                msg["hard"], msg["soft"] = crm.lint_problems(msg)
                msg["preview"] = crm.preview(msg["id"])
        return page("crm/hilo.html", "conversaciones", thread=thread, messages=messages, **composer(thread),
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
        try:
            if request.form.get("accion") == "guardar":
                crm.save_reply_draft(thread_id, body, **fields)
                flash("Mensaje guardado como borrador.")
            elif transport is None:
                crm.save_reply_draft(thread_id, body, **fields)
                flash("Guardado. Para enviar, configura el correo en .env y reinicia la bandeja.")
            else:
                out = crm.reply(thread_id, body, transport, **fields)
                flash(f"Enviado a {out['to']}" + (" (modo prueba: ha ido a tu dirección de prueba)." if mail_cfg and mail_cfg.test_to else "."))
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
        check_token()
        thread = crm.thread(thread_id) or abort(404)
        try:
            if suggester:
                result = suggester(thread, crm.messages(thread_id))
            else:
                import replies
                writer = crm.cfg.get("writer") or {}
                result = replies.suggest(thread, crm.messages(thread_id), cli_model=writer.get("cli_model") or "sonnet",
                                         default=str(writer.get("model") or ""))
            crm.save_reply_draft(thread_id, result["reply"], f"{result['type']}: {result['note']}")
            flash("Sugerencia lista en el cuadro de respuesta. Revísala antes de enviar.")
        except Exception as exc:  # el modelo puede fallar: la conversación sigue disponible
            flash(f"No se pudo sugerir una respuesta: {exc}"[:300])
        return redirect(url_for("hilo", thread_id=thread_id) + "#responder", code=303)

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
            flash(f"Marcado: {OUTCOMES.get(outcome) or 'sin estado'}.")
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

    @app.post("/lotes/sincronizar")
    def sincronizar():
        check_token()
        if not (mail_cfg and mail_cfg.can_receive):
            flash("Configura PROSPECTING_IMAP_* en .env para leer las respuestas.")
        else:
            try:
                result = sync_mail(crm, mail_cfg)
                flash(result.get("note") or f"Buzón leído: {result['read']} mensajes, {result['stored']} de prospectos.")
            except mailer.MailError as exc:
                flash(str(exc))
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
        return args

    @app.post("/lotes/lanzar")
    def lanzar():
        check_token()
        kind = request.form.get("tipo")
        try:
            if kind == "lote":
                spawn("run")
                lot = settings.get("lot") or {}
                flash(f"Lote lanzado: hasta {lot.get('limit', 45)} webs y {lot.get('max_api_calls', 45)} peticiones a "
                      "DataForSEO (se cambian en Ajustes › Lotes).")
            elif kind == "lote_medida":
                args = custom_lot(request.form)
                spawn(*args)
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
                spawn(*args)
                flash("Revisor IA lanzado" + (f": {' '.join(args[1:])}." if len(args) > 1 else " sobre lo pendiente."))
            elif kind == "cola":
                if not cli_allowed():
                    flash(ANALYSIS_OFF_MESSAGE)
                elif not crm.paused_analysis() and crm.pending_jobs():
                    spawn("worker", "--wait")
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
        return redirect(url_for("ajustes_seccion", section="lotes"))

    def settings_page(section: str, values: dict | None = None, errors: dict | None = None, form=None, status: int = 200):
        context = {"section": section, "sections": settings_store.SECTIONS, "groups": settings_store.GROUPS[section]
                   if section in settings_store.GROUPS else [], "values": values or {}, "errors": errors or {},
                   "files": {name: store.shown(name) for name in store.paths}, "weekdays": settings_store.WEEKDAYS,
                   "offers": settings_store.OFFERS, "tiers": settings_store.TIERS, "form": form}
        if section == "lotes":
            context["zones"] = store.zones()
        if section == "sectores":
            context["sec"] = store.sectors()
        return page("crm/ajustes.html", "ajustes", **context), status

    @app.get("/ajustes/<section>")
    def ajustes_seccion(section: str):
        if section not in settings_store.SECTIONS:
            abort(404)
        return settings_page(section, store.values(section))

    @app.post("/ajustes/<section>")
    def ajustes_guardar(section: str):
        check_token()
        if section not in settings_store.SECTIONS:
            abort(404)
        try:
            changed, errors, warnings = store.apply(section, request.form)
        except (OSError, settings_store.SettingsError) as exc:
            changed, errors, warnings = [], {"_": str(exc)}, []
        if errors:
            submitted = {f.name: (request.form.getlist(f.name) if f.kind == "weekdays" else
                                  [request.form.get(f"{f.name}-start", ""), request.form.get(f"{f.name}-end", "")]
                                  if f.kind == "window" else (f.name in request.form) if f.kind == "bool"
                                  else request.form.get(f.name, "")) for f in settings_store.fields(section)}
            flash("No se ha guardado nada: revisa los campos marcados.")
            return settings_page(section, submitted, errors, request.form, 400)
        reload_config()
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
        return send_from_directory(queue.assets, path, mimetype="image/png", max_age=86400)

    return app
