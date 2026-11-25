#!/usr/bin/env python3
"""Comprobación mecánica de las evidencias de analysis.md.

Etiquetas que reconoce:
    [V: ruta]               afirmación vista; la ruta debe existir dentro del prospecto
    [V: ruta "cita"]        además, la cita debe aparecer en ese archivo (sin distinguir
                            mayúsculas ni espacios repetidos)
    [D]                     deducido
    [N/V]                   no verificable

Falla (código 1) si alguna ruta o cita no existe. Avisa de líneas con contenido sin etiquetar.

    uv run python tools/check_evidence.py <slug>
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import common

TAG_RX = re.compile(r'\[V:\s*([^\]"\s]+)(?:\s+"([^"]*)")?\s*\]')
ANY_TAG_RX = re.compile(r"\[(?:V:[^\]]*|D|N/V)\]")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def check(base: Path) -> dict:
    analysis = base / "analysis.md"
    if not analysis.exists():
        return {"error": f"No existe {analysis}"}
    text = analysis.read_text(encoding="utf-8")
    problems: list[str] = []
    counts = {"V": 0, "D": text.count("[D]"), "N/V": text.count("[N/V]")}
    base_resolved = base.resolve()

    for lineno, line in enumerate(text.splitlines(), start=1):
        for m in TAG_RX.finditer(line):
            counts["V"] += 1
            rel, quote = m.group(1), m.group(2)
            target = (base / rel).resolve()
            if base_resolved not in target.parents:
                problems.append(f"L{lineno}: la ruta '{rel}' sale de la carpeta del prospecto")
                continue
            if not target.is_file():
                problems.append(f"L{lineno}: no existe el archivo '{rel}'")
                continue
            if quote and _norm(quote) not in _norm(target.read_text(encoding="utf-8", errors="replace")):
                problems.append(f"L{lineno}: la cita \"{quote}\" no aparece en '{rel}'")

    # Avisos: viñetas o filas de tabla con contenido pero sin etiqueta (fuera de plantillas)
    untagged = []
    in_code = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not stripped:
            continue
        is_bullet = bool(re.match(r"^(?:[-*]|\d+\.)\s+\S", stripped))
        is_row = stripped.startswith("|") and not re.match(r"^\|[\s:|-]+\|$", stripped)
        is_header_row = is_row and ("Tecnología" in stripped and "Evidencia" in stripped)
        if (is_bullet or is_row) and not is_header_row and not ANY_TAG_RX.search(stripped):
            if not stripped.startswith(("- URL:", "- Slug:", "- Fecha:", "- Puntuación", "- Potencial", "- Dificultad")):
                untagged.append(f"L{lineno}: {stripped[:100]}")
    return {"counts": counts, "problems": problems, "untagged": untagged}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Comprueba las evidencias de analysis.md.")
    ap.add_argument("slug")
    args = ap.parse_args(argv)
    result = check(common.prospect_dir(args.slug))
    if "error" in result:
        print(result["error"], file=sys.stderr)
        return 2
    c = result["counts"]
    print(f"Etiquetas: {c['V']} [V], {c['D']} [D], {c['N/V']} [N/V]")
    for p in result["problems"]:
        print(f"ERROR  {p}")
    for u in result["untagged"][:15]:
        print(f"AVISO  sin etiqueta: {u}")
    if len(result["untagged"]) > 15:
        print(f"AVISO  ... y {len(result['untagged']) - 15} líneas más sin etiqueta")
    if result["problems"]:
        print("RESULTADO: FALLA")
        return 1
    print("RESULTADO: OK" + (" (con avisos)" if result["untagged"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
