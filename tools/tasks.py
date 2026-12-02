"""Tareas en segundo plano (lotes, revisor IA, cola de análisis): qué hay en marcha y cómo va.

La bandeja crea la tarea al lanzar el proceso y le pasa su id en TANDEM_TASK_ID. El proceso la
marca en marcha (start), va apuntando el paso en el que está (report) y la cierra (end). Lo que se
lanza desde el cron o la terminal se apunta igual, sin id previo.

La bandeja la enseña en la barra superior y en el sitio donde se lanzó, con un iframe que se
recarga solo mientras haya algo en marcha (la bandeja no usa JavaScript).

    uv run python tools/tasks.py          lista las últimas tareas
"""
from __future__ import annotations

import argparse
import logging
import os
import socket
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Callable

import common

SCHEMA = """CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, label TEXT, lead_id TEXT, origin TEXT,
    status TEXT NOT NULL, step TEXT, done INTEGER, total INTEGER, pid INTEGER, host TEXT,
    started_at TEXT, updated_at TEXT, finished_at TEXT, summary TEXT, error TEXT
)"""
ENV = "TANDEM_TASK_ID"
ACTIVE = ("queued", "running")
KINDS = {"lote": "Lote de prospección", "revisor": "Revisor IA", "analisis": "Cola de análisis",
         "escaneo": "Escaneo de su web"}
# paused: terminó sin hacer nada porque la cola de análisis está en pausa tras un fallo (hay que
# decidir en Lotes si se reintenta o se salta).
STATUS = {"queued": "Esperando", "running": "En marcha", "done": "Terminada", "failed": "Falló", "paused": "En pausa"}
# Una tarea creada que no arranca en este tiempo se da por perdida (el proceso no llegó a empezar).
QUEUED_GRACE = 120
LOST = "El proceso terminó sin avisar. Mira las últimas líneas del registro en Tareas."
NOT_STARTED = "El proceso no llegó a arrancar. Mira las últimas líneas del registro en Tareas."


def _now() -> str:
    return common.now_iso()


def _age(stamp: str | None) -> float:
    if not stamp:
        return 0.0
    try:
        then = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return 0.0
    return (datetime.now(timezone.utc) - then).total_seconds()


def alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True
    return True


class Tasks:
    def __init__(self, connect: Callable[[], sqlite3.Connection]):
        self.connect = connect
        with closing(connect()) as conn, conn:
            conn.execute(SCHEMA)

    def create(self, kind: str, label: str = "", lead_id: str = "", origin: str = "") -> int:
        """La crea quien lanza el proceso (la bandeja), antes de lanzarlo."""
        now = _now()
        with closing(self.connect()) as conn, conn:
            return conn.execute("""INSERT INTO tasks(kind, label, lead_id, origin, status, started_at, updated_at)
                                   VALUES (?, ?, ?, ?, 'queued', ?, ?)""",
                                (kind, label or KINDS.get(kind, kind), lead_id, origin, now, now)).lastrowid

    def start(self, kind: str, label: str = "", lead_id: str = "", task_id: int | None = None) -> int:
        """La marca en marcha el propio proceso. Sin id (cron, terminal), la crea."""
        now = _now()
        with closing(self.connect()) as conn, conn:
            row = conn.execute("SELECT id FROM tasks WHERE id = ? AND status = 'queued'", (task_id,)).fetchone() \
                if task_id else None
            if row:
                conn.execute("UPDATE tasks SET status = 'running', pid = ?, host = ?, started_at = ?, updated_at = ? "
                             "WHERE id = ?", (os.getpid(), socket.gethostname(), now, now, task_id))
                return int(task_id)
            return conn.execute("""INSERT INTO tasks(kind, label, lead_id, status, pid, host, started_at, updated_at)
                                   VALUES (?, ?, ?, 'running', ?, ?, ?, ?)""",
                                (kind, label or KINDS.get(kind, kind), lead_id, os.getpid(), socket.gethostname(),
                                 now, now)).lastrowid

    def report(self, task_id: int, step: str | None = None, done: int | None = None, total: int | None = None) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("""UPDATE tasks SET step = COALESCE(?, step), done = COALESCE(?, done),
                            total = COALESCE(?, total), updated_at = ? WHERE id = ?""",
                         (step[:200] if step else step, done, total, _now(), task_id))

    def end(self, task_id: int, ok: bool = True, summary: str = "", error: str = "", status: str = "") -> None:
        now = _now()
        with closing(self.connect()) as conn, conn:
            conn.execute("""UPDATE tasks SET status = ?, summary = ?, error = ?, finished_at = ?, updated_at = ?
                            WHERE id = ? AND status IN ('queued', 'running')""",
                         (status or ("done" if ok else "failed"), summary[:500], error[:500], now, now, task_id))

    def get(self, task_id: int) -> dict | None:
        rows = self._select("WHERE id = ?", (task_id,))
        return rows[0] if rows else None

    def recent(self, lead_id: str | None = None, seconds: int | None = None, limit: int = 30,
               general: bool = False) -> list[dict]:
        """Las que siguen en marcha y las terminadas hace menos de `seconds` (o las últimas, sin `seconds`).
        `lead_id` filtra las de una ficha; `general` deja solo las que no son de una ficha."""
        where, params = [], []
        if lead_id:
            where.append("lead_id = ?")
            params.append(lead_id)
        if general:
            where.append("COALESCE(lead_id, '') = ''")
        rows = self._select(("WHERE " + " AND ".join(where)) if where else "", tuple(params), limit)
        if seconds is not None:
            rows = [r for r in rows if r["active"] or _age(r["finished_at"]) <= seconds]
        return rows

    def active(self) -> list[dict]:
        return [r for r in self.recent(limit=20) if r["active"]]

    def _select(self, where: str, params: tuple = (), limit: int = 1) -> list[dict]:
        with closing(self.connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute(f"SELECT * FROM tasks {where} ORDER BY id DESC LIMIT ?",
                                                  (*params, limit)).fetchall()]
        here = socket.gethostname()
        for row in rows:
            # Un proceso que murió sin cerrar su tarea (matado, sin memoria...) no puede quedarse «en marcha».
            lost = ""
            if row["status"] == "running" and row["host"] == here and not alive(row["pid"]):
                lost = LOST
            elif row["status"] == "queued" and _age(row["started_at"]) > QUEUED_GRACE:
                lost = NOT_STARTED
            if lost:
                self.end(row["id"], ok=False, error=lost)
                row.update(status="failed", error=lost, finished_at=_now())
            row["active"] = row["status"] in ACTIVE
            row["status_label"] = STATUS.get(row["status"], row["status"])
            row["elapsed"] = int(_age(row["started_at"]) if row["active"] else
                                 max(0.0, _age(row["started_at"]) - _age(row["finished_at"])))
            total, done = row["total"] or 0, row["done"] or 0
            row["percent"] = min(100, round(100 * done / total)) if total else None
        return rows


