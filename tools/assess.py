#!/usr/bin/env python3
"""Valoración "¿merece web nueva?" a partir de derived/assessment.json.

El agente puntúa cada dimensión de 0 a 3 mirando las capturas y los datos; esta herramienta
(1) le da pistas calculadas por las otras herramientas, (2) valida que cada puntuación tenga
evidencia comprobable y (3) calcula la puntuación de renovación y el veredicto.

    uv run python tools/assess.py <slug> --hints    # pistas por dimensión, no escribe nada
    uv run python tools/assess.py <slug>            # valida, calcula y guarda renewal.json

Además del JSON de puntuaciones, el agente rellena `business_lines` (¿se reconoce cada línea
de negocio, p. ej. el restaurante, a primera vista?) e `identity_check` (¿la web cuenta lo mismo
que la ficha de Google?, obligatorio si existe raw/gbp.md). Eso alimenta la pista de claridad.

Veredictos: nueva (web nueva), mejorar (rediseño parcial o mejoras), mantener (no es venta
de web). Pesos, tramos y disparadores en config/scoring.yaml (sección renewal).
Formato de assessment.json y rúbrica: playbooks/web-renewal.md.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

import check_evidence
import common

ANSWERS = {"yes": 0.0, "partial": 0.5, "no": 1.0}
TEST_KEYS = ("what_they_do", "for_whom", "where", "next_action")
SECURITY_RX = re.compile(r"vulnerab|hack|brecha|exploit|instalador|expuest|inyecci", re.I)
VISIBLE = {"yes": 0, "partial": 1, "no": 2}
SOURCES = {"web", "google", "both"}
SEO_RULES = {"title_issue", "missing_meta_description", "h1_issue", "no_schema", "no_sitemap",
             "noindex_home", "images_without_alt"}


def load_config() -> dict:
    return yaml.safe_load((common.CONFIG / "scoring.yaml").read_text(encoding="utf-8"))["renewal"]


def _load(base: Path, rel: str) -> dict | None:
    path = base / rel
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def clarity_from_test(test: dict) -> int | None:
    if not test or any(k not in test or test[k] not in ANSWERS for k in TEST_KEYS):
        return None
    points = sum(ANSWERS[test[k]] for k in TEST_KEYS)
    return 3 if points >= 3 else 2 if points >= 2 else 1 if points >= 1 else 0


def _identity_floor(assessment: dict) -> tuple[int, str]:
    """Mínimo de la pista de claridad según business_lines e identity_check."""
    floor, why = 0, []
    lines = assessment.get("business_lines") or []
    hidden = [l["name"] for l in lines if l.get("visible") == "no"]
    partial = [l["name"] for l in lines if l.get("visible") == "partial"]
    if hidden:
        floor, why = 2, why + [f"no se reconoce a primera vista: {', '.join(hidden)}"]
    elif partial:
        floor, why = max(floor, 1), why + [f"se reconoce a medias: {', '.join(partial)}"]
    match = (assessment.get("identity_check") or {}).get("match")
    if match == "no":
        floor, why = max(floor, 2), why + ["la web y la ficha de Google cuentan cosas distintas"]
    elif match == "partial":
        floor, why = max(floor, 1), why + ["la web y la ficha de Google solo coinciden en parte"]
    return floor, "; ".join(why)


def hints(base: Path, assessment: dict | None = None) -> dict[str, dict]:
    """Pista 0-3 por dimensión (o None si no hay datos) y de dónde sale."""
    legacy = _load(base, "derived/legacy.json")
    render = _load(base, "raw/render.json")
    triage = _load(base, "derived/triage.json")
    first = _load(base, "derived/first_screen.json")
    stack = _load(base, "derived/stack.json") or {}
    sig = stack.get("signals", {})
    out: dict[str, dict] = {}

    def put(dim: str, value: int | None, basis: str) -> None:
        out[dim] = {"hint": value, "basis": basis}

    put("visual_design", legacy["design_hint"] if legacy else None,
        f"época estimada: {legacy['estimated_era']}" if legacy else "sin legacy.json: ejecuta tools/legacy.py")
    put("technology", legacy["tech_hint"] if legacy else None,
        f"{len(legacy['tech_signals'])} señales técnicas, {legacy['tech_points']} puntos" if legacy else "sin legacy.json")

    mobile = (render or {}).get("mobile") or {}
    probe = mobile.get("probe") or {}
    if mobile.get("ok"):
        if mobile.get("scaled_down_desktop_layout") or probe.get("horizontal_overflow"):
            put("mobile", 3, "en móvil se ve la versión de escritorio reducida o hay scroll horizontal")
        elif (probe.get("small_text_share") or 0) > 0.3:
            put("mobile", 2, f"{int(probe['small_text_share'] * 100)}% del texto por debajo de 12 px")
        elif (probe.get("min_font_px") or 99) < 12:
            put("mobile", 1, f"texto mínimo de {probe['min_font_px']} px")
        else:
            put("mobile", 0, "sin desbordamiento ni texto diminuto en 390 px")
    elif sig:
        put("mobile", 3 if not sig.get("viewport") else None,
            "sin meta viewport" if not sig.get("viewport") else "sin capturas: no se puede valorar solo con el HTML")
    else:
        put("mobile", None, "sin datos")

    desk = (render or {}).get("desktop") or {}
    if desk.get("ok"):
        rq, vit = desk.get("requests", {}), desk.get("vitals") or {}
        mb = rq.get("total_bytes", 0) / 1_048_576
        lcp, load = vit.get("lcp_ms") or 0, vit.get("load_ms") or 0
        big = rq.get("images_over_300kb", 0)
        if mb > 6 or lcp > 4000 or load > 8000:
            level = 3
        elif mb > 3.5 or lcp > 2500 or load > 5000 or big >= 3:
            level = 2
        elif mb > 1.8 or lcp > 1800 or big >= 1:
            level = 1
        else:
            level = 0
        put("performance", level, f"{mb:.1f} MB, LCP {lcp} ms, {big} imágenes >300 KB (medida de laboratorio)")
    else:
        put("performance", None, "sin raw/render.json")

    if triage:
        pts = sum(b["points"] for b in triage["breakdown"] if b["rule"] in SEO_RULES)
        noindex = any(b["rule"] == "noindex_home" for b in triage["breakdown"])
        put("seo_foundation", 3 if noindex or pts >= 20 else 2 if pts >= 12 else 1 if pts >= 5 else 0,
            f"{pts} puntos de reglas SEO básicas en triage.json")
        no_cta = any(b["rule"] == "no_clear_cta" for b in triage["breakdown"])
    else:
        put("seo_foundation", None, "sin triage.json")
        no_cta = False

    if first:
        if no_cta:
            put("conversion", 3, "sin formulario, teléfono, WhatsApp ni reservas")
        elif not first["ctas"] and not first["contact_in_header"]:
            put("conversion", 1, "ningún botón de acción ni contacto en la cabecera")
        else:
            put("conversion", None, "hay vías de contacto: valora la fricción mirando la captura")
        t = first["trust"]
        flags = sum([t["reviews_or_testimonials"], t["about_or_team"], t["address"], t["opening_hours"],
                     bool(t["social_networks"]), bool(sig.get("has_privacy_link")), bool(sig.get("has_legal_notice_link"))])
        put("trust", 3 if flags <= 1 else 2 if flags <= 3 else 1 if flags <= 5 else 0, f"{flags} de 7 señales de confianza")
        cf = first["content_flags"]
        year = stack.get("current_year") or 0
        latest = first["freshness"]["latest_dated_year"] or sig.get("copyright_year")
        if cf["placeholder_text"]:
            put("content", 3, "texto de relleno o 'en construcción'")
        elif cf["words_in_home"] < 120:
            put("content", 2, f"solo {cf['words_in_home']} palabras en la home")
        elif latest and year and latest <= year - 3:
            put("content", 1, f"último año visible: {latest}")
        else:
            put("content", None, "sin señales automáticas")
        clar = clarity_from_test((assessment or {}).get("five_second_test") or {})
        if clar is not None:
            put("clarity", clar, "resultado del test de los 5 segundos")
        elif first["no_h1"] or first["generic_h1"] or first["hero_words"] < 15:
            put("clarity", 2, "H1 ausente o genérico, o muy poco texto al entrar")
        else:
            put("clarity", None, "haz el test de los 5 segundos")
        labels = len(first["nav_labels"])
        flags = [labels > 8, labels <= 1, first["hero_words"] < 15, not first["ctas"]]
        reasons = [txt for on, txt in zip(flags, (f"menú de {labels} entradas", "menú casi vacío",
                                                  "casi sin texto al entrar", "ningún botón de acción")) if on]
        put("usability", min(3, len(reasons)) if reasons else None,
            ", ".join(reasons) if reasons else "sin señales automáticas: abre la captura y prueba la tarea de 3 clics")
    else:
        for dim in ("conversion", "trust", "content", "clarity", "usability"):
            put(dim, None, "sin first_screen.json: ejecuta tools/firstscreen.py")
    # lo que el agente ya ha anotado sobre líneas de negocio e identidad endurece la pista de claridad
    extra, why = _identity_floor(assessment or {})
    if extra:
        cur = out.get("clarity", {}).get("hint")
        out["clarity"] = {"hint": max(cur or 0, extra), "basis": (out.get("clarity", {}).get("basis", "") + "; " + why).strip("; ")}
    return out


def _check_evidence(label: str, evidence: list, base: Path, need_seen: bool) -> list[str]:
    problems: list[str] = []
    seen = 0
    for ev in evidence:
        if not check_evidence.ANY_TAG_RX.search(ev):
            problems.append(f"{label}: evidencia sin etiqueta [V:...], [D] o [N/V]: {ev[:60]}")
        for m in check_evidence.TAG_RX.finditer(ev):
            seen += 1
            rel, quote = m.group(1), m.group(2)
            target = (base / rel).resolve()
            if base.resolve() not in target.parents or not target.is_file():
                problems.append(f"{label}: no existe '{rel}'")
            elif quote and check_evidence._norm(quote) not in check_evidence._norm(
                    target.read_text(encoding="utf-8", errors="replace")):
                problems.append(f"{label}: la cita \"{quote}\" no aparece en '{rel}'")
    if need_seen and seen == 0:
        problems.append(f"{label}: necesita al menos una evidencia [V: ruta]")
    return problems


def _validate_identity(assessment: dict, base: Path) -> list[str]:
    problems: list[str] = []
    has_gbp = (base / "raw" / "gbp.md").exists()
    for i, line in enumerate(assessment.get("business_lines") or [], start=1):
        label = f"business_lines[{i}] '{line.get('name', '?')}'"
        if not str(line.get("name", "")).strip():
            problems.append(f"business_lines[{i}]: falta name")
        if line.get("source") not in SOURCES:
            problems.append(f"{label}: source debe ser web, google o both")
        if line.get("visible") not in VISIBLE:
            problems.append(f"{label}: visible debe ser yes, partial o no")
            continue
        if line.get("source") in ("google", "both") and not has_gbp:
            problems.append(f"{label}: cita la ficha de Google pero no existe raw/gbp.md")
        if line["visible"] != "yes":
            if not line.get("evidence"):
                problems.append(f"{label}: sin evidencia")
            else:
                problems += _check_evidence(label, line["evidence"], base, need_seen=True)
    ident = assessment.get("identity_check")
    if has_gbp and not ident:
        problems.append("identity_check: obligatorio porque existe raw/gbp.md (web_says, google_says, match, evidence)")
    if ident:
        for key in ("web_says", "google_says"):
            if not str(ident.get(key, "")).strip():
                problems.append(f"identity_check: falta {key}")
        if ident.get("match") not in VISIBLE:
            problems.append("identity_check: match debe ser yes, partial o no")
        elif ident["match"] != "yes":
            problems += _check_evidence("identity_check", ident.get("evidence") or [], base, need_seen=True)
    return problems


def validate(assessment: dict, base: Path, config: dict, hint_map: dict[str, dict]) -> list[str]:
    problems: list[str] = []
    dims = list(config["weights"])
    if not str(assessment.get("business_summary", "")).strip():
        problems.append("falta business_summary (una frase: a qué se dedica según la web)")
    test = assessment.get("five_second_test") or {}
    for k in TEST_KEYS:
        if test.get(k) not in ANSWERS:
            problems.append(f"five_second_test.{k} debe ser yes, partial o no")
    got = assessment.get("dimensions") or {}
    for dim in dims:
        item = got.get(dim)
        if item is None:
            problems.append(f"falta la dimensión '{dim}'")
            continue
        score = item.get("score")
        if not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 3:
            problems.append(f"{dim}: score debe ser un entero de 0 a 3")
            continue
        evidence = item.get("evidence") or []
        if score >= 1 and not evidence:
            problems.append(f"{dim}: puntuación {score} sin evidencia")
        seen = 0
        for ev in evidence:
            if not check_evidence.ANY_TAG_RX.search(ev):
                problems.append(f"{dim}: evidencia sin etiqueta [V:...], [D] o [N/V]: {ev[:60]}")
            for m in check_evidence.TAG_RX.finditer(ev):
                seen += 1
                rel, quote = m.group(1), m.group(2)
                target = (base / rel).resolve()
                if base.resolve() not in target.parents or not target.is_file():
                    problems.append(f"{dim}: no existe '{rel}'")
                elif quote and check_evidence._norm(quote) not in check_evidence._norm(
                        target.read_text(encoding="utf-8", errors="replace")):
                    problems.append(f"{dim}: la cita \"{quote}\" no aparece en '{rel}'")
        if score >= 2 and seen == 0:
            problems.append(f"{dim}: un problema de nivel {score} necesita al menos una evidencia [V: ruta]")
        hint = (hint_map.get(dim) or {}).get("hint")
        if hint is not None and abs(score - hint) >= 2 and not str(item.get("note", "")).strip():
            problems.append(f"{dim}: tu puntuación ({score}) difiere de la pista ({hint}) en 2 o más: explícalo en 'note'")
    problems += _validate_identity(assessment, base)
    for extra in set(got) - set(dims):
        problems.append(f"dimensión desconocida '{extra}'")
    reasons = assessment.get("top_reasons") or []
    if len(reasons) > 5:
        problems.append("top_reasons: máximo 5")
    for r in reasons:
        dim = r.get("dimension")
        if dim not in dims:
            problems.append(f"top_reasons: dimensión desconocida '{dim}'")
        elif (got.get(dim) or {}).get("score", 0) < 1:
            problems.append(f"top_reasons: '{dim}' tiene puntuación 0, no es una razón")
        if not str(r.get("pitch", "")).strip():
            problems.append(f"top_reasons: falta 'pitch' en {dim}")
        if SECURITY_RX.search(str(r.get("pitch", ""))):
            problems.append("top_reasons: los hallazgos de seguridad no son argumento comercial (ver /disclose)")
    if "counter_signals" not in assessment:
        problems.append("falta counter_signals (puede ser una lista vacía): razones para NO vender web nueva")
    return problems


def compute(assessment: dict, config: dict) -> dict:
    weights = config["weights"]
    scores = {d: int(assessment["dimensions"][d]["score"]) for d in weights}
    total = round(sum(weights[d] * scores[d] / 3 for d in weights))
    forced = [f"{r['dimension']}>={r['min']}" for r in config.get("force_nueva_if", [])
              if scores.get(r["dimension"], 0) >= r["min"]]
    bands = config["bands"]
    if total >= bands["nueva_min"] or forced:
        verdict = "nueva"
    elif total >= bands["mejorar_min"]:
        verdict = "mejorar"
    else:
        verdict = "mantener"
    return {
        "renewal_score": total,
        "verdict": verdict,
        "forced_by": forced if total < bands["nueva_min"] else [],
        "dimensions": [
            {"dimension": d, "score": scores[d], "weight": weights[d], "points": round(weights[d] * scores[d] / 3, 1)}
            for d in sorted(weights, key=lambda d: -weights[d] * scores[d])
        ],
        "five_second_test": assessment.get("five_second_test"),
        "business_lines": assessment.get("business_lines", []),
        "identity_check": assessment.get("identity_check"),
        "top_reasons": assessment.get("top_reasons", []),
        "counter_signals": assessment.get("counter_signals", []),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Valoración de renovación web.")
    ap.add_argument("slug")
    ap.add_argument("--hints", action="store_true", help="Solo mostrar pistas por dimensión")
    args = ap.parse_args(argv)
    base = common.prospect_dir(args.slug)
    if not base.exists():
        print(f"No existe {base}", file=sys.stderr)
        return 2
    config = load_config()
    path = base / "derived" / "assessment.json"
    assessment = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    hint_map = hints(base, assessment)

    if args.hints:
        print(json.dumps(hint_map, ensure_ascii=False, indent=4))
        return 0
    if assessment is None:
        print(f"Falta {path}. Mira las pistas con --hints y escribe el archivo (formato en playbooks/web-renewal.md).",
              file=sys.stderr)
        return 2
    problems = validate(assessment, base, config, hint_map)
    if problems:
        for p in problems:
            print(f"ERROR  {p}")
        print("RESULTADO: FALLA")
        return 1
    result = compute(assessment, config)
    (base / "derived" / "renewal.json").write_text(json.dumps(result, indent=4, ensure_ascii=False) + "\n", "utf-8")
    meta = common.load_meta(args.slug)
    meta["renewal_score"], meta["renewal"] = result["renewal_score"], result["verdict"]
    common.save_meta(args.slug, meta)
    common.upsert_pipeline(args.slug, renewal_score=result["renewal_score"], renewal=result["verdict"])
    print(json.dumps({"renewal_score": result["renewal_score"], "verdict": result["verdict"],
                      "forced_by": result["forced_by"],
                      "top": [f"{d['dimension']}={d['score']}" for d in result["dimensions"][:4]]}, ensure_ascii=False))
    print("RESULTADO: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
