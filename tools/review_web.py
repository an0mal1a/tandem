"""Bandeja local: prospectos, borradores, envío por SMTP, seguimientos y conversaciones.

Secciones (barra lateral):

    Hoy             qué toca hacer ahora, por urgencia, y el embudo de un vistazo
    Prospectos      todo el embudo: lista filtrable y ordenable con panel lateral (?sel=<id>)
    Para enviar     primeros emails listos para revisar y enviar
    Seguimientos    emails 2 y 3 que vencen, y recordatorios de «ahora no»
    Conversaciones  hilos con respuesta o en marcha
    Enviados        registro de todo lo enviado
    Lotes           cola de análisis, lotes del bot y sincronización del correo

Solo escucha en 127.0.0.1. Sin JavaScript y con CSP estricta. Los emails se envían únicamente
al pulsar «Enviar» en un borrador o en una conversación.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, send_from_directory, session, url_for
from markdown_it import MarkdownIt
from markupsafe import Markup

import common
import lead_score
import mailer
import sequence
from crm import CRM, CRMError, OUTCOMES, STAGES, sync_mail
from discovery import website_url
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
}
NAV = (
    ("Bandeja", ("hoy", "enviar", "seguimientos", "conversaciones")),
    ("Prospección", ("prospectos", "enviados", "lotes")),
)
ICONS = {"hoy": "sun", "prospectos": "users", "enviar": "send", "seguimientos": "clock",
         "conversaciones": "chat", "enviados": "mail", "lotes": "layers"}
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
    chosen = os.environ.get(prefix + "EFFORT", "").strip().lower() or effort or DEFAULT_EFFORT.get(role, "")
    return {"provider": provider, "model": model, "origin": origin if provider else "",
            "valid": not provider or provider in PROVIDERS, "effort": chosen if provider == "codex-cli" else ""}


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

    def transport(to, subject, body, in_reply_to, references):
        message = mailer.build(cfg, to, subject, body, in_reply_to, references)
        return mailer.send(cfg, message), cfg.from_email

    return transport, cfg


def create_app(queue: ReviewQueue, settings: dict, transport=None, mail_cfg=None, outreach: dict | None = None,
               suggester=None, spawner=None) -> Flask:
    templates = Path(__file__).resolve().parent.parent / "templates"
    app = Flask(__name__, template_folder=str(templates), static_folder=str(templates / "review-static"))
    app.config.update(
        SECRET_KEY=secrets.token_bytes(32),
        SESSION_COOKIE_SAMESITE="Strict",
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
        MAX_CONTENT_LENGTH=200_000,
    )
    crm = CRM(queue, outreach, settings)
    if transport is None and mail_cfg is None:
        transport, mail_cfg = smtp_transport()
    rules = settings.get("scoring", {})
    thresholds = {"warm": int(rules.get("warm", 60)), "hot": int(rules.get("hot", 80)),
                  "review": int((settings.get("reviewer") or {}).get("min_score") or 85)}
    log_path = queue.root / "bandeja-procesos.log"

    def spawn(*args: str) -> None:
        if spawner:
            spawner(args)
            return
        with log_path.open("a", encoding="utf-8") as log:
            subprocess.Popen([sys.executable, str(common.ROOT / "tools" / "prospecting_bot.py"), *args],
                             cwd=common.ROOT, env=os.environ.copy(), stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True)

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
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
        return page("crm/lotes.html", "lotes", jobs=crm.jobs(), runs=crm.runs(), events=crm.events(limit=40),
                    sync=synced_at, can_sync=bool(mail_cfg and mail_cfg.can_receive), models=models)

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
        if card["analysis"]:
            path = analysis_file(card["analysis"]["slug"])
            if path:
                analysis_html = render_markdown(path.read_text(encoding="utf-8"))
        row = next((r for r in crm.lead_rows() if r["id"] == lead_id), {})
        return page("crm/lead.html", "prospectos", **context, messages=messages, analysis_html=analysis_html,
                    events=crm.events(lead_id), stage=row.get("stage", ""), row=row,
                    here=request.full_path.rstrip("?"))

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
        if crm.enqueue(lead_id, "manual"):
            spawn("worker")
            flash("Análisis completo en cola. Tarda unos minutos: la ficha se actualiza sola al terminar.")
        else:
            flash("Ya estaba en cola o analizándose.")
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
        draft = crm.reply_draft(thread_id)
        return page("crm/hilo.html", "conversaciones", thread=thread, messages=messages, draft=draft,
                    pending=[m for m in messages if m["direction"] == "out" and m["status"] == "draft" and m["step"]],
                    can_suggest=True, threads=crm.threads(status), status=status)

    @app.template_global()
    def in_list(threads: list[dict], thread_id: int) -> bool:
        return any(t["id"] == thread_id for t in threads)

    @app.post("/hilo/<int:thread_id>/responder")
    def responder(thread_id: int):
        check_token()
        crm.thread(thread_id) or abort(404)
        body = request.form.get("body", "")
        if request.form.get("accion") == "guardar":
            crm.save_reply_draft(thread_id, body)
            flash("Respuesta guardada como borrador.")
        elif transport is None:
            crm.save_reply_draft(thread_id, body)
            flash("Guardada. Para enviar, configura el correo en .env y reinicia la bandeja.")
        else:
            try:
                out = crm.reply(thread_id, body, transport)
                flash(f"Enviado a {out['to']}.")
            except CRMError as exc:
                flash(f"No se ha enviado: {exc}")
        return redirect(url_for("hilo", thread_id=thread_id), code=303)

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

    @app.post("/lotes/lanzar")
    def lanzar():
        check_token()
        kind = request.form.get("tipo")
        if kind == "lote":
            spawn("run")
            flash("Lote de descubrimiento lanzado (usa DataForSEO con los topes de config/ibiza.yaml).")
        elif kind == "revisor":
            spawn("review")
            flash("Revisor IA lanzado sobre lo pendiente.")
        elif kind == "cola":
            spawn("worker")
            flash("Procesando la cola de análisis.")
        else:
            abort(400)
        return redirect(url_for("lotes"), code=303)

    @app.get("/captures/<path:path>")
    def capture(path: str):
        if not ASSET_PATTERN.fullmatch(path):
            abort(404)
        return send_from_directory(queue.assets, path, mimetype="image/png", max_age=86400)

    return app
