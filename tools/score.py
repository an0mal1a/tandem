#!/usr/bin/env python3
"""Puntuación de oportunidad técnica (0-100) a partir de derived/stack.json.

Mide el margen de mejora de la web con las reglas de config/scoring.yaml. NO mide si el
negocio es buen cliente: eso lo decide el agente. Los hallazgos de seguridad NO suman: se
informan aparte y nunca son argumento comercial.

    uv run python tools/score.py <slug>
"""
from __future__ import annotations

import argparse
import json
import re
import sys

import yaml

import common


def load_config() -> dict:
    return yaml.safe_load((common.CONFIG / "scoring.yaml").read_text(encoding="utf-8"))


def _jquery_major(techs: list[dict]) -> int | None:
    for t in techs:
        if t["name"] == "jQuery" and t.get("version"):
            m = re.match(r"(\d+)", t["version"])
            return int(m.group(1)) if m else None
    return None


def evaluate(stack: dict) -> dict[str, tuple[bool, str]]:
    """Cada regla devuelve (se cumple, motivo)."""
    s, techs = stack["signals"], stack["technologies"]
    year = stack.get("current_year") or 0
    title, desc = s.get("title", ""), s.get("meta_description", "")
    imgs, missing = s.get("image_count", 0), s.get("images_missing_alt", 0)
    copyright_year = s.get("copyright_year")
    jq = _jquery_major(techs)
    has_cta = s.get("has_form") or s.get("has_tel") or s.get("has_whatsapp") or s.get("booking_widget")
    return {
        "no_https": (not s.get("https"), "La web se sirve sin HTTPS"),
        "not_responsive": (not s.get("viewport"), "Sin meta viewport: probablemente no es responsive"),
        "noindex_home": (bool(s.get("noindex")), "La home tiene noindex: Google no la indexa"),
        "stale_copyright": (
            bool(copyright_year and year and copyright_year <= year - 2),
            f"Copyright de {copyright_year}: web aparentemente sin mantenimiento",
        ),
        "title_issue": (
            not title or len(title) < 15 or len(title) > 65,
            f"Título ausente o fuera de rango (longitud {len(title)})",
        ),
        "missing_meta_description": (not desc, "Sin meta description"),
        "h1_issue": (s.get("h1_count") != 1, f"{s.get('h1_count')} etiquetas H1 en la home (debería haber 1)"),
        "no_schema": (not s.get("schema_types"), "Sin datos estructurados (schema.org)"),
        "no_analytics": (not s.get("analytics"), "No se detecta analítica"),
        "no_consent_or_legal": (
            not (s.get("consent_tool") or s.get("has_cookie_policy_link")) or not s.get("has_privacy_link"),
            "Sin gestor/política de cookies o sin enlace a privacidad visibles",
        ),
        "images_without_alt": (
            imgs >= 5 and missing / imgs > 0.5,
            f"{missing} de {imgs} imágenes sin texto alternativo",
        ),
        "no_sitemap": (not s.get("sitemap"), "No se encontró sitemap.xml útil"),
        "no_clear_cta": (not has_cta, "Sin formulario, teléfono, WhatsApp ni reservas visibles"),
        "old_jquery": (jq is not None and jq < 3, f"jQuery {jq}.x obsoleto"),
    }


def score(stack: dict, config: dict) -> dict:
    weights = config["opportunity_rules"]
    bands = config["bands"]
    breakdown, total = [], 0
    for rule, (hit, why) in evaluate(stack).items():
        points = int(weights.get(rule, 0))
        if hit and points:
            breakdown.append({"rule": rule, "points": points, "why": why})
            total += points
    total = min(100, total)
    band = "alto" if total >= bands["alto_min"] else "medio" if total >= bands["medio_min"] else "bajo"
    findings = stack.get("security_findings", [])
    return {
        "opportunity_score": total,
        "technical_band": band,
        "breakdown": sorted(breakdown, key=lambda b: -b["points"]),
        "security_findings": [(f["severity"], f["id"]) for f in findings if f["severity"] != "info"],
        "has_serious_security_finding": any(f["severity"] in ("high", "medium") for f in findings),
        "note": "Banda técnica orientativa. El potencial final lo decide el agente con el encaje de negocio.",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Puntuación de oportunidad técnica.")
    ap.add_argument("slug")
    args = ap.parse_args(argv)
    path = common.prospect_dir(args.slug) / "derived" / "stack.json"
    if not path.exists():
        print(f"Falta {path}: ejecuta antes tools/stack.py {args.slug}", file=sys.stderr)
        return 2
    stack = json.loads(path.read_text(encoding="utf-8"))
    result = score(stack, load_config())
    (path.parent / "triage.json").write_text(json.dumps(result, indent=4, ensure_ascii=False) + "\n", "utf-8")
    meta = common.load_meta(args.slug)
    meta["opportunity_score"] = result["opportunity_score"]
    common.save_meta(args.slug, meta)
    common.upsert_pipeline(args.slug, opportunity_score=result["opportunity_score"])
    print(json.dumps(result, ensure_ascii=False, indent=4))
    return 0


if __name__ == "__main__":
    sys.exit(main())
