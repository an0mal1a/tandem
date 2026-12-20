"""Runs the documented Coolify schedules for the prospecting bot."""
from __future__ import annotations

import logging
import os
import signal
import sqlite3
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
POLL_SECONDS = 15
LOG = logging.getLogger("tandem.scheduler")


def due_slots(now: datetime) -> list[tuple[str, str]]:
    """Return scheduled commands and their unique calendar slots."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")

    slots = []
    if now.weekday() == 0 and now.hour == 9 and now.minute == 0:
        slots.append(("run", now.strftime("%Y-%m-%d")))
    if 9 <= now.hour <= 20 and now.minute == 30:
        slots.append(("worker", now.strftime("%Y-%m-%d-%H")))
    return slots


def claim_slot(state_path: Path, job: str, slot: str) -> bool:
    """Persist a schedule slot before starting it so restarts do not duplicate it."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(state_path, timeout=30) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS scheduled_runs "
            "(job TEXT NOT NULL, slot TEXT NOT NULL, PRIMARY KEY (job, slot))"
        )
        cursor = conn.execute(
            "INSERT OR IGNORE INTO scheduled_runs (job, slot) VALUES (?, ?)",
            (job, slot),
        )
        return cursor.rowcount == 1


def finish_children(children: dict[str, subprocess.Popen]) -> None:
    running = [process for process in children.values() if process.poll() is None]
    for process in running:
        process.terminate()
    for process in running:
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    timezone_name = os.environ.get("TZ", "Europe/Madrid")
    try:
        timezone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        LOG.error("Unknown schedule timezone %r; install its tzdata or set TZ.", timezone_name)
        return 2

    state_path = Path(
        os.environ.get("TANDEM_SCHEDULER_STATE", ROOT / "pipeline" / "coolify-scheduler.sqlite3")
    )
    stop = threading.Event()
    children: dict[str, subprocess.Popen] = {}

    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    LOG.info("Scheduler active in %s: weekly run Monday 09:00; worker 09:30–20:30 hourly.", timezone_name)

    try:
        while not stop.is_set():
            for job, process in list(children.items()):
                result = process.poll()
                if result is not None:
                    LOG.info("Scheduled %s finished with exit code %s.", job, result)
                    del children[job]

            now = datetime.now(timezone)
            for job, slot in due_slots(now):
                if not claim_slot(state_path, job, slot):
                    continue
                if job in children:
                    LOG.warning("Skipping scheduled %s at %s: its previous run is still active.", job, slot)
                    continue
                try:
                    children[job] = subprocess.Popen(
                        [sys.executable, str(ROOT / "tools" / "prospecting_bot.py"), job],
                        cwd=ROOT,
                    )
                except OSError:
                    LOG.exception("Could not start scheduled %s.", job)
                else:
                    LOG.info("Started scheduled %s for slot %s.", job, slot)
            stop.wait(POLL_SECONDS)
    finally:
        finish_children(children)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