# --- el proceso en marcha --------------------------------------------------------------
# Un proceso del bot tiene como mucho una tarea: report() y note() la actualizan desde cualquier
# punto (descubrimiento, revisión de webs, revisor IA, análisis) sin pasarla de función en función.

_current: dict = {}


class _LastWarning(logging.Handler):
    """Guarda el último aviso o error del registro: si la tarea falla, es lo que se enseña."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.message = ""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.message = record.getMessage()
        except Exception:  # noqa: BLE001: el registro no puede tumbar el proceso
            pass


def begin(tracker: Tasks, kind: str, label: str = "", lead_id: str = "") -> int | None:
    raw = os.environ.get(ENV, "")
    try:
        task_id = tracker.start(kind, label, lead_id, int(raw) if raw.isdigit() else None)
    except sqlite3.Error:
        return None
    handler = _LastWarning()
    logging.getLogger().addHandler(handler)
    _current.update(tracker=tracker, id=task_id, summary="", handler=handler)
    return task_id


def report(step: str | None = None, done: int | None = None, total: int | None = None) -> None:
    if not _current.get("id"):
        return
    try:
        _current["tracker"].report(_current["id"], step, done, total)
    except sqlite3.Error:
        pass  # la base de datos ocupada no puede parar un lote


def note(summary: str, append: bool = False) -> None:
    """Resumen que se enseña al terminar («45 webs revisadas, 3 calientes»)."""
    _current["summary"] = f"{_current.get('summary') or ''} {summary}".strip() if append else summary


def hold() -> None:
    """La tarea no ha podido hacer nada porque la cola está en pausa: se cierra como «En pausa»."""
    _current["paused"] = True


def finish(ok: bool, error: str = "") -> None:
    if not _current.get("id"):
        return
    handler = _current.get("handler")
    if handler:
        logging.getLogger().removeHandler(handler)
    error = error or ("" if ok else (handler.message if handler else "") or "Terminó con errores.")
    try:
        paused = ok and _current.get("paused")
        _current["tracker"].end(_current["id"], ok, _current.get("summary", ""), "" if paused else error,
                                "paused" if paused else "")
    except sqlite3.Error:
        pass
    _current.clear()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", default=str(common.ROOT / "pipeline" / "review"))
    args = parser.parse_args(argv)
    from review_queue import ReviewQueue
    queue = ReviewQueue(args.data_dir)
    for row in Tasks(queue.connect).recent(limit=15):
        progress = f" {row['done'] or 0}/{row['total']}" if row["total"] else ""
        print(f"{row['id']:>4} {row['status_label']:10} {row['label'][:40]:40} {(row['step'] or '')[:50]}{progress}"
              + (f" · {row['error']}" if row["error"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
