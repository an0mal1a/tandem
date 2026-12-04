"""Utilidades compartidas: rutas, slugs, meta.json y pipeline/index.csv."""
from __future__ import annotations

import csv
import json
import os
import re
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(os.environ.get("PROSPECTING_ROOT") or Path(__file__).resolve().parent.parent)
PROSPECTS = ROOT / "prospects"
PIPELINE = ROOT / "pipeline" / "index.csv"
CONFIG = ROOT / "config"
# Copia de config/ que trae la imagen de Docker fuera del volumen (ver Dockerfile). Con config/ montado
# como volumen, los archivos nuevos del repo (p. ej. briefing.yaml) solo llegan por aquí.
CONFIG_BASE = Path(os.environ["TANDEM_CONFIG_BASE"]) if os.environ.get("TANDEM_CONFIG_BASE", "").strip() else None


def config_file(name: str) -> Path:
    """Un archivo de configuración de la cuenta que lanzó el proceso (TANDEM_CONFIG_DIR, lo pone la
    bandeja) o, si no hay o no lo tiene, el de config/ (y si config/ tampoco, el de la imagen)."""
    custom = os.environ.get("TANDEM_CONFIG_DIR", "").strip()
    if custom and (Path(custom) / name).is_file():
        return Path(custom) / name
    if not (CONFIG / name).is_file() and CONFIG_BASE and (CONFIG_BASE / name).is_file():
        return CONFIG_BASE / name
    return CONFIG / name


def seed_config(base: Path | None = None, target: Path | None = None) -> list[str]:
    """Copia a config/ los archivos de la imagen que le faltan (nunca pisa uno que ya está: los de Ajustes
    se quedan como los dejaste). Devuelve las rutas copiadas, relativas a config/."""
    import shutil

    base, target = base or CONFIG_BASE, target or CONFIG
    if base is None or not base.is_dir() or base.resolve() == target.resolve():
        return []
    copied = []
    for source in sorted(base.rglob("*")):
        destination = target / source.relative_to(base)
        if source.is_file() and not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            copied.append(source.relative_to(base).as_posix())
    return copied

PIPELINE_FIELDS = [
    "slug", "name", "url", "status", "potential", "opportunity_score",
    "renewal_score", "renewal", "seo_difficulty", "created", "updated", "last_contact", "notes",
]
STATUSES = [
    "new", "triaged", "deep_done", "email_drafted", "contacted", "replied",
    "won", "lost", "disqualified", "disclosed",
]
POTENTIALS = ["", "bajo", "medio", "alto"]
DIFFICULTIES = ["", "baja", "media", "alta"]
RENEWALS = ["", "nueva", "mejorar", "mantener"]

_DOMAIN_RE = re.compile(r"^(https?://)?([a-z0-9-]+\.)+[a-z]{2,}(:\d+)?(/.*)?$", re.I)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today() -> str:
    return date.today().isoformat()


def looks_like_url(value: str) -> bool:
    value = value.strip()
    return bool(re.match(r"^https?://", value, re.I) or _DOMAIN_RE.match(value))


def normalize_url(raw: str) -> str:
    raw = raw.strip()
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw
    return raw


def slugify(value: str) -> str:
    """Slug estable. URL o dominio -> dominio sin www ('https://www.foo.com/x' -> 'foo-com').
    Cualquier otro texto -> nombre en minúsculas sin acentos."""
    value = value.strip()
    if looks_like_url(value):
        host = urlparse(normalize_url(value)).hostname or value
        value = re.sub(r"^www\.", "", host)
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value or "prospecto"


def prospect_dir(slug: str) -> Path:
    return PROSPECTS / slug


def load_meta(slug: str) -> dict:
    path = prospect_dir(slug) / "meta.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_meta(slug: str, meta: dict) -> None:
    path = prospect_dir(slug) / "meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")


def read_pipeline() -> list[dict]:
    if not PIPELINE.exists():
        return []
    with PIPELINE.open(newline="", encoding="utf-8") as fh:
        return [{k: row.get(k, "") for k in PIPELINE_FIELDS} for row in csv.DictReader(fh)]


def write_pipeline(rows: list[dict]) -> None:
    PIPELINE.parent.mkdir(parents=True, exist_ok=True)
    with PIPELINE.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=PIPELINE_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in PIPELINE_FIELDS})


def _validate(fields: dict) -> None:
    if "status" in fields and fields["status"] not in STATUSES:
        raise ValueError(f"status inválido '{fields['status']}'. Válidos: {', '.join(STATUSES)}")
    if "potential" in fields and fields["potential"] not in POTENTIALS:
        raise ValueError(f"potential inválido '{fields['potential']}'. Válidos: bajo, medio, alto")
    if "seo_difficulty" in fields and fields["seo_difficulty"] not in DIFFICULTIES:
        raise ValueError(f"seo_difficulty inválido '{fields['seo_difficulty']}'. Válidos: baja, media, alta")
    if "renewal" in fields and fields["renewal"] not in RENEWALS:
        raise ValueError(f"renewal inválido '{fields['renewal']}'. Válidos: nueva, mejorar, mantener")
    for key in fields:
        if key not in PIPELINE_FIELDS or key in ("slug", "created", "updated"):
            raise ValueError(f"campo no editable o desconocido: {key}")


def upsert_pipeline(slug: str, **fields) -> dict:
    fields = {k: ("" if v is None else str(v)) for k, v in fields.items()}
    _validate(fields)
    rows = read_pipeline()
    row = next((r for r in rows if r["slug"] == slug), None)
    if row is None:
        row = {k: "" for k in PIPELINE_FIELDS}
        row.update(slug=slug, status="new", created=today())
        rows.append(row)
    row.update(fields)
    row["updated"] = today()
    write_pipeline(rows)
    return row
