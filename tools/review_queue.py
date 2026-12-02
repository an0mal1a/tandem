"""Cola local de prospección, independiente del seguimiento comercial."""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common import now_iso
from discovery import Business, words

DECISIONS = {"pending", "interested", "later", "discarded"}
# Sin lot.discover_below en la configuración: con estas fichas o más sin revisar, el lote no busca nuevas.
DISCOVER_BELOW = 100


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
                CREATE TABLE IF NOT EXISTS analyses (
                    lead_id TEXT PRIMARY KEY REFERENCES leads(id),
                    slug TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    result TEXT
                );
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
            data["manual_url"] = previous.manual_url or business.manual_url  # la web que pusiste a mano no se pierde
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

    def unassessed(self, limit: int | None, refresh: bool, source: str) -> list[tuple[str, Business]]:
        """Fichas por evaluar: nuevas, por verificar tras 7 días y fuera de perfil tras 30 días
        (por si ha cambiado el perfil o el negocio)."""
        now = datetime.now(timezone.utc)
        retry = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        recheck = (now - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT id, business FROM leads
                WHERE decision = 'pending' AND json_extract(business, '$.source') = ?
                  AND (assessment IS NULL OR ? OR
                       (json_extract(assessment, '$.status') = 'unverified' AND assessed_at < ?) OR
                       (json_extract(assessment, '$.status') = 'skipped' AND assessed_at < ?))
                ORDER BY assessed_at IS NOT NULL,
                         ROW_NUMBER() OVER (
                             PARTITION BY json_extract(business, '$.town'), json_extract(business, '$.sector')
                             ORDER BY assessed_at, rowid
                         ), rowid
                LIMIT ?
            """, (source, refresh, retry, recheck, -1 if limit is None else limit)).fetchall()
        return [(row["id"], Business(**json.loads(row["business"]))) for row in rows]

    def unscanned(self, source: str = "dataforseo") -> int:
        """Fichas pendientes que aún no se han evaluado nunca (lo que queda por revisar)."""
        with closing(self.connect()) as conn:
            return conn.execute("""
                SELECT COUNT(*) FROM leads
                WHERE decision = 'pending' AND assessment IS NULL AND json_extract(business, '$.source') = ?
            """, (source,)).fetchone()[0]

    def name_counts(self) -> Counter:
        """Cuántas fichas comparten nombre: tres o más suelen ser una cadena."""
        with closing(self.connect()) as conn:
            names = conn.execute("SELECT json_extract(business, '$.name') AS name FROM leads").fetchall()
        return Counter(words(row["name"] or "") for row in names)

    def assess(self, lead_id: str, assessment: dict) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("""
                UPDATE leads SET assessment = ?, priority = ?, assessed_at = ? WHERE id = ?
            """, (json.dumps(assessment, ensure_ascii=False), assessment["priority"], now_iso(), lead_id))

    def set_website(self, lead_id: str, url: str) -> bool:
        """Guarda la web que indicaste a mano (vacío = volver a la de la ficha). La aplica el próximo escaneo."""
        with closing(self.connect()) as conn, conn:
            cursor = conn.execute("UPDATE leads SET business = json_set(business, '$.manual_url', ?) WHERE id = ?",
                                  (url, lead_id))
            return cursor.rowcount > 0

    def decide(self, lead_id: str, decision: str) -> bool:
        if decision not in DECISIONS:
            raise ValueError("Decisión desconocida.")
        with closing(self.connect()) as conn, conn:
            cursor = conn.execute("UPDATE leads SET decision = ?, decided_at = ? WHERE id = ? AND assessment IS NOT NULL",
                                  (decision, now_iso(), lead_id))
            return cursor.rowcount > 0

    def cards(self, tab: str, limit: int = 10, page: int = 1, warm: int = 60) -> tuple[list[dict], bool]:
        filters = {
            "pending": "l.decision = 'pending' AND l.priority >= :warm",
            "interested": "l.decision = 'interested'",
            "later": "l.decision = 'later'",
            "discarded": "l.decision = 'discarded'",
            "all": "1 = 1",
        }
        with closing(self.connect()) as conn:
            rows = conn.execute(f"""
                SELECT l.*, a.slug AS a_slug, a.status AS a_status, a.finished_at AS a_finished, a.result AS a_result
                FROM leads l LEFT JOIN analyses a ON a.lead_id = l.id
                WHERE l.assessment IS NOT NULL AND {filters[tab]}
                ORDER BY l.priority DESC, l.assessed_at DESC, l.id
                LIMIT :limit OFFSET :offset
            """, {"warm": warm, "limit": limit + 1, "offset": (page - 1) * limit}).fetchall()
        cards = []
        for row in rows[:limit]:
            analysis = None
            if row["a_status"]:
                analysis = {"slug": row["a_slug"], "status": row["a_status"], "finished_at": row["a_finished"],
                            **json.loads(row["a_result"] or "{}")}
            cards.append({"id": row["id"], "business": json.loads(row["business"]),
                          "review": json.loads(row["assessment"]), "decision": row["decision"],
                          "assessed_at": row["assessed_at"], "analysis": analysis})
        return cards, len(rows) > limit

    def card(self, lead_id: str) -> dict | None:
        with closing(self.connect()) as conn:
            row = conn.execute("""
                SELECT l.*, a.slug AS a_slug, a.status AS a_status, a.finished_at AS a_finished, a.result AS a_result
                FROM leads l LEFT JOIN analyses a ON a.lead_id = l.id WHERE l.id = ? AND l.assessment IS NOT NULL
            """, (lead_id,)).fetchone()
        if row is None:
            return None
        analysis = None
        if row["a_status"]:
            analysis = {"slug": row["a_slug"], "status": row["a_status"], "finished_at": row["a_finished"],
                        **json.loads(row["a_result"] or "{}")}
        return {"id": row["id"], "business": json.loads(row["business"]), "review": json.loads(row["assessment"]),
                "decision": row["decision"], "assessed_at": row["assessed_at"], "analysis": analysis}

    def summary(self, warm: int = 60, hot: int = 80) -> dict:
        with closing(self.connect()) as conn:
            row = conn.execute("""
                SELECT COUNT(assessment) AS evaluated, COUNT(*) AS discovered, MAX(assessed_at) AS last_run,
                       COALESCE(SUM(decision = 'interested'), 0) AS interested,
                       COALESCE(SUM(decision = 'pending' AND priority >= :warm), 0) AS pending,
                       COALESCE(SUM(assessment IS NOT NULL AND priority >= :hot), 0) AS hot,
                       COALESCE(SUM(assessment IS NOT NULL AND priority >= :warm AND priority < :hot), 0) AS warm,
                       COALESCE(SUM(json_extract(assessment, '$.status') = 'skipped'), 0) AS skipped,
                       (SELECT COUNT(*) FROM analyses WHERE status = 'done') AS analysed
                FROM leads
            """, {"warm": warm, "hot": hot}).fetchone()
            return dict(row)

    # Análisis completos lanzados por el piloto automático

    def for_analysis(self, min_score: int, limit: int) -> list[tuple[str, Business, dict]]:
        """Fichas calientes con web propia, sin descartar y sin análisis previo."""
        with closing(self.connect()) as conn:
            rows = conn.execute("""
                SELECT l.id, l.business, l.assessment FROM leads l LEFT JOIN analyses a ON a.lead_id = l.id
                WHERE l.priority >= ? AND l.decision != 'discarded' AND a.lead_id IS NULL
                  AND json_extract(l.assessment, '$.status') IN ('redesign', 'improve', 'keep')
                ORDER BY l.priority DESC, l.assessed_at DESC
                LIMIT ?
            """, (min_score, limit)).fetchall()
        return [(row["id"], Business(**json.loads(row["business"])), json.loads(row["assessment"])) for row in rows]

    def start_analysis(self, lead_id: str, slug: str) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO analyses(lead_id, slug, status, started_at) VALUES (?, ?, 'running', ?)",
                         (lead_id, slug, now_iso()))

    def finish_analysis(self, lead_id: str, status: str, result: dict) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE analyses SET status = ?, finished_at = ?, result = ? WHERE lead_id = ?",
                         (status, now_iso(), json.dumps(result, ensure_ascii=False), lead_id))

    def abandon_running(self) -> None:
        """Con el bloqueo del lote tomado, un análisis 'running' es de un proceso que murió."""
        with closing(self.connect()) as conn, conn:
            conn.execute("""UPDATE analyses SET status = 'failed', finished_at = ?,
                            result = '{"error": "El proceso se interrumpió antes de terminar."}'
                            WHERE status = 'running'""", (now_iso(),))

    def forget_analysis(self, lead_id: str) -> bool:
        """Permite repetir un análisis fallido."""
        with closing(self.connect()) as conn, conn:
            return conn.execute("DELETE FROM analyses WHERE lead_id = ? AND status != 'running'",
                                (lead_id,)).rowcount > 0
