"""Seguimiento comercial: revisor IA, contactos, cola de análisis, hilos de email y sugerencias.

Comparte la base de datos de la cola de prospección (pipeline/review/queue.sqlite3).

    ai_reviews    veredicto del revisor IA por ficha
    contacts      emails publicados por el negocio, con su procedencia (RGPD)
    jobs          cola de análisis completos (los lanza el revisor o el botón de la bandeja)
    threads       una conversación por negocio y dirección (la secuencia y lo que venga después);
                  channel = email, whatsapp o social (WhatsApp y redes los envía Pablo desde su móvil o su
                  cuenta y los marca aquí)
    messages      cada email, WhatsApp o mensaje por redes: borradores, enviados, recibidos, rebotes, ausencias
                  y cambios de dirección («esta dirección ya no se usa, escribid a...»)
    suppressions  bajas y rebotes: nunca se vuelve a escribir a esas direcciones (email, móvil o perfil). Una
                  baja por un canal bloquea todos los del negocio
    events        registro de todo lo que pasa (auditoría)
    runs          lotes del bot (descubrimiento, revisión, sincronización)
    tasks         procesos en segundo plano y por dónde van (tools/tasks.py)
"""
from __future__ import annotations

import json
import mimetypes
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import common
import contacts as contacts_module
import phones
import prospect_context
import sequence
import social
from review_queue import ReviewQueue
from tasks import Tasks

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_reviews (
    lead_id TEXT PRIMARY KEY, decision TEXT NOT NULL, result TEXT NOT NULL,
    model TEXT, cost REAL, reviewed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contacts (
    lead_id TEXT NOT NULL, email TEXT NOT NULL, kind TEXT, source_url TEXT, how TEXT,
    position INTEGER NOT NULL DEFAULT 0, mx INTEGER, status TEXT NOT NULL DEFAULT 'ok', found_at TEXT,
    PRIMARY KEY (lead_id, email)
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, lead_id TEXT NOT NULL,
    status TEXT NOT NULL, origin TEXT, created_at TEXT, started_at TEXT, finished_at TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS threads (
    id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id TEXT NOT NULL, slug TEXT, to_addr TEXT, subject TEXT,
    status TEXT NOT NULL DEFAULT 'draft', outcome TEXT NOT NULL DEFAULT '', angle TEXT, reader TEXT,
    source_label TEXT, whatsapp TEXT, draft_file TEXT, draft_mtime REAL, remind_at TEXT,
    created_at TEXT, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS threads_lead ON threads(lead_id);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id INTEGER NOT NULL REFERENCES threads(id),
    direction TEXT NOT NULL, step INTEGER, kind TEXT, status TEXT NOT NULL,
    subject TEXT, subjects TEXT, body TEXT, from_addr TEXT, to_addr TEXT,
    message_id TEXT, in_reply_to TEXT, refs TEXT, day_offset INTEGER, due_at TEXT,
    sent_at TEXT, received_at TEXT, classification TEXT, error TEXT, note TEXT, created_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS messages_mid ON messages(message_id) WHERE message_id IS NOT NULL AND message_id != '';
CREATE INDEX IF NOT EXISTS messages_thread ON messages(thread_id);
CREATE TABLE IF NOT EXISTS suppressions (email TEXT PRIMARY KEY, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, lead_id TEXT, thread_id INTEGER, kind TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, started_at TEXT, finished_at TEXT, summary TEXT
);
CREATE TABLE IF NOT EXISTS sync_state (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS briefings (
    lead_id TEXT PRIMARY KEY, answers TEXT NOT NULL DEFAULT '{}', notes TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT, message_id INTEGER NOT NULL, name TEXT NOT NULL, stored TEXT NOT NULL,
    mime TEXT, size INTEGER NOT NULL DEFAULT 0, created_at TEXT
);
CREATE INDEX IF NOT EXISTS attachments_message ON attachments(message_id);
"""
# Columnas añadidas después: se crean en las bases de datos que ya existían.
#   messages.html       versión HTML enviada (solo si la firma tiene HTML)
#   messages.signature  firma de un mensaje libre: '' (sin firma), corta o completa
#   threads.channel     email (o vacío, las antiguas), whatsapp o social (Instagram o Facebook)
#   threads.objective   objetivo del primer contacto (clave de «objectives» en config/outreach.yaml)
#   threads.instructions indicaciones de Pablo para la IA en el último borrador (para volver a redactar)
COLUMNS = {"messages": {"html": "TEXT", "signature": "TEXT"},
           "threads": {"channel": "TEXT", "objective": "TEXT", "instructions": "TEXT", "sender": "TEXT"},
           "jobs": {"note": "TEXT"}}
ANALYSIS_PAUSE = "analysis_queue_pause"
ANALYSIS_RETRY = "analysis_queue_retry"
# threads.draft_file de los primeros emails escritos en la bandeja (a mano o con «Redactar con IA»).
MANUAL = "bandeja"
# De dónde sale el número de un WhatsApp (la línea final del mensaje lo dice).
PHONE_SOURCE = "vuestra ficha de Google"
CLOSED_OUTCOMES = ("baja", "rebote", "no_interesa", "perdido")
# Un email que ya salió (no un WhatsApp ni un mensaje por redes), con `m` como alias de messages.
SENT_EMAIL = ("m.direction = 'out' AND m.status = 'sent' AND m.from_addr LIKE '%@%' AND m.kind NOT IN ("
              + ", ".join(f"'{kind}'" for kind in sequence.MANUAL_CHANNELS) + ")")
# Adjuntos de los emails: se guardan en <datos de la cuenta>/adjuntos/ y salen con el mensaje al enviarlo.
ATTACH_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".txt", ".csv", ".doc", ".docx",
                     ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp", ".zip", ".mp4", ".mov"}
ATTACH_MAX_FILES = 10
# Entre todos los de un email. La codificación del correo los engorda un tercio: así quedan por debajo de
# los 25 MB que aceptan Gmail y Outlook.
ATTACH_MAX_BYTES = 15 * 1024 * 1024

STAGES = {
    "baja": "Baja",
    "ganado": "Ganado",
    "boceto": "En boceto",
    "perdido": "Perdido",
    "respondio": "Respondió",
    "cambio_email": "Cambió de email",
    "secuencia": "En secuencia",
    "cerrado": "Secuencia terminada",
    "listo": "Borrador listo",
    "sin_email": "Borrador sin email",
    "analizando": "Analizando",
    "en_cola": "En cola de análisis",
    "analisis_fallido": "Análisis fallido",
    "analizado": "Analizado sin borrador",
    "aprobado": "Aprobado por IA",
    "dudoso": "Revisar a mano",
    "descartado_ia": "Descartado por IA",
    "descartado": "Descartado por ti",
    "pendiente_ia": "Pendiente de revisor",
    "puntuado": "Puntuado",
    "fuera": "Fuera de perfil",
    "descubierto": "Sin escanear",
}
STAGE_ORDER = {key: i for i, key in enumerate(STAGES)}
OUTCOMES = {
    "": "", "interesado": "Interesado", "boceto": "Boceto", "no_ahora": "Ahora no", "no_interesa": "No le interesa",
    "ganado": "Ganado", "perdido": "Perdido", "baja": "Baja", "rebote": "Rebotado",
    "sin_respuesta": "Sin respuesta", "cambio": "Cambió de email",
}
# Cómo se supo una dirección que no salió de su web: la dio el propio negocio al contestar.
LEARNED = {"autorespuesta": "vuestra respuesta automática", "respuesta": "vuestra respuesta"}
# Versión de la lectura del buzón. Al subirla, la siguiente lectura vuelve a repasar todo desde el primer
# envío (lo ya guardado no se duplica): 2 = asocia también por dominio y distingue los cambios de dirección.
SYNC_VERSION = 2
_SYNC_LOCKS: dict[str, threading.Lock] = {}
_SYNC_LOCKS_GUARD = threading.Lock()


class CRMError(RuntimeError):
    pass


def channel_of(thread: dict | None) -> str:
    channel = (thread or {}).get("channel") or ""
    return channel if channel in sequence.MANUAL_CHANNELS else "email"


def manual_label(kind: str, address: str = "") -> str:
    """«WhatsApp», «Instagram» o «Facebook»: por dónde va un mensaje que envía Pablo a mano."""
    if kind == "social":
        label = social.network_label(address)
        return label if label != "redes" else "redes sociales"
    return "WhatsApp"


def address_for(kind: str, raw: str) -> str:
    """Dirección normalizada según el canal: móvil (+34...), perfil (https://www.instagram.com/x/) o email."""
    if kind == "whatsapp":
        return phones.normalize(raw)
    if kind == "social":
        return social.normalize(raw)
    return (raw or "").strip().lower()


def pause_message(pause: dict) -> str:
    """«La cola está en pausa desde que falló el análisis de X (motivo). En Lotes...»."""
    reason = f" ({pause['error'][:120].rstrip('.')})" if pause.get("error") else ""
    return (f"La cola está en pausa desde que falló el análisis de {pause['name']}{reason}. En la cola de análisis, "
            "elige «Reintentar el fallido y continuar» o «Saltar el fallo y continuar».")


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def source_label(contact: dict | None) -> str:
    """Dónde se encontró la dirección, para el pie legal («Os escribo... porque aparece en {source}»)."""
    if (contact or {}).get("how") in LEARNED:
        return LEARNED[contact["how"]]
    where = ((contact or {}).get("source_url") or "").lower()
    for needle, label in (("google", "vuestra ficha de Google"), ("instagram", "vuestro Instagram"),
                          ("facebook", "vuestra página de Facebook"), ("linkedin", "vuestro LinkedIn")):
        if needle in where:
            return label
    return "vuestra web"


def _domain(address: str | None) -> str:
    return (address or "").lower().rpartition("@")[2] if "@" in (address or "") else ""


def proposed_addresses(old: str, sender: str, body: str, ours=()) -> list[str]:
    """Adónde dice el negocio que escribamos cuando la dirección `old` ya no se usa: las que da el aviso
    y, si contesta una persona desde otra dirección, la suya."""
    import mailer
    found = mailer.moved_to(body, [old, *ours])
    sender = (sender or "").lower()
    if (sender and sender != (old or "").lower() and sender not in ours and sender not in found
            and not mailer.NOT_A_CONTACT.match(sender.partition("@")[0]) and not mailer.BOUNCE_FROM.search(sender)):
        found.append(sender)
    return found


def _json(raw: str | None, default=None):
    if not raw:
        return {} if default is None else default
    try:
        return json.loads(raw)
    except ValueError:
        return {} if default is None else default


def attachment_name(raw: str) -> str:
    """Nombre con el que sale un adjunto: sin carpetas, sin caracteres de control ni los que Windows no
    acepta, y de largo razonable (conserva tildes y espacios)."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "", name).strip(" .")
    if len(name) > 120:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:110] + dot + ext[:9]) if dot else name[:120]
    return name or "adjunto"


def size_label(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB".replace(".", ",")
    return f"{max(1, round(size / 1024))} KB"


@dataclass
class Limits:
    first: int
    total: int


class CRM:
    def __init__(self, queue: ReviewQueue, outreach: dict | None = None, settings: dict | None = None):
        self.queue = queue
        self.cfg = outreach if outreach is not None else sequence.load_outreach()
        self.settings = settings or {}
        tz = (self.cfg.get("sequence") or {}).get("timezone") or "Europe/Madrid"
        self.tz = ZoneInfo(tz)
        with closing(self.connect()) as conn:
            conn.executescript(SCHEMA)
            for table, columns in COLUMNS.items():
                have = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                for column, kind in columns.items():
                    if column not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
                        if (table, column) == ("threads", "sender"):
                            # Las conversaciones de antes: su buzón es el del último email que salió.
                            conn.execute(f"""UPDATE threads SET sender = (SELECT lower(m.from_addr) FROM messages m
                                             WHERE m.thread_id = threads.id AND {SENT_EMAIL}
                                             ORDER BY m.sent_at DESC, m.id DESC LIMIT 1)""")
            # Adopta el último fallo de las colas anteriores a la pausa explícita.
            conn.execute("""INSERT OR IGNORE INTO sync_state(key, value)
                            SELECT ?, COALESCE((SELECT CASE WHEN status = 'failed' THEN CAST(id AS TEXT) END
                                FROM jobs WHERE kind = 'analyze' AND status IN ('running', 'done', 'failed')
                                ORDER BY COALESCE(finished_at, started_at) DESC, id DESC LIMIT 1), '')""",
                         (ANALYSIS_PAUSE,))
            conn.commit()
        self.tasks = Tasks(self.connect)
        self.prune_attachments()
        self.fill_followups()

    def connect(self) -> sqlite3.Connection:
        return self.queue.connect()

    # --- utilidades ------------------------------------------------------------------

    def today(self) -> date:
        return datetime.now(self.tz).date()

    def local(self, iso: str | None) -> datetime | None:
        if not iso:
            return None
        try:
            return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(self.tz)
        except ValueError:
            return None

    def log(self, conn: sqlite3.Connection, kind: str, detail: str, lead_id: str = "", thread_id: int | None = None) -> None:
        conn.execute("INSERT INTO events(at, lead_id, thread_id, kind, detail) VALUES (?, ?, ?, ?, ?)",
                     (common.now_iso(), lead_id, thread_id, kind, detail[:2000]))

    def events(self, lead_id: str = "", limit: int = 50) -> list[dict]:
        with closing(self.connect()) as conn:
            sql = "SELECT * FROM events" + (" WHERE lead_id = ?" if lead_id else "") + " ORDER BY id DESC LIMIT ?"
            rows = conn.execute(sql, ((lead_id, limit) if lead_id else (limit,))).fetchall()
        return [dict(r) for r in rows]

    # --- revisor IA ------------------------------------------------------------------

    def for_review(self, min_score: int, limit: int, ids: list[str] | None = None, redo: bool = False) -> list[str]:
        with closing(self.connect()) as conn:
            if ids:
                marks = ",".join("?" * len(ids))
                rows = conn.execute(f"SELECT id FROM leads WHERE id IN ({marks}) AND assessment IS NOT NULL", ids).fetchall()
                return [r["id"] for r in rows]
            rows = conn.execute("""
                SELECT l.id FROM leads l LEFT JOIN ai_reviews r ON r.lead_id = l.id
                WHERE l.assessment IS NOT NULL AND (r.lead_id IS NULL OR ?) AND l.decision != 'discarded'
                  AND json_extract(l.assessment, '$.status') != 'skipped' AND l.priority >= ?
                ORDER BY l.priority DESC, l.assessed_at DESC LIMIT ?
            """, (int(redo), min_score, limit)).fetchall()
        return [r["id"] for r in rows]

    def save_review(self, lead_id: str, result: dict, model: str, cost: float | None) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO ai_reviews VALUES (?, ?, ?, ?, ?, ?)",
                         (lead_id, result["decision"], json.dumps(result, ensure_ascii=False), model, cost, common.now_iso()))
            self.log(conn, "revisor", f"{result['decision']}: {result.get('summary', '')}", lead_id)

    def review(self, lead_id: str) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM ai_reviews WHERE lead_id = ?", (lead_id,)).fetchone()
        if not row:
            return None
        return {**_json(row["result"]), "model": row["model"], "cost": row["cost"], "reviewed_at": row["reviewed_at"]}

    # --- contactos -------------------------------------------------------------------

    def save_contacts(self, lead_id: str, found: list[dict], mx: dict[str, bool | None] | None = None) -> None:
        mx = mx or {}
        with closing(self.connect()) as conn, conn:
            existing = {r["email"]: r for r in conn.execute("SELECT * FROM contacts WHERE lead_id = ?", (lead_id,))}
            for position, item in enumerate(found):
                email = item["email"].lower()
                domain = email.partition("@")[2]
                status = existing[email]["status"] if email in existing else ("sin_mx" if mx.get(domain) is False else "ok")
                conn.execute("""
                    INSERT INTO contacts(lead_id, email, kind, source_url, how, position, mx, status, found_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(lead_id, email) DO UPDATE SET kind = excluded.kind, source_url = excluded.source_url,
                        how = excluded.how, position = excluded.position, mx = excluded.mx
                """, (lead_id, email, item.get("kind", ""), item.get("source_url", ""), item.get("how", ""), position,
                      None if mx.get(domain) is None else int(bool(mx[domain])), status, common.now_iso()))

    def contacts(self, lead_id: str) -> list[dict]:
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT * FROM contacts WHERE lead_id = ? ORDER BY status != 'ok', position", (lead_id,)).fetchall()
        return [dict(r) for r in rows]

    def contact(self, lead_id: str, email: str) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM contacts WHERE lead_id = ? AND email = ?",
                               (lead_id, (email or "").lower())).fetchone()
        return dict(row) if row else None

    def best_contact(self, lead_id: str) -> dict | None:
        return next((c for c in self.contacts(lead_id) if c["status"] == "ok"), None)

    def lead_phone(self, lead_id: str) -> str:
        """Teléfono de la ficha de Google, tal cual."""
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT json_extract(business, '$.phone') FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return str(row[0] or "") if row else ""

    def lead_profiles(self, lead_id: str) -> list[str]:
        """Perfiles de Instagram y Facebook que el negocio enlaza: desde su ficha de Google y desde su web."""
        with closing(self.connect()) as conn:
            row = conn.execute("""SELECT json_extract(business, '$.url'),
                                         json_extract(assessment, '$.scan.social_links') FROM leads WHERE id = ?""",
                               (lead_id,)).fetchone()
        if not row:
            return []
        found = [social.normalize(row[0] or "")] + [social.normalize(u) for u in _json(row[1], []) or []]
        return list(dict.fromkeys(u for u in found if u))

    def lead_addresses(self, lead_id: str) -> list[str]:
        """Todas las direcciones del negocio en la bandeja: emails, móvil, perfiles y las de sus conversaciones."""
        found = [c["email"] for c in self.contacts(lead_id)] + [phones.normalize(self.lead_phone(lead_id))]
        found += self.lead_profiles(lead_id)
        with closing(self.connect()) as conn:
            found += [r[0] or "" for r in conn.execute("SELECT to_addr FROM threads WHERE lead_id = ?", (lead_id,))]
        return list(dict.fromkeys(a.lower() for a in found if a))

    def channel_ready(self, lead_id: str) -> dict[str, bool]:
        """Qué canales tienen una dirección que el negocio publica."""
        return {"email": bool(self.best_contact(lead_id)), "whatsapp": phones.is_mobile(self.lead_phone(lead_id)),
                "social": bool(self.lead_profiles(lead_id))}

    def channel_order(self) -> list[str]:
        order = [c for c in (self.cfg.get("writer") or {}).get("channels") or [] if c in sequence.CHANNELS]
        return order + [c for c in ("email", "whatsapp", "social") if c not in order]

    def default_channel(self, lead_id: str) -> str:
        """El primero de writer.channels (por defecto email, whatsapp, social) para el que el negocio publica
        una dirección: email, un móvil en su ficha o un perfil de Instagram o Facebook enlazado."""
        ready = self.channel_ready(lead_id)
        return next((c for c in self.channel_order() if ready[c]), "email")

    def suppressed(self, email: str) -> bool:
        with closing(self.connect()) as conn:
            return conn.execute("SELECT 1 FROM suppressions WHERE email = ?", (email.lower(),)).fetchone() is not None

    def suppress(self, conn: sqlite3.Connection, email: str, reason: str) -> None:
        conn.execute("INSERT OR IGNORE INTO suppressions VALUES (?, ?, ?)", (email.lower(), reason, common.now_iso()))

    def suppress_lead(self, conn: sqlite3.Connection, lead_id: str, reason: str = "baja") -> None:
        """Una baja por un canal es una baja en todos: emails, móvil y perfiles del negocio."""
        for address in self.lead_addresses(lead_id):
            self.suppress(conn, address, reason)

    # --- cola de análisis ------------------------------------------------------------

    def enqueue(self, lead_id: str, origin: str, kind: str = "analyze") -> bool:
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            busy = conn.execute("""SELECT 1 FROM jobs WHERE lead_id = ? AND kind = ? AND
                                   (status IN ('queued', 'running') OR
                                    id = (SELECT CAST(value AS INTEGER) FROM sync_state WHERE key = ?))""",
                                (lead_id, kind, ANALYSIS_PAUSE)).fetchone()
            if busy:
                return False
            conn.execute("INSERT INTO jobs(kind, lead_id, status, origin, created_at) VALUES (?, ?, 'queued', ?, ?)",
                         (kind, lead_id, origin, common.now_iso()))
            self.log(conn, "cola", f"Análisis completo en cola ({origin}).", lead_id)
        return True

    def approved_waiting(self, limit: int) -> list[str]:
        """Lo que el revisor IA mandó analizar y nunca entró en la cola (p. ej. por el tope diario): sin
        trabajo de análisis, sin análisis hecho y sin descartar ni aplazar. Confianza alta primero."""
        if limit <= 0:
            return []
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT r.lead_id FROM ai_reviews r JOIN leads l ON l.id = r.lead_id
                WHERE r.decision = 'analizar' AND l.decision IN ('pending', 'interested')
                  AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.lead_id = r.lead_id AND j.kind = 'analyze')
                  AND NOT EXISTS (SELECT 1 FROM analyses a WHERE a.lead_id = r.lead_id)
                ORDER BY json_extract(r.result, '$.confidence') != 'alta', l.priority DESC, r.reviewed_at
                LIMIT ?""", (limit,)).fetchall()
        return [row["lead_id"] for row in rows]

    def auto_jobs_today(self) -> int:
        start = datetime.combine(self.today(), datetime.min.time(), self.tz).astimezone(timezone.utc)
        with closing(self.connect()) as conn:
            return conn.execute("SELECT COUNT(*) FROM jobs WHERE origin = 'revisor' AND created_at >= ?",
                                (start.strftime("%Y-%m-%dT%H:%M:%SZ"),)).fetchone()[0]

    def next_job(self) -> dict | None:
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""SELECT * FROM jobs WHERE status = 'queued'
                                  AND NOT EXISTS (SELECT 1 FROM sync_state WHERE key = ? AND value != '')
                                  ORDER BY id = (SELECT CAST(value AS INTEGER) FROM sync_state WHERE key = ?) DESC, id
                                  LIMIT 1""", (ANALYSIS_PAUSE, ANALYSIS_RETRY)).fetchone()
            if not row:
                return None
            now = common.now_iso()
            conn.execute("UPDATE jobs SET status = 'running', started_at = ? WHERE id = ?", (now, row["id"]))
            return {**dict(row), "status": "running", "started_at": now}

    def finish_job(self, job_id: int, ok: bool, error: str = "", note: str = "") -> None:
        """Cierra un trabajo. Uno fallido pone la cola en pausa. `note` dice qué se hizo cuando no fue un
        análisis completo (p. ej. sin web propia: el mensaje que se preparó)."""
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE jobs SET status = ?, finished_at = ?, error = ?, note = ? WHERE id = ?",
                         ("done" if ok else "failed", common.now_iso(), error[:1000], note[:600] or None, job_id))
            conn.execute("DELETE FROM sync_state WHERE key = ? AND value = ?", (ANALYSIS_RETRY, str(job_id)))
            if not ok:
                conn.execute("INSERT OR REPLACE INTO sync_state VALUES (?, ?)", (ANALYSIS_PAUSE, str(job_id)))

    def paused_analysis(self) -> int | None:
        value = self.sync_state(ANALYSIS_PAUSE)
        return int(value) if value else None

    def analysis_pause(self) -> dict | None:
        """Por qué está parada la cola de análisis: el trabajo que falló, su negocio, el error y cuántos
        esperan. None si no está en pausa."""
        job_id = self.paused_analysis()
        if not job_id:
            return None
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT lead_id, error, finished_at FROM jobs WHERE id = ?", (job_id,)).fetchone()
        lead_id = row["lead_id"] if row else ""
        card = self.queue.card(lead_id) if lead_id else None
        name = ((card or {}).get("business") or {}).get("name") or lead_id or f"el trabajo {job_id}"
        error = " ".join(((row["error"] if row else "") or "").split())
        return {"job_id": job_id, "lead_id": lead_id, "name": name, "error": error,
                "since": (row["finished_at"] if row else "") or "", "pending": self.pending_jobs()}


    def latest_analysis_job(self, lead_id: str) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM jobs WHERE lead_id = ? AND kind = 'analyze' ORDER BY id DESC LIMIT 1",
                               (lead_id,)).fetchone()
        return dict(row) if row else None

    def resume_analysis_queue(self, job_id: int, retry: bool) -> bool:
        """Reencola el fallo con prioridad o lo deja en el historial y desbloquea la cola."""
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            paused = conn.execute("SELECT value FROM sync_state WHERE key = ?", (ANALYSIS_PAUSE,)).fetchone()[0]
            if paused != str(job_id) and (paused or not retry):
                return False
            if retry:
                changed = conn.execute("""UPDATE jobs AS j SET status = 'queued', started_at = NULL,
                                          finished_at = NULL, error = NULL WHERE id = ? AND kind = 'analyze'
                                          AND status = 'failed' AND NOT EXISTS (
                                              SELECT 1 FROM jobs AS newer WHERE newer.lead_id = j.lead_id
                                              AND newer.kind = j.kind AND (newer.id > j.id OR newer.status IN ('queued', 'running')))
                                          AND NOT EXISTS (SELECT 1 FROM jobs WHERE status = 'running')
                                          AND NOT EXISTS (SELECT 1 FROM sync_state WHERE key = ?)""",
                                       (job_id, ANALYSIS_RETRY)).rowcount
                if not changed:
                    return False
                conn.execute("INSERT INTO sync_state VALUES (?, ?)", (ANALYSIS_RETRY, str(job_id)))
            conn.execute("UPDATE sync_state SET value = '' WHERE key = ?", (ANALYSIS_PAUSE,))
        return True

    def reset_running_jobs(self) -> None:
        """Con el bloqueo del trabajador tomado, un trabajo 'running' es de un proceso que murió."""
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE jobs SET status = 'queued', started_at = NULL WHERE status = 'running'")

    def jobs(self, limit: int = 60) -> list[dict]:
        with closing(self.connect()) as conn:
            rows = conn.execute("""SELECT j.*, json_extract(l.business, '$.name') AS name, a.slug,
                                          j.id = (SELECT MAX(last.id) FROM jobs last WHERE last.lead_id = j.lead_id
                                                  AND last.kind = j.kind) AS latest
                                   FROM jobs j LEFT JOIN leads l ON l.id = j.lead_id
                                   LEFT JOIN analyses a ON a.lead_id = j.lead_id
                                   ORDER BY CASE WHEN j.status = 'running' THEN 0
                                       WHEN j.id = (SELECT CAST(value AS INTEGER) FROM sync_state WHERE key = ?) THEN 1
                                       WHEN j.status = 'queued' THEN 2 ELSE 3 END,
                                       CASE WHEN j.id = (SELECT CAST(value AS INTEGER) FROM sync_state WHERE key = ?) THEN 0 ELSE 1 END,
                                       CASE WHEN j.status = 'queued' THEN j.id ELSE -j.id END LIMIT ?""",
                                (ANALYSIS_PAUSE, ANALYSIS_RETRY, limit)).fetchall()
        return [dict(r) for r in rows]

    def pending_jobs(self) -> int:
        with closing(self.connect()) as conn:
            return conn.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued', 'running')").fetchone()[0]

    # --- lotes -----------------------------------------------------------------------

    def start_run(self, kind: str) -> int:
        with closing(self.connect()) as conn, conn:
            return conn.execute("INSERT INTO runs(kind, started_at) VALUES (?, ?)", (kind, common.now_iso())).lastrowid

    def finish_run(self, run_id: int, summary: dict) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE runs SET finished_at = ?, summary = ? WHERE id = ?",
                         (common.now_iso(), json.dumps(summary, ensure_ascii=False), run_id))

    def runs(self, limit: int = 30) -> list[dict]:
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(r), "summary": _json(r["summary"])} for r in rows]

    def last_run(self, kind: str) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM runs WHERE kind = ? AND finished_at IS NOT NULL ORDER BY id DESC LIMIT 1",
                               (kind,)).fetchone()
        return {**dict(row), "summary": _json(row["summary"])} if row else None

    # --- borradores e hilos ----------------------------------------------------------

    def thread(self, thread_id: int) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("""SELECT t.*, json_extract(l.business, '$.name') AS name FROM threads t
                                  LEFT JOIN leads l ON l.id = t.lead_id WHERE t.id = ?""", (thread_id,)).fetchone()
        return dict(row) if row else None

    def current_thread(self, lead_id: str) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT id FROM threads WHERE lead_id = ? ORDER BY id DESC LIMIT 1", (lead_id,)).fetchone()
        return self.thread(row["id"]) if row else None

    def messages(self, thread_id: int) -> list[dict]:
        with closing(self.connect()) as conn:
            rows = conn.execute("""SELECT * FROM messages WHERE thread_id = ?
                                   ORDER BY COALESCE(sent_at, received_at, '9999'), id""", (thread_id,)).fetchall()
            files: dict[int, list[dict]] = {}
            for att in conn.execute("""SELECT * FROM attachments WHERE message_id IN
                                       (SELECT id FROM messages WHERE thread_id = ?) ORDER BY id""", (thread_id,)):
                files.setdefault(att["message_id"], []).append({**dict(att), "size_label": size_label(att["size"])})
        out = []
        for row in rows:
            item = dict(row)
            item["subjects"] = _json(row["subjects"], [])
            item["attachments"] = files.get(row["id"], [])
            out.append(item)
        return out

    def message(self, message_id: int) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        if not row:
            return None
        return {**dict(row), "subjects": _json(row["subjects"], []), "attachments": self.attachments(message_id)}

    # --- adjuntos ---------------------------------------------------------------------

    @property
    def attachment_dir(self) -> Path:
        return self.queue.root / "adjuntos"

    def attachments(self, message_id: int) -> list[dict]:
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT * FROM attachments WHERE message_id = ? ORDER BY id", (message_id,)).fetchall()
        return [{**dict(row), "size_label": size_label(row["size"])} for row in rows]

    def attachment(self, attachment_id: int) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM attachments WHERE id = ?", (attachment_id,)).fetchone()
        return {**dict(row), "path": self.attachment_dir / row["stored"]} if row else None

    def add_attachments(self, message_id: int, files: list[tuple[str, bytes]]) -> list[str]:
        """Adjunta archivos (nombre, contenido) a un email en borrador. Devuelve los nombres guardados.
        Solo emails (WhatsApp y redes se envían fuera), tipos de ATTACH_EXTENSIONS y, entre todos los del
        mensaje, como mucho ATTACH_MAX_FILES archivos y ATTACH_MAX_BYTES."""
        if not files:
            return []
        msg = self.message(message_id)
        if not msg or msg["direction"] != "out" or msg["status"] not in ("draft", "failed"):
            raise CRMError("Ese mensaje ya no es un borrador: no se le pueden añadir adjuntos.")
        if msg["kind"] in sequence.MANUAL_CHANNELS:
            raise CRMError("Los adjuntos solo van en emails: por WhatsApp o redes los mandas tú desde allí.")
        ready = []
        for raw_name, data in files:
            name = attachment_name(raw_name)
            ext = Path(name).suffix.lower()
            if ext not in ATTACH_EXTENSIONS:
                raise CRMError(f"«{name}»: ese tipo de archivo no se adjunta. Valen PDF, imágenes, documentos de "
                               "Office o LibreOffice, texto, CSV, ZIP y vídeo (MP4 o MOV).")
            if not data:
                raise CRMError(f"«{name}» está vacío.")
            ready.append((name, ext, data))
        have = msg["attachments"]
        if len(have) + len(ready) > ATTACH_MAX_FILES:
            raise CRMError(f"Como mucho {ATTACH_MAX_FILES} adjuntos por email.")
        total = sum(a["size"] for a in have) + sum(len(data) for _, _, data in ready)
        if total > ATTACH_MAX_BYTES:
            raise CRMError(f"Los adjuntos suman {size_label(total)} y el máximo por email es "
                           f"{size_label(ATTACH_MAX_BYTES)}. Para algo más grande, mejor un enlace.")
        self.attachment_dir.mkdir(parents=True, exist_ok=True)
        now = common.now_iso()
        with closing(self.connect()) as conn, conn:
            for name, ext, data in ready:
                stored = f"{secrets.token_hex(12)}{ext}"
                (self.attachment_dir / stored).write_bytes(data)
                conn.execute("""INSERT INTO attachments(message_id, name, stored, mime, size, created_at)
                                VALUES (?, ?, ?, ?, ?, ?)""",
                             (message_id, name, stored, mimetypes.guess_type(name)[0] or "application/octet-stream",
                              len(data), now))
        return [name for name, _, _ in ready]

    def remove_attachment(self, message_id: int, attachment_id: int) -> str:
        """Quita un adjunto de un borrador y borra su archivo. Devuelve su nombre."""
        msg = self.message(message_id)
        if not msg or msg["status"] not in ("draft", "failed"):
            raise CRMError("Ese mensaje ya no es un borrador.")
        item = self.attachment(attachment_id)
        if not item or item["message_id"] != message_id:
            raise CRMError("Ese adjunto no es de este mensaje.")
        with closing(self.connect()) as conn, conn:
            conn.execute("DELETE FROM attachments WHERE id = ?", (attachment_id,))
        item["path"].unlink(missing_ok=True)
        return item["name"]

    def attachment_files(self, message_id: int) -> list[tuple[str, bytes, str]]:
        """(nombre, contenido, tipo MIME) de los adjuntos de un mensaje, para el envío."""
        out = []
        for item in self.attachments(message_id):
            try:
                data = (self.attachment_dir / item["stored"]).read_bytes()
            except OSError as exc:
                raise CRMError(f"No encuentro el archivo de «{item['name']}»: quítalo y vuelve a adjuntarlo.") from exc
            out.append((item["name"], data, item["mime"] or "application/octet-stream"))
        return out

    def prune_attachments(self, min_age: float = 3600) -> None:
        """Limpia los adjuntos de borradores que ya no existen y los archivos que no son de ningún mensaje
        (con `min_age` segundos de margen, por si otro proceso está adjuntando en ese momento)."""
        with closing(self.connect()) as conn, conn:
            conn.execute("DELETE FROM attachments WHERE message_id NOT IN (SELECT id FROM messages)")
            keep = {row[0] for row in conn.execute("SELECT stored FROM attachments")}
        if not self.attachment_dir.is_dir():
            return
        now = time.time()
        for path in self.attachment_dir.iterdir():
            try:
                if path.is_file() and path.name not in keep and now - path.stat().st_mtime > min_age:
                    path.unlink()
            except OSError:
                pass

    @staticmethod
    def _first_draft_attachments(conn: sqlite3.Connection, thread_id: int) -> list[int]:
        """Adjuntos del email 1 en borrador, para pasarlos al nuevo cuando se rehace el borrador."""
        return [row[0] for row in conn.execute("""SELECT a.id FROM attachments a JOIN messages m ON m.id = a.message_id
                                                  WHERE m.thread_id = ? AND m.step = 1
                                                  AND m.status IN ('draft', 'failed')""", (thread_id,))]

    @staticmethod
    def _move_attachments(conn: sqlite3.Connection, ids: list[int], message_id: int | None) -> None:
        if ids and message_id:
            conn.execute(f"UPDATE attachments SET message_id = ? WHERE id IN ({','.join('?' * len(ids))})",
                         (message_id, *ids))

    def sync_draft(self, lead_id: str, slug: str, force: bool = False) -> bool:
        """Importa (o actualiza) la secuencia que dejó el análisis si es más nueva que la guardada y
        aún no se ha enviado nada. Un borrador escrito en la bandeja solo se sustituye con `force`.
        Devuelve True si hay cambios."""
        if not slug:
            return False
        path = sequence.latest_draft(slug)
        if path is None:
            return False
        mtime = path.stat().st_mtime
        thread = self.current_thread(lead_id)
        if thread and thread["status"] == "draft" and thread["draft_file"] == MANUAL and not force:
            return False
        if thread and (thread["status"] != "draft" or (thread["draft_file"] == path.name and (thread["draft_mtime"] or 0) >= mtime)):
            return False
        seq = sequence.parse(path.read_text(encoding="utf-8"))
        if not seq.steps and not seq.whatsapp and not seq.social:
            return False
        contact = self.best_contact(lead_id)
        to = seq.to or (contact["email"] if contact else "")
        source = source_label(contact) if contact and to == contact["email"] else "vuestra web"
        # Sin email y con móvil (o si el redactor lo pidió con «Canal: whatsapp»), el borrador es el WhatsApp;
        # con «Canal: instagram» (o sin email ni WhatsApp y con perfil), el mensaje por redes.
        ficha = phones.normalize(self.lead_phone(lead_id))
        phone = seq.phone or ficha
        profile = seq.profile or next(iter(self.lead_profiles(lead_id)), "")
        channel = "email"
        if seq.whatsapp and (seq.channel == "whatsapp" or (not seq.steps and not seq.social)
                             or (not to and phones.is_mobile(phone))):
            channel = "whatsapp"
        if seq.social and (seq.channel == "social" or (not seq.steps and channel != "whatsapp")):
            channel = "social"
        if channel == "whatsapp":
            to, source = phone, PHONE_SOURCE if phone == ficha else "vuestra web"
        elif channel == "social":
            to, source = profile, social.network_label(profile)
        objective = sequence.objective(self.cfg, seq.objective)[0]
        max_steps = int((self.cfg.get("sequence") or {}).get("max_steps") or 3)
        now = common.now_iso()
        kept: list[int] = []
        with closing(self.connect()) as conn, conn:
            if thread:
                thread_id = thread["id"]
                kept = self._first_draft_attachments(conn, thread_id)
                conn.execute("DELETE FROM messages WHERE thread_id = ? AND status IN ('draft', 'failed')", (thread_id,))
                conn.execute("""UPDATE threads SET slug = ?, to_addr = ?, angle = ?, reader = ?, source_label = ?, whatsapp = ?,
                                channel = ?, objective = ?, draft_file = ?, draft_mtime = ?, updated_at = ? WHERE id = ?""",
                             (slug, to, seq.angle, seq.reader, source, seq.whatsapp, channel, objective, path.name, mtime,
                              now, thread_id))
            else:
                thread_id = conn.execute("""INSERT INTO threads(lead_id, slug, to_addr, status, angle, reader, source_label,
                                            whatsapp, channel, objective, draft_file, draft_mtime, created_at, updated_at)
                                            VALUES (?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                         (lead_id, slug, to, seq.angle, seq.reader, source, seq.whatsapp, channel, objective,
                                          path.name, mtime, now, now)).lastrowid
            if channel in sequence.MANUAL_CHANNELS:
                conn.execute("""INSERT INTO messages(thread_id, direction, step, kind, status, subject, subjects, body,
                                to_addr, day_offset, created_at) VALUES (?, 'out', 1, ?, 'draft', '', '[]', ?, ?, 0, ?)""",
                             (thread_id, channel, seq.whatsapp if channel == "whatsapp" else seq.social, to, now))
                self.log(conn, "borrador", f"Mensaje por {manual_label(channel, to)} importado de {path.name}.",
                         lead_id, thread_id)
                return True
            for step in seq.steps[:max_steps]:
                new_id = conn.execute("""INSERT INTO messages(thread_id, direction, step, kind, status, subject, subjects,
                                         body, to_addr, day_offset, created_at)
                                         VALUES (?, 'out', ?, ?, 'draft', ?, ?, ?, ?, ?, ?)""",
                                      (thread_id, step.number, "cierre" if step.closing else "secuencia",
                                       step.subjects[0] if step.subjects else "",
                                       json.dumps(step.subjects, ensure_ascii=False), step.body, to, step.day,
                                       now)).lastrowid
                if step.number == 1:
                    self._move_attachments(conn, kept, new_id)
            self.log(conn, "borrador", f"Secuencia importada de {path.name} ({_n(min(len(seq.steps), max_steps), 'email', 'emails')}).",
                     lead_id, thread_id)
        return True

    def start_draft(self, lead_id: str, slug: str = "", subjects: list[str] | None = None, body: str = "",
                    note: str = "", angle: str = "", channel: str = "email", replace: bool = False,
                    objective: str = "", instructions: str = "") -> int:
        """Primer mensaje preparado en la bandeja, sin pasar por el análisis completo (a mano o con
        «Redactar con IA»), por email, WhatsApp o redes (Instagram o Facebook). El email sigue el
        camino de siempre («Para enviar», lint, firma, pie y topes); WhatsApp y redes, el suyo: los
        envía Pablo y los marca (ver mark_manual_sent).

        Si ya hay uno preparado así, lo sustituye. La secuencia que dejó el análisis solo se sustituye
        con `replace` (sigue en su archivo: «Usar la secuencia del análisis» la recupera). `objective`
        es la clave del objetivo (config/outreach.yaml; vacío = el de por defecto). `instructions` son las
        indicaciones que se le dieron a la IA (se guardan para volver a redactar). Devuelve el id del
        mensaje."""
        if channel not in sequence.CHANNELS:
            raise CRMError("Canal desconocido.")
        objective = sequence.objective(self.cfg, objective)[0]
        thread = self.current_thread(lead_id)
        if thread and thread["status"] != "draft":
            raise CRMError("Ya hay una conversación con este negocio: escríbele desde ella.")
        if thread and thread["draft_file"] != MANUAL and not replace:
            raise CRMError("Ya tiene la secuencia que dejó el análisis: revísala en la ficha.")
        same = thread["to_addr"] if thread and channel_of(thread) == channel else ""
        if channel == "whatsapp":
            ficha = phones.normalize(self.lead_phone(lead_id))
            to = same or ficha
            if not to:
                raise CRMError("La ficha no tiene teléfono: no se puede preparar un WhatsApp.")
            source = PHONE_SOURCE if to == ficha else "vuestra web"
            subjects = []
        elif channel == "social":
            to = same or next(iter(self.lead_profiles(lead_id)), "")
            source = social.network_label(to)
            subjects = []
        else:
            contact = self.best_contact(lead_id)
            to = same or (contact["email"] if contact else "")
            source = source_label(contact) if contact and to == contact["email"] else "vuestra web"
            subjects = [" ".join(s.split()) for s in subjects or [] if s and s.strip()][:3]
        body = body.replace("\r\n", "\n").strip()
        now = common.now_iso()
        kept: list[int] = []
        with closing(self.connect()) as conn, conn:
            if thread:
                thread_id = thread["id"]
                kept = self._first_draft_attachments(conn, thread_id)
                conn.execute("DELETE FROM messages WHERE thread_id = ? AND status IN ('draft', 'failed')", (thread_id,))
                conn.execute("""UPDATE threads SET angle = ?, source_label = ?, channel = ?, objective = ?, to_addr = ?,
                                instructions = ?, draft_file = ?, draft_mtime = 0, updated_at = ? WHERE id = ?""",
                             (angle, source, channel, objective, to, instructions, MANUAL, now, thread_id))
            else:
                thread_id = conn.execute("""INSERT INTO threads(lead_id, slug, to_addr, status, angle, reader, source_label,
                                            channel, objective, instructions, draft_file, draft_mtime, created_at, updated_at)
                                            VALUES (?, ?, ?, 'draft', ?, '', ?, ?, ?, ?, ?, 0, ?, ?)""",
                                         (lead_id, slug, to, angle, source, channel, objective, instructions, MANUAL, now,
                                          now)).lastrowid
            message_id = conn.execute("""INSERT INTO messages(thread_id, direction, step, kind, status, subject, subjects, body,
                                         to_addr, day_offset, note, created_at)
                                         VALUES (?, 'out', 1, ?, 'draft', ?, ?, ?, ?, 0, ?, ?)""",
                                      (thread_id, channel if channel in sequence.MANUAL_CHANNELS else "secuencia",
                                       subjects[0] if subjects else "", json.dumps(subjects, ensure_ascii=False),
                                       body, to, note or None, now)).lastrowid
            if channel not in sequence.MANUAL_CHANNELS:  # por WhatsApp o redes no van: se limpian solos
                self._move_attachments(conn, kept, message_id)
            what = f"Primer mensaje por {manual_label(channel, to)}" if channel in sequence.MANUAL_CHANNELS else "Primer email"
            self.log(conn, "borrador", f"{what} preparado en la bandeja" + (f" ({note[:120]})" if note else "") + ".",
                     lead_id, thread_id)
        return message_id

    def save_draft(self, message_id: int, to: str, subject: str, body: str) -> None:
        msg = self.message(message_id)
        if not msg or msg["status"] not in ("draft", "failed"):
            raise CRMError("Ese mensaje ya no es un borrador.")
        if msg["kind"] == "whatsapp":
            number = phones.normalize(to)
            if to.strip() and not number:
                raise CRMError("Ese número no parece válido. Escríbelo con el prefijo del país (+34...).")
            to = number
        elif msg["kind"] == "social":
            profile = social.normalize(to)
            if to.strip() and not profile:
                raise CRMError("Eso no parece un perfil de Instagram o Facebook. Pega el enlace al perfil "
                               "(instagram.com/... o facebook.com/...).")
            to = profile
        else:
            to = to.strip().lower()
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE messages SET subject = ?, body = ?, to_addr = ? WHERE id = ?",
                         (subject.strip(), body.replace("\r\n", "\n").strip(), to, message_id))
            if msg["step"] == 1 and to:
                conn.execute("UPDATE threads SET to_addr = ?, updated_at = ? WHERE id = ?", (to, common.now_iso(), msg["thread_id"]))
                if msg["kind"] == "social":
                    conn.execute("UPDATE threads SET source_label = ? WHERE id = ?",
                                 (social.network_label(to), msg["thread_id"]))
                conn.execute("UPDATE messages SET to_addr = ? WHERE thread_id = ? AND status = 'draft'", (to, msg["thread_id"]))

    def skip(self, message_id: int) -> None:
        msg = self.message(message_id)
        if not msg or msg["status"] != "draft":
            raise CRMError("Ese mensaje no se puede saltar.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE messages SET status = 'skipped' WHERE id = ?", (message_id,))
            self.log(conn, "saltado", f"Email {msg['step']} saltado.", "", msg["thread_id"])

    # --- seguimientos (emails 2 y 3) ---------------------------------------------------

    def followup_plan(self) -> list[tuple[int, int]]:
        """(número, días tras el email 1) de cada seguimiento, según sequence.max_steps y sequence.days."""
        seq = self.cfg.get("sequence") or {}
        days: list[int] = []
        for raw in seq.get("days") or [0, 4, 11]:
            try:
                days.append(int(raw))
            except (TypeError, ValueError):
                pass
        plan: list[tuple[int, int]] = []
        last = 0
        for number in range(2, int(seq.get("max_steps") or 3) + 1):
            day = days[number - 1] if number <= len(days) else last + 7
            last = max(day, last + 1)
            plan.append((number, last))
        return plan

    def _add_followup_slots(self, conn: sqlite3.Connection, thread: dict, sent: date,
                            shift: int = 0) -> list[tuple[int, date]]:
        """Huecos sin redactar de los seguimientos, con su fecha contada desde el email 1 (más `shift` días si
        hubo una respuesta de ausencia). Solo en una conversación por email que no tenga ninguno: así sale en
        «Seguimientos» aunque el email 1 se preparara en la bandeja, y los huecos se paran, se aplazan y se
        saltan como los de la secuencia del análisis. Un hueco vacío no se envía nunca (check_send)."""
        if channel_of(thread) != "email" or conn.execute(
                "SELECT 1 FROM messages WHERE thread_id = ? AND step > 1 LIMIT 1", (thread["id"],)).fetchone():
            return []
        plan = self.followup_plan()
        weekdays = (self.cfg.get("sequence") or {}).get("send_weekdays")
        now = common.now_iso()
        added: list[tuple[int, date]] = []
        for number, day in plan:
            due = sequence.due_date(sent, day, weekdays) + timedelta(days=shift)
            conn.execute("""INSERT INTO messages(thread_id, direction, step, kind, status, subject, subjects, body,
                            to_addr, day_offset, due_at, created_at)
                            VALUES (?, 'out', ?, ?, 'draft', '', '[]', '', ?, ?, ?, ?)""",
                         (thread["id"], number, "cierre" if number == plan[-1][0] else "secuencia",
                          thread["to_addr"] or "", day, due.isoformat(), now))
            added.append((number, due))
        if added:
            parts = [f"email {number} el {due.strftime('%d/%m')}" for number, due in added]
            self.log(conn, "seguimiento", "Seguimientos sin redactar: " + ", ".join(parts[:-1])
                     + (" y " if len(parts) > 1 else "") + parts[-1] + ". Se redactan en la ficha, con IA o a mano.",
                     thread["lead_id"], thread["id"])
        return added

    def fill_followups(self) -> int:
        """Pone los huecos de los seguimientos a las conversaciones por email que empezaron sin ellos (el email 1
        se preparó en la bandeja y se envió antes de que existieran), con la fecha contada desde su envío.

        No toca las que ya tienen seguimientos (aunque se saltaran), las que tienen estado (interesado, ahora
        no...), las que se llevan con mensajes libres ni las que ya recibieron algo que no sea una ausencia.
        Devuelve cuántas conversaciones ha completado."""
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT t.*, (SELECT MIN(m.sent_at) FROM messages m WHERE m.thread_id = t.id AND m.step = 1
                             AND m.status = 'sent') AS first_at,
                       EXISTS (SELECT 1 FROM messages m WHERE m.thread_id = t.id AND m.direction = 'in'
                               AND m.kind = 'ausencia') AS away
                FROM threads t
                WHERE t.status IN ('active', 'paused') AND COALESCE(t.outcome, '') = ''
                  AND COALESCE(t.channel, '') NOT IN ('whatsapp', 'social')
                  AND EXISTS (SELECT 1 FROM messages m WHERE m.thread_id = t.id AND m.step = 1 AND m.status = 'sent'
                              AND COALESCE(m.kind, '') NOT IN ('whatsapp', 'social'))
                  AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.thread_id = t.id AND m.step > 1)
                  AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.thread_id = t.id AND m.direction = 'out'
                                  AND m.step IS NULL AND m.status = 'sent')
                  AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.thread_id = t.id AND m.direction = 'in'
                                  AND COALESCE(m.kind, '') != 'ausencia')
            """).fetchall()
        if not rows:
            return 0
        away = int((self.cfg.get("replies") or {}).get("out_of_office_days") or 7)
        done = 0
        for row in rows:
            sent = self.local(row["first_at"])
            if sent is None:
                continue
            with closing(self.connect()) as conn, conn:
                if self._add_followup_slots(conn, dict(row), sent.date(), away if row["away"] else 0):
                    done += 1
        return done

    def followup_thread(self, msg: dict | None) -> dict:
        """La conversación de un seguimiento que se puede redactar: email 2 o 3 pendiente de una secuencia por
        email en preparación o en marcha."""
        if (not msg or msg["direction"] != "out" or not msg["step"] or msg["step"] < 2
                or msg["status"] not in ("draft", "failed") or msg["kind"] not in ("secuencia", "cierre")):
            raise CRMError("Ese mensaje no es un seguimiento pendiente.")
        thread = self.thread(msg["thread_id"])
        if not thread or thread["status"] not in ("draft", "active", "paused"):
            raise CRMError("La secuencia ya no está en marcha: escribe desde la conversación.")
        return thread

    def write_followup(self, message_id: int, body: str, note: str = "") -> None:
        """Pone el texto redactado (con IA) en el borrador de un seguimiento. Lo revisa y lo envía Pablo."""
        msg = self.message(message_id)
        thread = self.followup_thread(msg)
        body = body.replace("\r\n", "\n").strip()
        if not body:
            raise CRMError("El texto está vacío.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE messages SET body = ?, note = ? WHERE id = ?", (body, note[:900] or None, message_id))
            self.log(conn, "borrador", f"Email {msg['step']} redactado" + (f" ({note[:160]})" if note else "") + ".",
                     thread["lead_id"], thread["id"])

    # --- envío -----------------------------------------------------------------------

    def sent_today(self) -> tuple[int, int]:
        start = datetime.combine(self.today(), datetime.min.time(), self.tz).astimezone(timezone.utc)
        stamp = start.strftime("%Y-%m-%dT%H:%M:%SZ")
        with closing(self.connect()) as conn:
            total = conn.execute("SELECT COUNT(*) FROM messages WHERE direction = 'out' AND status = 'sent' AND sent_at >= ?",
                                 (stamp,)).fetchone()[0]
            first = conn.execute("SELECT COUNT(*) FROM messages WHERE direction = 'out' AND status = 'sent' AND step = 1 AND sent_at >= ?",
                                 (stamp,)).fetchone()[0]
        return first, total

    def limits(self) -> Limits:
        raw = self.cfg.get("limits") or {}
        return Limits(int(raw.get("daily_first_touch") or 15), int(raw.get("daily_total") or 30))

    def discarded(self, lead_id: str) -> bool:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT decision FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return bool(row) and row["decision"] == "discarded"

    def discarded_problem(self, thread: dict) -> list[str]:
        """El primer mensaje de un negocio descartado no sale (sale de «Para enviar»; el borrador se guarda)."""
        if thread["status"] == "draft" and self.discarded(thread["lead_id"]):
            return ["Lo descartaste: quita la decisión en la ficha si quieres enviarlo."]
        return []

    def check_send(self, msg: dict, thread: dict, to: str, force: bool = False) -> list[str]:
        """Motivos que impiden enviar. Lista vacía = se puede.

        Con `force` («Enviar sin restricciones») solo cuentan los que no se pueden saltar: asunto, cuerpo y
        dirección válida, bajas y rebotes, conversaciones cerradas y secuencias paradas porque ya
        contestaron. Se saltan el descarte, los topes diarios y anual y el bloqueo de emails gratuitos."""
        problems = [] if force else self.discarded_problem(thread)
        if msg.get("step") == 1 and not (msg.get("subject") or "").strip():
            problems.append("Falta el asunto.")
        if not (msg.get("body") or "").strip():
            problems.append("El cuerpo está vacío.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", to or ""):
            problems.append("Falta una dirección de email válida.")
        elif self.suppressed(to):
            problems.append("Esa dirección pidió la baja o rebotó: no se le vuelve a escribir.")
        elif self.suppressed_lead(thread["lead_id"]):
            problems.append("Este negocio pidió la baja por otro canal: no se le vuelve a escribir por ninguno.")
        if thread["outcome"] in ("baja", "rebote", "no_interesa", "perdido"):
            problems.append(f"La conversación está cerrada ({OUTCOMES[thread['outcome']].lower()}).")
        if msg["direction"] == "out" and msg["step"] and msg["step"] > 1 and thread["status"] == "replied":
            problems.append("Ya han respondido: la secuencia se paró. Contesta desde la conversación.")
        if force:
            return problems
        first, total = self.sent_today()
        limits = self.limits()
        if msg.get("step") == 1 and first >= limits.first:
            problems.append(f"Tope diario de primeros contactos alcanzado ({limits.first}).")
        if total >= limits.total:
            problems.append(f"Tope diario de envíos alcanzado ({limits.total}).")
        if (self.cfg.get("limits") or {}).get("block_free_email_domains") and to:
            import contacts
            if to.partition("@")[2] in contacts.FREE_DOMAINS:
                problems.append("Los emails gratuitos (Gmail, Hotmail...) están bloqueados en Ajustes › Envío.")
        cap = self.cold_cap()
        if to and "@" in to and not self.has_replied(thread, to):
            count = self.sent_to(to)
            if count >= cap:
                problems.append(f"Ya le has escrito {_n(count, 'vez', 'veces')} en el último año y no ha respondido. "
                                f"El tope sin su consentimiento es {cap} (LSSI); se cambia en Ajustes › Envío.")
        return problems

    def cold_cap(self) -> int:
        return int((self.cfg.get("limits") or {}).get("cold_max_per_year") or 3)

    def whatsapp_cap(self) -> int:
        return int((self.cfg.get("limits") or {}).get("whatsapp_cold_max_per_year") or 1)

    def manual_cap(self, kind: str) -> int:
        key = "social_cold_max_per_year" if kind == "social" else "whatsapp_cold_max_per_year"
        return int((self.cfg.get("limits") or {}).get(key) or 1)

    def check_whatsapp(self, msg: dict, thread: dict, to: str) -> list[str]:
        return self.check_manual(msg, thread, to)

    def check_manual(self, msg: dict, thread: dict, to: str) -> list[str]:
        """Motivos que impiden abrir y marcar como enviado un WhatsApp o un mensaje por redes. Lista
        vacía = se puede."""
        problems = self.discarded_problem(thread)
        kind = msg.get("kind") or "whatsapp"
        number = address_for(kind, to)
        if not (msg.get("body") or "").strip():
            problems.append("El mensaje está vacío.")
        if not number:
            problems.append("Falta el enlace a su perfil de Instagram o Facebook." if kind == "social"
                            else "Falta un número de teléfono válido.")
        elif self.suppressed(number):
            problems.append(("Ese perfil" if kind == "social" else "Ese número")
                            + " pidió que no le escribieras: no se le vuelve a escribir.")
        elif self.suppressed_lead(thread["lead_id"]):
            problems.append("Este negocio pidió la baja por otro canal: no se le vuelve a escribir por ninguno.")
        if thread["outcome"] in CLOSED_OUTCOMES:
            problems.append(f"La conversación está cerrada ({OUTCOMES[thread['outcome']].lower()}).")
        first, total = self.sent_today()
        limits = self.limits()
        if msg.get("step") == 1 and first >= limits.first:
            problems.append(f"Tope diario de primeros contactos alcanzado ({limits.first}).")
        if total >= limits.total:
            problems.append(f"Tope diario de envíos alcanzado ({limits.total}).")
        cap = self.manual_cap(kind)
        if number and not self.has_replied(thread, number):
            count = self.sent_to(number)
            if count >= cap:
                problems.append(f"Ya le has escrito {_n(count, 'vez', 'veces')} por {manual_label(kind, number)} en el "
                                f"último año y no ha respondido. El tope sin su consentimiento es {cap}; se cambia en "
                                "Ajustes › Envío.")
        return problems

    def suppressed_lead(self, lead_id: str) -> bool:
        """Si alguna dirección del negocio pidió la baja (los rebotes no cuentan: son de esa dirección)."""
        addresses = self.lead_addresses(lead_id)
        if not addresses:
            return False
        with closing(self.connect()) as conn:
            marks = ",".join("?" * len(addresses))
            return conn.execute(f"SELECT 1 FROM suppressions WHERE reason = 'baja' AND email IN ({marks}) LIMIT 1",
                                addresses).fetchone() is not None

    def manual_warnings(self, kind: str, to: str) -> list[str]:
        if kind == "social":
            return [] if social.normalize(to) or not to else ["Eso no parece un perfil de Instagram o Facebook."]
        return self.whatsapp_warnings(to)

    def whatsapp_warnings(self, to: str) -> list[str]:
        kind = phones.kind(to)
        if kind == phones.LANDLINE:
            return ["Ese número parece un fijo: casi nunca tienen WhatsApp. Compruébalo antes de abrirlo."]
        if not kind and phones.normalize(to):
            return ["No sé si ese número es un móvil (prefijo de otro país): compruébalo."]
        return []

    def has_replied(self, thread: dict, to: str = "") -> bool:
        """Si ese negocio ya ha contestado (por email o marcado a mano): entonces ya no es un envío en frío."""
        if (thread.get("outcome") or "") in ("interesado", "boceto", "no_ahora", "ganado") or thread.get("status") == "replied":
            return True
        with closing(self.connect()) as conn:
            return conn.execute("""SELECT 1 FROM messages WHERE direction = 'in' AND kind = 'respuesta'
                                   AND (thread_id = ? OR lower(from_addr) = ?) LIMIT 1""",
                                (thread["id"], (to or "").lower())).fetchone() is not None

    def sent_to(self, to: str, days: int = 365) -> int:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with closing(self.connect()) as conn:
            return conn.execute("""SELECT COUNT(*) FROM messages WHERE direction = 'out' AND status = 'sent'
                                   AND lower(to_addr) = ? AND sent_at >= ?""", ((to or "").lower(), since)).fetchone()[0]

    def preview(self, message_id: int) -> dict:
        """Lo que se enviaría exactamente: asunto, cuerpo con firma y pie, cabeceras de hilo."""
        msg = self.message(message_id)
        if not msg:
            raise CRMError("No existe ese mensaje.")
        thread = self.thread(msg["thread_id"])
        if msg["kind"] in sequence.MANUAL_CHANNELS:
            to = msg["to_addr"] or thread["to_addr"] or ""
            text = sequence.render_manual(msg["kind"], msg["body"] or "", self.cfg, thread["source_label"] or PHONE_SOURCE)
            if msg["kind"] == "social":
                link, shown = social.chat_link(to), social.pretty(to)
            else:
                link, shown = phones.wa_link(to, text), phones.pretty(to)
            return {"subject": "", "body": text, "html": "", "to": to, "cold": True, "threaded": False,
                    "in_reply_to": "", "references": [], "link": link, "phone": shown, "shown": shown,
                    "network": manual_label(msg["kind"], to), "prefilled": msg["kind"] == "whatsapp"}
        sent = [m for m in self.messages(thread["id"]) if m["status"] in ("sent", "received") and m["message_id"]]
        base = thread["subject"] or next((m["subject"] for m in sent if m["direction"] == "out"), "") or msg["subject"] or ""
        reply_subject = base if base.lower().startswith("re:") else f"Re: {base}"
        to = msg["to_addr"] or thread["to_addr"]
        source = thread["source_label"] or "vuestra web"
        learned = self.contact(thread["lead_id"], to)
        if learned and learned.get("how") in LEARNED:
            source = source_label(learned)
        subject, html, threaded, cold = msg["subject"], "", True, False
        if msg["kind"] == "respuesta_manual":
            # Mensaje libre: con el asunto del hilo va como respuesta; con otro asunto, como email nuevo.
            # Lleva el pie legal mientras el negocio no haya contestado nunca.
            subject = " ".join((msg["subject"] or "").split()) or reply_subject
            threaded = subject.lower() == reply_subject.lower()
            cold = not self.has_replied(thread, to)
            body, html = sequence.render(msg["body"] or "", msg.get("signature") or "", self.cfg,
                                         source if cold else None, signoff=False)
        elif msg["kind"] in ("secuencia", "cierre"):
            if msg["step"] and msg["step"] > 1:
                subject = reply_subject
            subject = subject or ""  # el email 1 nunca lleva un «Re:» inventado: sin asunto no se envía
            cold = True
            body, html = sequence.render(msg["body"] or "", "completa" if (msg["step"] or 1) == 1 else "corta",
                                         self.cfg, source)
        else:
            body = msg["body"]
        last = sent[-1] if sent and threaded else None
        refs = [m["message_id"] for m in sent] if threaded else []
        return {"subject": subject, "body": body, "html": html, "to": to, "cold": cold, "threaded": threaded,
                "in_reply_to": last["message_id"] if last else "", "references": refs}

    def lint_problems(self, msg: dict) -> tuple[list[str], list[str]]:
        """(errores que bloquean el envío, avisos) del cuerpo según tools/lint_email.py, más un aviso si un
        primer contacto lleva adjuntos."""
        hard, soft = self._lint_body(msg)
        files = msg["attachments"] if "attachments" in msg else self.attachments(msg["id"])
        if files and msg["kind"] not in sequence.MANUAL_CHANNELS:
            thread = self.thread(msg["thread_id"]) or {}
            if not self.has_replied(thread, msg["to_addr"] or thread.get("to_addr") or ""):
                soft = soft + ["Lleva adjuntos y aún no te ha contestado: algunos filtros de spam desconfían de "
                               "los primeros emails con archivos. Cuanto menos pesen, mejor."]
        return hard, soft

    def _lint_body(self, msg: dict) -> tuple[list[str], list[str]]:
        import lint_email
        thread = self.thread(msg["thread_id"]) or {}
        key, goal = sequence.objective(self.cfg, thread.get("objective"))
        cfg = sequence.with_objective(self.cfg, key)
        if msg["kind"] in sequence.MANUAL_CHANNELS:
            result = lint_email.lint_chat(msg["body"] or "", cfg, msg["kind"], intro=bool(goal.get("intro")))
            hard = result["hard"]
            return hard, [e for e in result["errors"] if e not in hard] + result["warnings"]
        if msg["kind"] == "respuesta_manual":
            thread = self.thread(msg["thread_id"])
            cold = not self.has_replied(thread, msg["to_addr"] or thread["to_addr"])
            result = lint_email.lint_free(msg["body"] or "", msg["subject"] or "", cold)
            return result["hard"], result["warnings"]
        if msg["kind"] not in ("secuencia", "cierre"):
            hard = [] if not lint_email.PLACEHOLDER.search(msg["body"] or "") else ["Quedan marcadores sin rellenar."]
            return hard, []
        subjects = [msg["subject"]] if msg["step"] == 1 and msg["subject"] else []
        result = lint_email.lint_step(msg["body"] or "", subjects, msg["step"] or 1, msg["kind"] == "cierre",
                                      cfg, require_options=False, intro=bool(goal.get("intro")))
        hard = result["hard"]
        soft = [e for e in result["errors"] if e not in hard] + result["warnings"]
        return hard, soft

    # --- buzones: desde cuál sale cada conversación -----------------------------------------
    # Con varios buzones, el transporte de la bandeja lleva `senders` (sus direcciones, en orden) y acepta
    # `sender=` para elegir desde cuál sale. Una conversación sigue siempre con el buzón que la empezó
    # (threads.sender); las nuevas salen del activo que menos ha enviado hoy. Un buzón pausado
    # (mailboxes.paused en outreach.yaml) no empieza conversaciones, pero sigue las suyas.

    def paused_senders(self) -> set[str]:
        raw = (self.cfg.get("mailboxes") or {}).get("paused") or []
        return {str(item).strip().lower() for item in raw if str(item).strip()}

    def started_from(self, thread_id: int) -> str:
        """Dirección desde la que salió el último email de la conversación ('' si aún no ha salido ninguno)."""
        with closing(self.connect()) as conn:
            row = conn.execute(f"""SELECT lower(m.from_addr) AS addr FROM messages m WHERE m.thread_id = ? AND {SENT_EMAIL}
                                   ORDER BY m.sent_at DESC, m.id DESC LIMIT 1""", (thread_id,)).fetchone()
        return row["addr"] if row else ""

    def thread_sender(self, thread: dict) -> tuple[str, bool]:
        """(buzón de la conversación, si ya ha salido algún email). Antes del primero puede estar elegido o vacío."""
        started = self.started_from(thread["id"])
        return (thread.get("sender") or started or "").lower(), bool(started)

    def sender_load(self) -> dict[str, tuple[int, int]]:
        """Emails enviados hoy y en los últimos 30 días desde cada dirección."""
        today = datetime.combine(self.today(), datetime.min.time(), self.tz).astimezone(timezone.utc)
        month = today - timedelta(days=30)
        with closing(self.connect()) as conn:
            rows = conn.execute(f"""SELECT lower(m.from_addr) AS addr, SUM(m.sent_at >= ?) AS today, COUNT(*) AS month
                                    FROM messages m WHERE {SENT_EMAIL} AND m.sent_at >= ? GROUP BY lower(m.from_addr)""",
                                (today.strftime("%Y-%m-%dT%H:%M:%SZ"), month.strftime("%Y-%m-%dT%H:%M:%SZ"))).fetchall()
        return {row["addr"]: (int(row["today"] or 0), int(row["month"] or 0)) for row in rows}

    def active_senders(self, senders: list[str]) -> list[str]:
        paused = self.paused_senders()
        return [s for s in senders if s not in paused]

    def next_sender(self, senders: list[str]) -> str:
        """El buzón activo que menos ha enviado hoy (a igualdad, en el último mes; luego, el primero)."""
        active = self.active_senders(senders)
        if not active:
            return ""
        load = self.sender_load()
        return min(active, key=lambda s: (*load.get(s, (0, 0)), active.index(s)))

    def sender_for(self, thread: dict, senders: list[str]) -> tuple[str, str]:
        """(buzón desde el que sale el próximo email de la conversación, el que tenía si ya no está). Lanza
        CRMError si no puede salir de ninguno."""
        current, started = self.thread_sender(thread)
        if started:
            if current in senders:
                return current, ""
            if len(senders) == 1:  # con un solo buzón no hay nada que elegir: sigue desde él
                return senders[0], current
            raise CRMError(f"Esta conversación salió desde {current}, que ya no está entre tus buzones. "
                           "Elige desde cuál seguirla en «Desde».")
        if current:  # elegido antes de enviar el primero
            if current in self.active_senders(senders):
                return current, ""
            raise CRMError(f"{current} no está activo para conversaciones nuevas: elige otro buzón en «Desde» "
                           "o «Automático».")
        chosen = self.next_sender(senders)
        if not chosen:
            raise CRMError("Todos tus buzones están pausados para conversaciones nuevas: reanuda uno en "
                           "Ajustes › Claves y correo.")
        return chosen, ""

    def sender_choice(self, thread: dict, senders: list[str]) -> dict | None:
        """Lo que enseña el campo «Desde» de un email: el buzón fijo de la conversación o los que se pueden
        elegir. None con un solo buzón y nada que decidir."""
        if not senders:
            return None
        current, started = self.thread_sender(thread)
        if started and current in senders:
            return {"locked": current} if len(senders) > 1 else None
        if started and len(senders) == 1:
            return {"locked": senders[0], "was": current}
        if started:  # su buzón ya no está: se elige con cuál seguir (cualquiera, también uno pausado)
            return {"missing": current, "options": list(senders), "chosen": "", "auto": ""}
        if len(senders) == 1 and not self.paused_senders() & set(senders):
            return None
        active = self.active_senders(senders)
        return {"missing": "", "options": active, "chosen": current if current in active else "",
                "auto": self.next_sender(senders), "paused": current if current and current not in active else ""}

    def set_sender(self, thread_id: int, sender: str, senders: list[str]) -> bool:
        """Elige el buzón de una conversación antes de su primer email (vacío = «Automático») o, si el suyo
        ya no está entre los buzones, con cuál seguirla. Una conversación empezada no cambia de buzón."""
        thread = self.thread(thread_id)
        if not thread:
            raise CRMError("No existe esa conversación.")
        sender = (sender or "").strip().lower()
        current, started = self.thread_sender(thread)
        if started and current in senders:
            if sender and sender != current:
                raise CRMError(f"Esta conversación sigue desde {current}: no cambia de buzón a mitad.")
            return False
        if sender == (thread.get("sender") or "").lower() and not started:
            return False
        if started:
            if sender not in senders:
                raise CRMError("Elige uno de tus buzones para seguir la conversación.")
        elif sender and sender not in self.active_senders(senders):
            raise CRMError("Ese buzón no está activo para conversaciones nuevas.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE threads SET sender = ?, updated_at = ? WHERE id = ?",
                         (sender or None, common.now_iso(), thread_id))
            detail = (f"Sigue desde {sender} (salió desde {current}, que ya no está)." if started else
                      f"Saldrá desde {sender}." if sender else "Saldrá desde el buzón que toque al enviarlo.")
            self.log(conn, "buzon", detail, thread["lead_id"], thread_id)
        return True

    def mailbox_stats(self) -> dict[str, dict]:
        """Por dirección: emails de hoy y conversaciones abiertas (para Ajustes › Claves y correo)."""
        load = self.sender_load()
        with closing(self.connect()) as conn:
            rows = conn.execute("""SELECT lower(sender) AS addr, COUNT(*) AS n FROM threads WHERE sender IS NOT NULL
                                   AND status IN ('active', 'replied') GROUP BY lower(sender)""").fetchall()
        open_ = {row["addr"]: int(row["n"]) for row in rows}
        return {addr: {"today": load.get(addr, (0, 0))[0], "open": open_.get(addr, 0)}
                for addr in set(load) | set(open_)}

    def send(self, message_id: int, transport, force: bool = False) -> dict:
        """Envía un borrador. `transport(to, subject, body, in_reply_to, references, html[, attachments=])
        -> (message_id, from)`; `attachments` (nombre, contenido, tipo MIME) solo se pasa si los hay.

        `force` («Enviar sin restricciones») salta el lint y los topes (ver check_send); lo saltado queda
        apuntado en el registro. Bajas, rebotes y direcciones no válidas bloquean siempre."""
        msg = self.message(message_id)
        if not msg or msg["direction"] != "out" or msg["status"] not in ("draft", "failed"):
            raise CRMError("Ese mensaje no está pendiente de envío.")
        if msg["kind"] in sequence.MANUAL_CHANNELS:
            raise CRMError(f"Este mensaje va por {manual_label(msg['kind'], msg['to_addr'] or '')}, no por email: "
                           "envíalo tú desde allí y márcalo como enviado.")
        thread = self.thread(msg["thread_id"])
        out = self.preview(message_id)
        problems = self.check_send(msg, thread, out["to"], force=force)
        senders = [str(s).lower() for s in (getattr(transport, "senders", None) or [])]
        sender, was = "", ""
        if senders:  # sale del buzón de la conversación o, si es nueva, del que toque
            try:
                sender, was = self.sender_for(thread, senders)
            except CRMError as exc:
                problems.append(str(exc))
        hard, _ = self.lint_problems(msg)
        skipped: list[str] = []
        if force:
            skipped = [p for p in self.check_send(msg, thread, out["to"]) if p not in problems] + hard
        else:
            problems += hard
        if problems:
            raise CRMError(" ".join(problems))
        files = self.attachment_files(message_id)
        out["attachments"] = [name for name, _, _ in files]
        try:
            extra = {"attachments": files} if files else {}
            if sender:
                extra["sender"] = sender
            mid, sender = transport(out["to"], out["subject"], out["body"], out["in_reply_to"], out["references"],
                                    out["html"], **extra)
        except Exception as exc:
            with closing(self.connect()) as conn, conn:
                conn.execute("UPDATE messages SET status = 'failed', error = ? WHERE id = ?", (str(exc)[:500], message_id))
                self.log(conn, "error_envio", str(exc), thread["lead_id"], thread["id"])
            raise CRMError(str(exc)) from exc
        now = common.now_iso()
        weekdays = (self.cfg.get("sequence") or {}).get("send_weekdays")
        with closing(self.connect()) as conn, conn:
            conn.execute("""UPDATE messages SET status = 'sent', sent_at = ?, message_id = ?, from_addr = ?, to_addr = ?,
                            subject = ?, body = ?, html = ?, error = NULL WHERE id = ?""",
                         (now, mid, sender, out["to"], out["subject"], out["body"], out["html"] or None, message_id))
            status, outcome = thread["status"], thread["outcome"]
            if msg["kind"] == "respuesta_manual":
                if status == "closed" and outcome in ("", "sin_respuesta", "cambio"):
                    status, outcome = "active", ""  # un mensaje nuevo reabre la conversación
                if outcome == "no_ahora":  # el recordatorio de «ahora no» ya está atendido
                    conn.execute("UPDATE threads SET remind_at = NULL WHERE id = ?", (thread["id"],))
            if msg["step"] == 1:
                status = "active"
                conn.execute("UPDATE threads SET subject = ? WHERE id = ?", (out["subject"], thread["id"]))
                for row in conn.execute("SELECT id, day_offset FROM messages WHERE thread_id = ? AND status = 'draft' AND step > 1",
                                        (thread["id"],)).fetchall():
                    due = sequence.due_date(self.today(), int(row["day_offset"] or 0), weekdays)
                    conn.execute("UPDATE messages SET due_at = ? WHERE id = ?", (due.isoformat(), row["id"]))
            elif msg["step"] and msg["step"] > 1:
                # Si un seguimiento sale tarde, los siguientes guardan su separación con él: nunca dos seguidos.
                for row in conn.execute("""SELECT id, day_offset, due_at FROM messages WHERE thread_id = ?
                                           AND status = 'draft' AND step > ? AND due_at IS NOT NULL""",
                                        (thread["id"], msg["step"])).fetchall():
                    gap = max(1, int(row["day_offset"] or 0) - int(msg["day_offset"] or 0))
                    due = sequence.due_date(self.today(), gap, weekdays)
                    if due.isoformat() > row["due_at"]:
                        conn.execute("UPDATE messages SET due_at = ? WHERE id = ?", (due.isoformat(), row["id"]))
            if msg["kind"] == "cierre" and status == "active":
                status, outcome = "closed", "sin_respuesta"
            conn.execute("UPDATE threads SET status = ?, outcome = ?, to_addr = ?, updated_at = ? WHERE id = ?",
                         (status, outcome, out["to"], now, thread["id"]))
            if "@" in (sender or ""):  # la conversación sigue desde este buzón
                conn.execute("UPDATE threads SET sender = ? WHERE id = ?", (sender.lower(), thread["id"]))
            label = f"Email {msg['step']}" if msg["step"] else "Mensaje"
            detail = f"{label} enviado a {out['to']}: «{out['subject']}»."
            if senders:
                detail += f" Desde {sender}" + (f" (salió desde {was}, que ya no está entre tus buzones)." if was else ".")
            if files:
                detail += f" Adjuntos: {', '.join(out['attachments'])}."
            if skipped:
                detail += f" Sin restricciones (se saltó: {' '.join(skipped)})"
            self.log(conn, "enviado", detail[:2000], thread["lead_id"], thread["id"])
            if msg["step"] == 1:  # un email 1 sin seguimientos detrás (preparado en la bandeja): sus huecos
                self._add_followup_slots(conn, {**thread, "to_addr": out["to"]}, self.today())
        out["forced"] = skipped
        out["from"] = sender
        return out

    def mark_whatsapp_sent(self, message_id: int) -> dict:
        return self.mark_manual_sent(message_id)

    def mark_manual_sent(self, message_id: int) -> dict:
        """Registra el WhatsApp o el mensaje por redes que Pablo acaba de enviar desde su móvil o su cuenta.

        La bandeja nunca lo envía: abre el chat (con el texto, en WhatsApp) y aquí se apunta, con las
        mismas comprobaciones que un email (lint, bajas, topes) para que cuente en el historial y en
        los topes."""
        msg = self.message(message_id)
        if (not msg or msg["direction"] != "out" or msg["kind"] not in sequence.MANUAL_CHANNELS
                or msg["status"] not in ("draft", "failed")):
            raise CRMError("Ese mensaje no está pendiente.")
        thread = self.thread(msg["thread_id"])
        out = self.preview(message_id)
        problems = self.check_manual(msg, thread, out["to"]) + self.lint_problems(msg)[0]
        if problems:
            raise CRMError(" ".join(problems))
        now = common.now_iso()
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE messages SET status = 'sent', sent_at = ?, to_addr = ?, body = ?, error = NULL WHERE id = ?",
                         (now, out["to"], out["body"], message_id))
            conn.execute("UPDATE messages SET status = 'skipped' WHERE thread_id = ? AND status = 'draft' AND id != ?",
                         (thread["id"], message_id))
            conn.execute("UPDATE threads SET status = 'active', to_addr = ?, updated_at = ? WHERE id = ?",
                         (out["to"], now, thread["id"]))
            where = "desde tu móvil" if msg["kind"] == "whatsapp" else "desde tu cuenta"
            self.log(conn, "enviado", f"Mensaje por {out['network']} enviado {where} a {out['shown']}.",
                     thread["lead_id"], thread["id"])
        return out

    def reset_sent(self, slug: str) -> dict:
        """Deshace un envío de prueba: la conversación vuelve a borrador y se reimporta del fichero de secuencia.

        Borra los mensajes enviados y recibidos de esa conversación, sus eventos de envío y las bajas
        ligadas a su dirección (y, si la baja salió de esta conversación, las que bloqueó en los demás
        canales del negocio). No toca nada más."""
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT id, lead_id, to_addr, status FROM threads WHERE slug = ? ORDER BY id DESC LIMIT 1",
                               (slug,)).fetchone()
            own_optout = row is not None and conn.execute(
                "SELECT 1 FROM threads t WHERE t.id = ? AND (t.outcome = 'baja' OR EXISTS (SELECT 1 FROM events e "
                "WHERE e.thread_id = t.id AND e.kind = 'baja'))", (row["id"],)).fetchone() is not None
        if not row:
            raise CRMError(f"No hay conversación para «{slug}».")
        thread_id, lead_id, to_addr = row["id"], row["lead_id"], row["to_addr"]
        with closing(self.connect()) as conn, conn:
            sent = conn.execute("SELECT COUNT(*) FROM messages WHERE thread_id = ? AND status = 'sent'", (thread_id,)).fetchone()[0]
            received = conn.execute("SELECT COUNT(*) FROM messages WHERE thread_id = ? AND direction = 'in'", (thread_id,)).fetchone()[0]
            conn.execute("DELETE FROM messages WHERE thread_id = ?", (thread_id,))
            conn.execute("DELETE FROM events WHERE thread_id = ? AND kind IN ('enviado', 'error_envio', 'respuesta', 'rebote', 'baja', 'cambio')",
                         (thread_id,))
            addresses = list(dict.fromkeys([(to_addr or "").lower(), *(self.lead_addresses(lead_id) if own_optout else [])]))
            marks = ",".join("?" * len(addresses))
            bajas = conn.execute(f"DELETE FROM suppressions WHERE email IN ({marks})", addresses).rowcount
            conn.execute("UPDATE threads SET status = 'draft', outcome = '', remind_at = NULL, draft_mtime = 0, updated_at = ? WHERE id = ?",
                         (common.now_iso(), thread_id))
            self.log(conn, "reset", f"Envío de prueba deshecho ({sent} enviados, {received} recibidos).", lead_id, thread_id)
        return {"thread": thread_id, "sent": sent, "received": received, "suppressions": bajas,
                "reimported": self.sync_draft(lead_id, slug)}

    def reply_draft(self, thread_id: int) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("""SELECT * FROM messages WHERE thread_id = ? AND kind = 'respuesta_manual'
                                  AND status IN ('draft', 'failed') ORDER BY id DESC LIMIT 1""", (thread_id,)).fetchone()
        return dict(row) if row else None

    def reply_defaults(self, thread: dict) -> dict:
        """Para, asunto y firma por defecto de un mensaje libre en esa conversación."""
        last_in = next((m for m in reversed(self.messages(thread["id"])) if m["direction"] == "in" and m["from_addr"]
                        and m["kind"] not in ("rebote", "ausencia", "cambio")), None)
        to = last_in["from_addr"] if last_in else (thread["to_addr"] or "")
        moved = self.moved(thread)
        if moved:  # la de siempre ya no se usa: la que dieron ellos (o nada, que la escribas tú)
            to = moved["new"][0] if moved["new"] else ""
        base = thread["subject"] or ""
        cold = not self.has_replied(thread, to)
        return {"to": to, "subject": (base if base.lower().startswith("re:") else f"Re: {base}") if base else "",
                "signature": "completa" if cold else "", "cold": cold}

    def save_reply_draft(self, thread_id: int, body: str, note: str = "", subject: str | None = None,
                         to: str | None = None, signature: str | None = None) -> int:
        """Guarda (o sustituye) el mensaje libre en borrador de una conversación. Lo que no se pase
        (asunto, destinatario, firma) se conserva del borrador o toma el valor por defecto."""
        thread = self.thread(thread_id)
        if not thread:
            raise CRMError("No existe esa conversación.")
        if channel_of(thread) in sequence.MANUAL_CHANNELS:
            raise CRMError(f"Esta conversación va por {manual_label(channel_of(thread), thread['to_addr'] or '')}: "
                           "sigue desde allí y marca aquí cómo va.")
        if signature is not None and signature not in sequence.SIGNATURE_LABELS:
            raise CRMError("Firma desconocida.")
        body = body.replace("\r\n", "\n").strip()
        draft = self.reply_draft(thread_id)
        defaults = self.reply_defaults(thread)
        to = (to if to is not None else (draft or {}).get("to_addr") or defaults["to"]).strip().lower()
        if to and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", to):
            raise CRMError("Esa dirección no parece válida.")
        subject = " ".join((subject if subject is not None else (draft or {}).get("subject") or defaults["subject"]).split())
        if signature is None:
            signature = (draft or {}).get("signature")
            signature = defaults["signature"] if signature is None else signature
        with closing(self.connect()) as conn, conn:
            if draft:
                conn.execute("UPDATE messages SET body = ?, to_addr = ?, subject = ?, signature = ?, note = ?, status = 'draft' "
                             "WHERE id = ?", (body, to, subject, signature, note or None, draft["id"]))
                return draft["id"]
            return conn.execute("""INSERT INTO messages(thread_id, direction, kind, status, subject, body, to_addr, signature,
                                   note, created_at) VALUES (?, 'out', 'respuesta_manual', 'draft', ?, ?, ?, ?, ?, ?)""",
                                (thread_id, subject, body, to, signature, note or None, common.now_iso())).lastrowid

    def reply(self, thread_id: int, body: str, transport, subject: str | None = None, to: str | None = None,
              signature: str | None = None, files: list[tuple[str, bytes]] | None = None) -> dict:
        """Envía el mensaje escrito a mano dentro de una conversación, con los adjuntos que ya tuviera el
        borrador más `files`."""
        if len(body.strip()) < 2:
            raise CRMError("El mensaje está vacío.")
        message_id = self.save_reply_draft(thread_id, body, subject=subject, to=to, signature=signature)
        self.add_attachments(message_id, files or [])
        return self.send(message_id, transport)

    def set_outcome(self, thread_id: int, outcome: str, remind_at: str = "") -> None:
        if outcome not in OUTCOMES:
            raise CRMError("Estado desconocido.")
        thread = self.thread(thread_id)
        if not thread:
            raise CRMError("No existe esa conversación.")
        if outcome == "no_ahora" and not remind_at:
            days = int((self.cfg.get("replies") or {}).get("not_now_days") or 90)
            remind_at = (self.today() + timedelta(days=days)).isoformat()
        closed = outcome in (*CLOSED_OUTCOMES, "ganado") or (outcome == "sin_respuesta"
                                                             and channel_of(thread) in sequence.MANUAL_CHANNELS)
        with closing(self.connect()) as conn, conn:
            status = "closed" if closed else ("replied" if thread["status"] == "replied" else thread["status"])
            conn.execute("UPDATE threads SET outcome = ?, remind_at = ?, status = ?, updated_at = ? WHERE id = ?",
                         (outcome, remind_at if outcome == "no_ahora" else None, status, common.now_iso(), thread_id))
            if closed or outcome in ("interesado", "boceto", "no_ahora"):
                conn.execute("UPDATE messages SET status = 'skipped' WHERE thread_id = ? AND status = 'draft' AND step > 1", (thread_id,))
            if outcome == "baja":
                if thread["to_addr"]:
                    self.suppress(conn, thread["to_addr"], "baja")
                self.suppress_lead(conn, thread["lead_id"])
            self.log(conn, "estado", f"Marcado como «{OUTCOMES[outcome] or 'sin estado'}»"
                     + (f", recordar el {remind_at}" if outcome == "no_ahora" else "") + ".", thread["lead_id"], thread_id)

    # --- briefing de un negocio interesado (preguntas en config/briefing.yaml, ver tools/briefing.py) ----

    def briefing(self, lead_id: str) -> dict:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM briefings WHERE lead_id = ?", (lead_id,)).fetchone()
        if not row:
            return {"answers": {}, "notes": "", "updated_at": None}
        return {"answers": _json(row["answers"]), "notes": row["notes"] or "", "updated_at": row["updated_at"]}

    def save_briefing(self, lead_id: str, answers: dict, notes: str, detail: str = "") -> bool:
        """Guarda respuestas y notas. Devuelve False (y no deja rastro en el historial) si no cambia nada."""
        before = self.briefing(lead_id)
        if before["answers"] == answers and before["notes"] == notes:
            return False
        with closing(self.connect()) as conn, conn:
            conn.execute("""INSERT INTO briefings(lead_id, answers, notes, updated_at) VALUES (?, ?, ?, ?)
                            ON CONFLICT(lead_id) DO UPDATE SET answers = excluded.answers, notes = excluded.notes,
                                updated_at = excluded.updated_at""",
                         (lead_id, json.dumps(answers, ensure_ascii=False), notes, common.now_iso()))
            self.log(conn, "briefing", detail or "Briefing guardado.", lead_id)
        return True

    def pause(self, thread_id: int, paused: bool) -> None:
        thread = self.thread(thread_id)
        if not thread or thread["status"] not in ("active", "paused"):
            raise CRMError("Solo se puede pausar una secuencia en marcha.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE threads SET status = ?, updated_at = ? WHERE id = ?",
                         ("paused" if paused else "active", common.now_iso(), thread_id))
            self.log(conn, "pausa", "Secuencia pausada." if paused else "Secuencia reanudada.", thread["lead_id"], thread_id)

    # --- lo que llega por IMAP -------------------------------------------------------

    def own_addresses(self) -> set[str]:
        """Las direcciones desde las que han salido nuestros emails (todos los buzones, también los de antes)."""
        with closing(self.connect()) as conn:
            rows = conn.execute(f"SELECT DISTINCT lower(m.from_addr) AS addr FROM messages m WHERE {SENT_EMAIL}").fetchall()
        return {row["addr"] for row in rows}

    def our_message_ids(self) -> dict[str, int]:
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT message_id, thread_id FROM messages WHERE direction = 'out' AND message_id IS NOT NULL").fetchall()
        return {r["message_id"]: r["thread_id"] for r in rows}

    def match_thread(self, parsed: dict, ours: dict[str, int]) -> int | None:
        for mid in [parsed.get("in_reply_to"), parsed.get("bounce_message_id"), *parsed.get("references", [])]:
            if mid and mid in ours:
                return ours[mid]
        addresses = [parsed.get("bounce_recipient"), parsed.get("from_email")]
        with closing(self.connect()) as conn:
            for address in filter(None, addresses):
                row = conn.execute("""SELECT id FROM threads WHERE to_addr = ? AND status != 'draft'
                                      ORDER BY id DESC LIMIT 1""", (address,)).fetchone()
                if row:
                    return row["id"]
            # Desde otra dirección de la misma empresa (el aviso de «info@ ya no se usa» que sale de
            # noreply@, la persona que contesta desde la suya...) y sin las cabeceras del hilo. No con
            # Gmail, Hotmail y parecidos (ahí el dominio no dice de qué negocio es) ni con sus boletines.
            domains = [d for d in map(_domain, addresses) if d and d not in contacts_module.FREE_DOMAINS]
            if domains and not parsed.get("bulk"):
                rows = conn.execute("""SELECT id, to_addr FROM threads WHERE status != 'draft' AND to_addr LIKE '%@%'
                                       ORDER BY id DESC""").fetchall()
                for domain in domains:
                    for row in rows:
                        ours = _domain(row["to_addr"])
                        if ours and ours not in contacts_module.FREE_DOMAINS and (domain == ours or domain.endswith("." + ours)):
                            return row["id"]
        return None

    def moved(self, thread: dict) -> dict | None:
        """Si la conversación se paró porque su dirección ya no se usa: {old, new, message_id}."""
        if (thread or {}).get("outcome") != "cambio":
            return None
        notice = next((m for m in reversed(self.messages(thread["id"])) if m["direction"] == "in" and m["kind"] == "cambio"),
                      None)
        if not notice:
            return None
        old = (thread["to_addr"] or "").lower()
        ours = [a for a in (notice["to_addr"] or "").lower().split(",") if a]
        new = [a for a in proposed_addresses(old, notice["from_addr"] or "", notice["body"] or "", ours)
               if not self.suppressed(a)]
        return {"old": old, "new": new, "message_id": notice["id"]}

    def _apply_moved(self, conn: sqlite3.Connection, thread: dict, sender: str, body: str, ours: list[str],
                     when: str | None, automatic: bool) -> None:
        """La dirección de la conversación ya no se usa: no vale como contacto, los seguimientos (que iban a
        ella) se paran y las que proponen pasan a ser sus contactos. Escribirles lo decide Pablo."""
        lead, old = thread["lead_id"], (thread["to_addr"] or "").lower()
        new = proposed_addresses(old, sender, body, [a.lower() for a in ours if a])
        if old:
            conn.execute("UPDATE contacts SET status = 'obsoleto' WHERE lead_id = ? AND email = ?", (lead, old))
        row = conn.execute("""SELECT MIN(position), json_extract(l.assessment, '$.website'), json_extract(l.business, '$.url')
                              FROM leads l LEFT JOIN contacts c ON c.lead_id = l.id WHERE l.id = ?""", (lead,)).fetchone()
        first, site = (row[0] if row and row[0] is not None else 0), (row[1] or row[2] or "") if row else ""
        if not site and _domain(old) and _domain(old) not in contacts_module.FREE_DOMAINS:
            site = f"https://{_domain(old)}"
        how = "autorespuesta" if automatic else "respuesta"
        where = (f"{'respuesta automática' if automatic else 'respuesta'} de {old or sender}"
                 f"{' del ' + when[:10] if when else ''}")
        for offset, address in enumerate(new):
            conn.execute("""INSERT INTO contacts(lead_id, email, kind, source_url, how, position, status, found_at)
                            VALUES (?, ?, ?, ?, ?, ?, 'ok', ?) ON CONFLICT(lead_id, email) DO NOTHING""",
                         (lead, address, contacts_module.kind(address, site), where, how, first - len(new) + offset,
                          common.now_iso()))
        running = thread["status"] in ("active", "paused") or (thread["status"] == "closed"
                                                                and (thread["outcome"] or "") in ("", "sin_respuesta"))
        if running:
            conn.execute("UPDATE messages SET status = 'skipped' WHERE thread_id = ? AND status = 'draft' AND step IS NOT NULL",
                         (thread["id"],))
            conn.execute("UPDATE threads SET status = 'closed', outcome = 'cambio', updated_at = ? WHERE id = ?",
                         (common.now_iso(), thread["id"]))
        who = "su respuesta automática" if automatic else sender
        self.log(conn, "cambio", f"{old or 'Su dirección'} ya no se usa (lo dice {who})."
                 + (" Seguimientos parados." if running else "")
                 + (f" Proponen {', '.join(new)}." if new else " No dan otra dirección."), lead, thread["id"])

    def reclassify_moved(self) -> int:
        """Avisos de «esta dirección ya no se usa» guardados como ausencia (antes no se distinguían)."""
        import mailer
        with closing(self.connect()) as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE direction = 'in' AND kind = 'ausencia'")]
        changed = 0
        for row in rows:
            if not mailer.is_moved({"subject": row["subject"] or "", "body": row["body"] or ""}):
                continue
            thread = self.thread(row["thread_id"])
            if not thread:
                continue
            with closing(self.connect()) as conn, conn:
                conn.execute("UPDATE messages SET kind = 'cambio', classification = 'cambio' WHERE id = ?", (row["id"],))
                self._apply_moved(conn, thread, row["from_addr"] or "", row["body"] or "",
                                  (row["to_addr"] or "").split(","), row["received_at"], automatic=True)
            changed += 1
        return changed

    def record_inbound(self, parsed: dict, kind: str, ours: dict[str, int] | None = None) -> int | None:
        """Guarda un mensaje recibido si pertenece a una conversación con un prospecto."""
        ours = ours if ours is not None else self.our_message_ids()
        thread_id = self.match_thread(parsed, ours)
        if thread_id is None:
            return None
        thread = self.thread(thread_id)
        mid = parsed.get("message_id") or f"<sin-id-{parsed.get('date')}-{parsed.get('from_email')}>"
        cfg = self.cfg.get("replies") or {}
        with closing(self.connect()) as conn, conn:
            if conn.execute("SELECT 1 FROM messages WHERE message_id = ?", (mid,)).fetchone():
                return None
            conn.execute("""INSERT INTO messages(thread_id, direction, kind, status, subject, body, from_addr, to_addr,
                            message_id, in_reply_to, refs, received_at, classification, created_at)
                            VALUES (?, 'in', ?, 'received', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                         (thread_id, kind, parsed.get("subject"), parsed.get("body"), parsed.get("from_email"),
                          ",".join(parsed.get("to") or []), mid, parsed.get("in_reply_to"),
                          " ".join(parsed.get("references") or []), parsed.get("date"), kind, common.now_iso()))
            lead = thread["lead_id"]
            if kind == "rebote":
                target = parsed.get("bounce_recipient") or thread["to_addr"]
                self.suppress(conn, target, "rebote")
                conn.execute("UPDATE contacts SET status = 'rebotado' WHERE email = ?", (target,))
                conn.execute("UPDATE messages SET status = 'skipped' WHERE thread_id = ? AND status = 'draft'", (thread_id,))
                conn.execute("UPDATE threads SET status = 'closed', outcome = 'rebote', updated_at = ? WHERE id = ?",
                             (common.now_iso(), thread_id))
                self.log(conn, "rebote", f"Rebotó el envío a {target}. Dirección bloqueada.", lead, thread_id)
            elif kind == "cambio":
                import mailer
                self._apply_moved(conn, thread, parsed.get("from_email") or "", parsed.get("body") or "",
                                  parsed.get("to") or [], parsed.get("date"), automatic=mailer.is_automatic(parsed))
            elif kind == "ausencia":
                days = int(cfg.get("out_of_office_days") or 7)
                for row in conn.execute("SELECT id, due_at FROM messages WHERE thread_id = ? AND status = 'draft' AND due_at IS NOT NULL",
                                        (thread_id,)).fetchall():
                    due = date.fromisoformat(row["due_at"]) + timedelta(days=days)
                    conn.execute("UPDATE messages SET due_at = ? WHERE id = ?", (due.isoformat(), row["id"]))
                self.log(conn, "ausencia", f"Respuesta automática de ausencia: seguimientos aplazados {days} días.", lead, thread_id)
            elif kind == "baja":
                self.suppress(conn, parsed.get("from_email") or thread["to_addr"], "baja")
                if thread["to_addr"]:
                    self.suppress(conn, thread["to_addr"], "baja")
                self.suppress_lead(conn, lead)
                conn.execute("UPDATE messages SET status = 'skipped' WHERE thread_id = ? AND status = 'draft'", (thread_id,))
                conn.execute("UPDATE threads SET status = 'closed', outcome = 'baja', updated_at = ? WHERE id = ?",
                             (common.now_iso(), thread_id))
                self.log(conn, "baja", "Ha pedido la baja. No se le vuelve a escribir.", lead, thread_id)
            else:
                conn.execute("UPDATE messages SET status = 'skipped' WHERE thread_id = ? AND status = 'draft' AND step > 1", (thread_id,))
                conn.execute("UPDATE threads SET status = 'replied', updated_at = ? WHERE id = ?", (common.now_iso(), thread_id))
                self.log(conn, "respuesta", f"Ha respondido {parsed.get('from_email')}: secuencia parada.", lead, thread_id)
        return thread_id

    def sync_state(self, key: str, value: str | None = None) -> str:
        with closing(self.connect()) as conn, conn:
            if value is not None:
                conn.execute("INSERT OR REPLACE INTO sync_state VALUES (?, ?)", (key, value))
                return value
            row = conn.execute("SELECT value FROM sync_state WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else ""

    def first_sent_at(self) -> datetime | None:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT MIN(sent_at) FROM messages WHERE direction = 'out' AND status = 'sent'").fetchone()
        return datetime.strptime(row[0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if row and row[0] else None

    # --- hojas de la bandeja ---------------------------------------------------------

    def lead_rows(self) -> list[dict]:
        with closing(self.connect()) as conn:
            suppressed = {r["email"] for r in conn.execute("SELECT email FROM suppressions")}
            rows = conn.execute("""
                SELECT l.id, l.priority, l.decision, l.assessed_at, l.assessment IS NOT NULL AS assessed,
                       json_extract(l.business, '$.name') AS name, json_extract(l.business, '$.town') AS town,
                       json_extract(l.business, '$.category') AS category, json_extract(l.business, '$.phone') AS phone,
                       json_extract(l.business, '$.reviews') AS reviews, json_extract(l.business, '$.rating') AS rating,
                       json_extract(l.assessment, '$.status') AS web_status, json_extract(l.assessment, '$.website') AS website,
                       json_extract(l.assessment, '$.lead.band') AS band, json_extract(l.assessment, '$.lead.sector_label') AS sector,
                       json_extract(l.assessment, '$.lead.competitor') AS competitor,
                       a.status AS a_status, a.slug AS slug, json_extract(a.result, '$.potential') AS potential,
                       r.decision AS ai, json_extract(r.result, '$.summary') AS ai_summary,
                       json_extract(r.result, '$.hook') AS ai_hook, json_extract(r.result, '$.hook_strength') AS ai_hook_strength,
                       t.id AS t_id, t.status AS t_status, t.outcome AS t_outcome, t.to_addr AS t_to, t.updated_at AS t_updated,
                       t.channel AS t_channel,
                       (SELECT COUNT(*) FROM messages m WHERE m.thread_id = t.id AND m.direction = 'out' AND m.status = 'sent') AS t_sent,
                       (SELECT COUNT(*) FROM messages m WHERE m.thread_id = t.id AND m.direction = 'out' AND m.step IS NOT NULL
                            AND m.status != 'skipped') AS t_steps,
                       c.email AS email, c.kind AS email_kind,
                       (SELECT status FROM jobs j WHERE j.lead_id = l.id AND j.status IN ('queued', 'running') ORDER BY id DESC LIMIT 1) AS job
                FROM leads l
                LEFT JOIN analyses a ON a.lead_id = l.id
                LEFT JOIN ai_reviews r ON r.lead_id = l.id
                LEFT JOIN threads t ON t.id = (SELECT MAX(id) FROM threads WHERE lead_id = l.id)
                LEFT JOIN contacts c ON c.lead_id = l.id AND c.position = (
                    SELECT MIN(position) FROM contacts c2 WHERE c2.lead_id = l.id AND c2.status = 'ok')
            """).fetchall()
        min_score = int((self.settings.get("reviewer") or {}).get("min_score") or 85)
        out = []
        for row in rows:
            item = dict(row)
            channel = item["t_channel"] if item["t_channel"] in sequence.MANUAL_CHANNELS else "email"
            item["whatsapp"] = (item["t_to"] or "") if channel == "whatsapp" else ""
            item["social"] = (item["t_to"] or "") if channel == "social" else ""
            item["email"] = ("" if channel != "email" else item["t_to"] or "") or item["email"] or ""
            item["stage"] = self.stage(item, suppressed, min_score)
            item["stage_label"] = STAGES[item["stage"]]
            out.append(item)
        return out

    @staticmethod
    def stage(row: dict, suppressed: set[str], min_score: int) -> str:
        outcome, status = row.get("t_outcome") or "", row.get("t_status") or ""
        address = row.get("whatsapp") or row.get("social") or row.get("email")
        if outcome == "baja" or (address and address in suppressed and outcome != "rebote"):
            return "baja"
        if outcome == "ganado":
            return "ganado"
        if outcome in ("perdido", "no_interesa"):
            return "perdido"
        if outcome == "cambio":
            return "cambio_email"
        if outcome == "boceto":
            return "boceto"
        if status == "replied" or outcome in ("interesado", "no_ahora"):
            return "respondio"
        if status in ("active", "paused"):
            return "secuencia"
        if status == "closed":
            return "cerrado"
        if status == "draft":
            if row.get("decision") == "discarded":  # el borrador se guarda, pero no está para enviar
                return "descartado"
            return "listo" if address else "sin_email"
        if row.get("job") == "running" or row.get("a_status") == "running":
            return "analizando"
        if row.get("job") == "queued":
            return "en_cola"
        if row.get("a_status") == "failed":
            return "analisis_fallido"
        if row.get("a_status") == "done":
            return "analizado"
        if row.get("decision") == "discarded":
            return "descartado"
        if row.get("ai") == "descartar":
            return "descartado_ia"
        if row.get("ai") == "dudoso":
            return "dudoso"
        if row.get("ai") == "analizar":
            return "aprobado"
        if not row.get("assessed"):
            return "descubierto"
        if row.get("web_status") == "skipped":
            return "fuera"
        if (row.get("priority") or 0) >= min_score:
            return "pendiente_ia"
        return "puntuado"

    def outbox(self) -> list[dict]:
        """Primeros mensajes (email, WhatsApp o redes) listos para revisar y enviar."""
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT m.id, m.subject, m.to_addr, m.status, m.error, m.kind, m.body, t.id AS thread_id, t.lead_id, t.angle, t.reader,
                       json_extract(l.business, '$.name') AS name, json_extract(l.business, '$.phone') AS phone,
                       l.priority, r.decision AS ai
                FROM messages m JOIN threads t ON t.id = m.thread_id JOIN leads l ON l.id = t.lead_id
                LEFT JOIN ai_reviews r ON r.lead_id = l.id
                WHERE m.step = 1 AND m.status IN ('draft', 'failed') AND t.status = 'draft' AND l.decision != 'discarded'
                ORDER BY (m.to_addr IS NULL OR m.to_addr = ''), l.priority DESC
            """).fetchall()
            suppressed = {r["email"] for r in conn.execute("SELECT email FROM suppressions")}
        return [{**dict(r), "suppressed": (r["to_addr"] or "") in suppressed} for r in rows]

    def followups(self, horizon_days: int = 7) -> dict[str, list[dict]]:
        """El siguiente seguimiento de cada secuencia en marcha: vencidos, hoy, próximos (hasta `horizon_days`)
        y más adelante, más los recordatorios de «ahora no». `empty`: aún sin redactar."""
        today = self.today()
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT m.id, m.step, m.kind, m.due_at, m.body, t.id AS thread_id, t.lead_id, t.subject, t.to_addr,
                       json_extract(l.business, '$.name') AS name,
                       (SELECT MAX(sent_at) FROM messages s WHERE s.thread_id = t.id AND s.status = 'sent') AS last_sent
                FROM messages m JOIN threads t ON t.id = m.thread_id JOIN leads l ON l.id = t.lead_id
                WHERE m.status IN ('draft', 'failed') AND m.step > 1 AND t.status = 'active' AND m.due_at IS NOT NULL
                  AND m.step = (SELECT MIN(step) FROM messages x WHERE x.thread_id = t.id AND x.status IN ('draft', 'failed') AND x.step > 1)
                ORDER BY m.due_at, l.priority DESC
            """).fetchall()
            reminders = conn.execute("""
                SELECT t.id AS thread_id, t.lead_id, t.remind_at, t.to_addr, json_extract(l.business, '$.name') AS name
                FROM threads t JOIN leads l ON l.id = t.lead_id
                WHERE t.outcome = 'no_ahora' AND t.remind_at IS NOT NULL AND t.remind_at <= ?
                ORDER BY t.remind_at
            """, ((today + timedelta(days=horizon_days)).isoformat(),)).fetchall()
        buckets = {"vencidos": [], "hoy": [], "proximos": [], "despues": [],
                   "recordatorios": [dict(r) for r in reminders]}
        for row in rows:
            item = dict(row)
            due = date.fromisoformat(item["due_at"])
            item["days"] = (due - today).days
            item["empty"] = not (item["body"] or "").strip()
            if due < today:
                buckets["vencidos"].append(item)
            elif due == today:
                buckets["hoy"].append(item)
            elif due <= today + timedelta(days=horizon_days):
                buckets["proximos"].append(item)
            else:
                buckets["despues"].append(item)
        return buckets

    def threads(self, status: str = "") -> list[dict]:
        where = "WHERE t.status != 'draft'" + (" AND t.status = :status" if status else "")
        with closing(self.connect()) as conn:
            rows = conn.execute(f"""
                SELECT t.*, json_extract(l.business, '$.name') AS name,
                       (SELECT COUNT(*) FROM messages m WHERE m.thread_id = t.id AND m.status IN ('sent', 'received')) AS count,
                       (SELECT MAX(COALESCE(m.sent_at, m.received_at)) FROM messages m WHERE m.thread_id = t.id) AS last_at,
                       (SELECT m.direction FROM messages m WHERE m.thread_id = t.id AND m.status IN ('sent', 'received')
                        ORDER BY COALESCE(m.sent_at, m.received_at) DESC, m.id DESC LIMIT 1) AS last_direction,
                       (SELECT m.body FROM messages m WHERE m.thread_id = t.id AND m.status IN ('sent', 'received')
                        ORDER BY COALESCE(m.sent_at, m.received_at) DESC, m.id DESC LIMIT 1) AS last_body
                FROM threads t JOIN leads l ON l.id = t.lead_id {where}
                ORDER BY last_at DESC
            """, {"status": status}).fetchall()
        return [dict(r) for r in rows]

    def sent(self, limit: int = 300) -> list[dict]:
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT m.*, t.lead_id, json_extract(l.business, '$.name') AS name, t.outcome
                FROM messages m JOIN threads t ON t.id = m.thread_id JOIN leads l ON l.id = t.lead_id
                WHERE m.direction = 'out' AND m.status = 'sent' ORDER BY m.sent_at DESC, m.id DESC LIMIT ?
            """, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def kpis(self, days: int = 30) -> dict:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with closing(self.connect()) as conn:
            started = conn.execute("""SELECT COUNT(DISTINCT thread_id) FROM messages WHERE direction = 'out'
                                      AND status = 'sent' AND step = 1 AND sent_at >= ?""", (since,)).fetchone()[0]
            sent = conn.execute("SELECT COUNT(*) FROM messages WHERE direction = 'out' AND status = 'sent' AND sent_at >= ?",
                                (since,)).fetchone()[0]
            replied = conn.execute("""SELECT COUNT(DISTINCT m.thread_id) FROM messages m WHERE m.direction = 'in'
                                      AND m.classification = 'respuesta' AND m.received_at >= ?""", (since,)).fetchone()[0]
            bounces = conn.execute("""SELECT COUNT(*) FROM messages WHERE direction = 'in' AND classification = 'rebote'
                                      AND received_at >= ?""", (since,)).fetchone()[0]
            optouts = conn.execute("SELECT COUNT(*) FROM suppressions WHERE reason = 'baja' AND created_at >= ?", (since,)).fetchone()[0]
            interested = conn.execute("SELECT COUNT(*) FROM threads WHERE outcome IN ('interesado', 'boceto', 'ganado') AND updated_at >= ?",
                                      (since,)).fetchone()[0]
        first, total = self.sent_today()
        return {"days": days, "started": started, "sent": sent, "replied": replied, "bounces": bounces,
                "optouts": optouts, "interested": interested,
                "reply_rate": round(100 * replied / started) if started else None,
                "bounce_rate": round(100 * bounces / started, 1) if started else None,
                "sent_today": total, "first_today": first, "limits": self.limits()}

    def nudges(self, now: datetime | None = None) -> list[dict]:
        """Conversaciones por email que contestaron y luego callaron (lo último es tuyo): a los
        replies.nudge_after_days de tu último mensaje toca un seguimiento con algo útil, como mucho
        prospect_context.MAX_NUDGES (ver «Cuando dejan de contestar» en playbooks/reply-handling.md)."""
        now = now or datetime.now(timezone.utc)
        wait = int((self.cfg.get("replies") or {}).get("nudge_after_days") or 0)
        if wait <= 0:
            return []
        out = []
        for thread in self.threads():
            if (thread["last_direction"] != "out" or not thread["last_at"] or channel_of(thread) != "email"
                    or thread["status"] == "closed" or (thread["outcome"] or "") in (*CLOSED_OUTCOMES, "ganado", "no_ahora")):
                continue
            days = (now - datetime.strptime(thread["last_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).days
            if days < wait:
                continue
            talk = prospect_context.conversation(thread, self.messages(thread["id"]), self.today())
            if talk["situation"] != "tras_respuesta" or talk["unanswered"] > prospect_context.MAX_NUDGES:
                continue
            last = talk["unanswered"] >= prospect_context.MAX_NUDGES
            out.append({"level": "media" if last else "alta", "kind": "empujar",
                        "text": f"{thread['name']} contestó, pero lleva {days} días sin escribir",
                        "detail": ("Ya van dos seguimientos sin respuesta: márcalo «Ahora no» con fecha o «Perdido»."
                                   if last else "Toca un seguimiento con algo útil y dos horarios: «Redactar con IA» "
                                                "en la conversación."),
                        "thread_id": thread["id"], "lead_id": thread["lead_id"]})
        return out

    def suggestions(self) -> list[dict]:
        """Lista de tareas de hoy, de más a menos urgente."""
        out: list[dict] = []
        now = datetime.now(timezone.utc)
        sla = int((self.cfg.get("replies") or {}).get("answer_within_hours") or 4)
        for thread in self.threads("replied"):
            if thread["last_direction"] != "in":
                continue
            received = datetime.strptime(thread["last_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            hours = int((now - received).total_seconds() // 3600)
            out.append({"level": "urgente" if hours >= sla else "alta", "kind": "responder",
                        "text": f"{thread['name']} respondió hace {hours} h" if hours else f"{thread['name']} acaba de responder",
                        "detail": (thread["last_body"] or "")[:160], "thread_id": thread["id"], "lead_id": thread["lead_id"]})
        out += self.nudges(now)
        for thread in self.threads("closed"):
            moved = self.moved(thread) if thread["outcome"] == "cambio" else None
            if not moved:
                continue
            detail = (f"Proponen {', '.join(moved['new'])}. Si te encaja, escríbeles desde la conversación: cuenta como "
                      "primer contacto a esa dirección." if moved["new"] else
                      "No dan otra dirección: busca otra vía en su ficha (teléfono, WhatsApp o redes).")
            out.append({"level": "alta", "kind": "cambio", "text": f"{thread['name']}: {moved['old']} ya no se usa",
                        "detail": detail, "thread_id": thread["id"], "lead_id": thread["lead_id"]})
        due = self.followups(0)
        for item in due["vencidos"] + due["hoy"]:
            late = "vencido" if item["days"] < 0 else "toca hoy"
            detail = ("Aún no está escrito: redáctalo en la ficha, con IA o a mano." if item["empty"]
                      else (item["body"] or "")[:160])
            out.append({"level": "alta", "kind": "seguimiento",
                        "text": f"Email {item['step']} a {item['name']} ({late}{', sin redactar' if item['empty'] else ''})",
                        "detail": detail, "message_id": item["id"], "thread_id": item["thread_id"],
                        "lead_id": item["lead_id"], "empty": item["empty"]})
        for item in due["recordatorios"]:
            if item["remind_at"] <= self.today().isoformat():
                out.append({"level": "media", "kind": "recordatorio",
                            "text": f"{item['name']} dijo «ahora no»: toca volver a escribir",
                            "detail": f"Recordatorio del {item['remind_at']}.", "thread_id": item["thread_id"],
                            "lead_id": item["lead_id"]})
        ready = [d for d in self.outbox() if d["to_addr"] and not d["suppressed"]]
        if ready:
            weekdays = (self.cfg.get("sequence") or {}).get("send_weekdays") or [1, 2, 3]
            good = self.today().weekday() in weekdays
            next_day = sequence.next_send_day(self.today(), weekdays)
            when = "hoy es buen día para enviarlos" if good else f"mejor enviarlos el {next_day.strftime('%d/%m')}"
            chats = sum(1 for d in ready if d["kind"] == "whatsapp")
            dms = sum(1 for d in ready if d["kind"] == "social")
            parts = [_n(len(ready) - chats - dms, "primer email listo", "primeros emails listos")] \
                if len(ready) > chats + dms else []
            if chats:
                parts.append(_n(chats, "WhatsApp listo", "WhatsApp listos"))
            if dms:
                parts.append(_n(dms, "mensaje por redes listo", "mensajes por redes listos"))
            text = ", ".join(parts[:-1]) + (" y " if len(parts) > 1 else "") + parts[-1]
            out.append({"level": "media", "kind": "enviar",
                        "text": text + " para revisar y enviar",
                        "detail": f"{', '.join(d['name'] for d in ready[:4])}{'…' if len(ready) > 4 else ''}. {when.capitalize()}."})
        rows = self.lead_rows()
        doubtful = [r for r in rows if r["stage"] == "dudoso"]
        if doubtful:
            out.append({"level": "media", "kind": "dudosos",
                        "text": _n(len(doubtful), "negocio que el revisor IA no tiene claro", "negocios que el revisor IA no tiene claros"),
                        "detail": "Decide tú: «Analizar a fondo» o «Descartar».", "stage": "dudoso"})
        no_email = [r for r in rows if r["stage"] == "sin_email"]
        if no_email:
            mobiles = sum(1 for r in no_email if phones.is_mobile(r["phone"]))
            profiles = sum(1 for r in no_email if not phones.is_mobile(r["phone"]) and self.lead_profiles(r["id"]))
            hint = ((f"{_n(mobiles, 'tiene', 'tienen')} móvil: "
                     + ("prepárale" if mobiles == 1 else "prepárales") + " un WhatsApp desde la ficha. ") if mobiles else "")
            hint += (f"{_n(profiles, 'tiene', 'tienen')} Instagram o Facebook: puedes escribirle"
                     + ("s" if profiles > 1 else "") + " por redes. ") if profiles else ""
            out.append({"level": "baja", "kind": "sin_email",
                        "text": _n(len(no_email), "borrador sin email de contacto", "borradores sin email de contacto"),
                        "detail": hint + "Busca el email a mano o llama: " + ", ".join(
                            f"{r['name']}{' (' + r['phone'] + ')' if r['phone'] else ''}" for r in no_email[:3]), "stage": "sin_email"})
        failed = [r for r in rows if r["stage"] == "analisis_fallido"]
        if failed:
            out.append({"level": "baja", "kind": "fallidos", "text": _n(len(failed), "análisis completo falló", "análisis completos fallaron"),
                        "detail": "Ábrelos para ver el motivo y reintentar.", "stage": "analisis_fallido"})
        pending = [r for r in rows if r["stage"] == "pendiente_ia"]
        if pending:
            out.append({"level": "baja", "kind": "revisor", "text": _n(len(pending), "negocio espera al revisor IA", "negocios esperan al revisor IA"),
                        "detail": "Se revisan en el próximo lote o con «prospecting_bot.py review».", "stage": "pendiente_ia"})
        last = self.last_run("lote")
        if not last or (now - datetime.strptime(last["finished_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).days >= 7:
            out.append({"level": "baja", "kind": "lote", "text": "Hace más de una semana que no se buscan negocios nuevos",
                        "detail": "Lanza un lote desde «Lotes» o deja el cron semanal."})
        kpis = self.kpis()
        if kpis["bounce_rate"] and kpis["bounce_rate"] > 2:
            out.insert(0, {"level": "urgente", "kind": "rebotes",
                           "text": f"Rebotes al {kpis['bounce_rate']} % en 30 días",
                           "detail": "Por encima del 2 % el dominio pierde reputación. Revisa los emails antes de enviar más."})
        order = {"urgente": 0, "alta": 1, "media": 2, "baja": 3}
        return sorted(out, key=lambda s: order[s["level"]])


def _sync_lock(key: str) -> threading.Lock:
    with _SYNC_LOCKS_GUARD:
        return _SYNC_LOCKS.setdefault(key, threading.Lock())


def mail_key(cfg) -> str:
    return f"imap:{cfg.imap_user}:{cfg.imap_folder}"


def sync_status(crm: CRM, cfg) -> dict:
    """Última lectura del buzón: {at, error, error_at} (vacíos si no hay)."""
    state = _json(crm.sync_state(mail_key(cfg))) if cfg else {}
    return {"at": state.get("at", ""), "error": state.get("error", ""), "error_at": state.get("error_at", "")}


def sync_mail(crm: CRM, cfg) -> dict:
    """Lee el buzón (IMAP) y guarda solo lo que pertenece a conversaciones con prospectos.

    Una lectura a la vez por buzón: la automática de la bandeja y el botón «Leer respuestas» pueden
    coincidir."""
    import mailer

    key = mail_key(cfg)
    with _sync_lock(f"{crm.queue.root}|{key}"):
        since = crm.first_sent_at()
        if since is None:
            return {"read": 0, "stored": 0, "note": "Aún no se ha enviado nada: no hay respuestas que buscar."}
        state = _json(crm.sync_state(key))
        catch_up = int(state.get("v") or 0) < SYNC_VERSION
        start = 0 if catch_up else int(state.get("uid") or 0)
        try:
            raw, validity = mailer.fetch_since(cfg, start, state.get("validity", ""), since - timedelta(days=1))
        except mailer.MailError as exc:
            crm.sync_state(key, json.dumps({**state, "error": str(exc)[:300], "error_at": common.now_iso()}))
            raise
        ours = crm.our_message_ids()
        own = crm.own_addresses() | {getattr(cfg, "from_email", "")}
        stored = {"respuesta": 0, "baja": 0, "rebote": 0, "ausencia": 0, "cambio": 0}
        last_uid = start if validity == state.get("validity") else 0
        for uid, data in raw:
            last_uid = max(last_uid, uid)
            try:
                parsed = mailer.parse(data)
            except Exception:  # un mensaje mal formado no para la sincronización
                continue
            if parsed["from_email"] in own:
                continue
            kind = mailer.classify(parsed)
            if crm.record_inbound(parsed, kind, ours):
                stored[kind] += 1
        if catch_up:
            stored["cambio"] += crm.reclassify_moved()
        crm.sync_state(key, json.dumps({"uid": last_uid, "validity": validity, "at": common.now_iso(), "v": SYNC_VERSION}))
    return {"read": len(raw), "stored": sum(stored.values()), **stored}
