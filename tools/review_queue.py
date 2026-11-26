"""Cola local de prospección, independiente del seguimiento comercial."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common import now_iso
from discovery import Business

DECISIONS = {"pending", "interested", "later", "discarded"}


class ReviewQueue:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.assets = self.root / "captures"
        self.root.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS leads (
                    id TEXT PRIMARY KEY,
                    source_key TEXT NOT NULL UNIQUE,
                    identity TEXT NOT NULL,
                    business TEXT NOT NULL,
                    assessment TEXT,
                    priority INTEGER NOT NULL DEFAULT 0,
                    assessed_at TEXT,
                    decision TEXT NOT NULL DEFAULT 'pending',
                    decided_at TEXT
                );
                CREATE INDEX IF NOT EXISTS leads_identity ON leads(identity);
                CREATE TABLE IF NOT EXISTS checkpoints (query TEXT PRIMARY KEY, offset INTEGER NOT NULL);
            """)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.root / "queue.sqlite3", timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _save(self, conn: sqlite3.Connection, business: Business) -> None:
        found = conn.execute("SELECT id, business FROM leads WHERE source_key = ?", (business.key,)).fetchone()
        if found is None:
            matches = conn.execute("SELECT id, business FROM leads WHERE identity = ?", (business.identity,)).fetchall()
            if len(matches) == 1:
                previous = Business(**json.loads(matches[0]["business"]))
                if not business.source_id or not previous.source_id:
                    found = matches[0]
        if found:
            previous = Business(**json.loads(found["business"]))
            # Un resultado de otra consulta puede traer una categoría distinta para la misma ficha.
            data = asdict(business if business.source_id or not previous.source_id else previous)
            data["sector"] = previous.sector or business.sector
            current = Business(**data)
            conn.execute("UPDATE leads SET business = ?, identity = ?, source_key = ? WHERE id = ?",
                         (json.dumps(data, ensure_ascii=False), current.identity, current.key, found["id"]))
        else:
            conn.execute("INSERT INTO leads(id, source_key, identity, business) VALUES (?, ?, ?, ?)",
                         (business.key, business.key, business.identity, json.dumps(asdict(business), ensure_ascii=False)))

    def add(self, businesses: list[Business], query: str = "", offset: int = 0) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for business in businesses:
                self._save(conn, business)
            if query:
                conn.execute("INSERT OR REPLACE INTO checkpoints VALUES (?, ?)", (query, offset))

    def offset(self, query: str) -> int:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT offset FROM checkpoints WHERE query = ?", (query,)).fetchone()
            return row["offset"] if row else 0

    def unassessed(self, limit: int, refresh: bool, source: str) -> list[tuple[str, Business]]:
        retry = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT id, business FROM leads
                WHERE decision = 'pending' AND json_extract(business, '$.source') = ?
                  AND (assessment IS NULL OR ? OR
                       (json_extract(assessment, '$.status') = 'unverified' AND assessed_at < ?))
                ORDER BY assessed_at IS NOT NULL,
                         ROW_NUMBER() OVER (
                             PARTITION BY json_extract(business, '$.town'), json_extract(business, '$.sector')
                             ORDER BY assessed_at, rowid
                         ), rowid
                LIMIT ?
            """, (source, refresh, retry, limit)).fetchall()
        return [(row["id"], Business(**json.loads(row["business"]))) for row in rows]

    def assess(self, lead_id: str, assessment: dict) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("""
                UPDATE leads SET assessment = ?, priority = ?, assessed_at = ? WHERE id = ?
            """, (json.dumps(assessment, ensure_ascii=False), assessment["priority"], now_iso(), lead_id))

    def decide(self, lead_id: str, decision: str) -> bool:
        if decision not in DECISIONS:
            raise ValueError("Decisión desconocida.")
        with closing(self.connect()) as conn, conn:
            cursor = conn.execute("UPDATE leads SET decision = ?, decided_at = ? WHERE id = ? AND assessment IS NOT NULL",
                                  (decision, now_iso(), lead_id))
            return cursor.rowcount > 0

    def cards(self, tab: str, limit: int = 10, page: int = 1) -> tuple[list[dict], bool]:
        filters = {
            "pending": "decision = 'pending' AND priority > 0 AND json_extract(assessment, '$.status') IN "
                       "('no_website', 'redesign', 'improve', 'unverified')",
            "interested": "decision = 'interested'",
            "later": "decision = 'later'",
            "discarded": "decision = 'discarded'",
            "all": "1 = 1",
        }
        with closing(self.connect()) as conn:
            rows = conn.execute(f"""
                SELECT * FROM leads WHERE assessment IS NOT NULL AND {filters[tab]}
                ORDER BY priority DESC, assessed_at DESC, id
                LIMIT ? OFFSET ?
            """, (limit + 1, (page - 1) * limit)).fetchall()
        cards = [{"id": row["id"], "business": json.loads(row["business"]), "review": json.loads(row["assessment"]),
                  "decision": row["decision"], "assessed_at": row["assessed_at"]} for row in rows[:limit]]
        return cards, len(rows) > limit

    def summary(self) -> dict:
        with closing(self.connect()) as conn:
            row = conn.execute("""
                SELECT COUNT(assessment) AS evaluated, COUNT(*) AS discovered, MAX(assessed_at) AS last_run,
                       COALESCE(SUM(decision = 'interested'), 0) AS interested,
                       COALESCE(SUM(decision = 'pending' AND priority > 0), 0) AS pending
                FROM leads
            """).fetchone()
            return dict(row)
