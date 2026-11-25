#!/usr/bin/env python3
"""Comprueba que un borrador de email vende y no audita.

Lee el borrador de prospects/<slug>/outreach/ (el más reciente) o una ruta, y valida solo lo
que se enviaría (asuntos, cuerpo y WhatsApp), nunca las "Notas internas":

    - sin jerga técnica ni argumentos de seguridad
    - sin marcadores sin rellenar ([Apellidos], {{empresa}}) ni etiquetas [V: ...]
    - entre min_words y max_words palabras en el cuerpo (config/scoring.yaml)
    - exactamente una pregunta (una sola petición) y ningún enlace fuera de la firma
    - tres asuntos de máximo 8 palabras, sin emojis ni gritos
    - sin cifras inventadas (porcentajes, importes), sin insultos a la web, sin servilismo
    - firma y línea de baja presentes

    uv run python tools/lint_email.py <slug | ruta.md>
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

import common

JARGON = [
    r"\bseo\b", r"\bh[1-6]\b", r"\bmeta\b", r"schema", r"wordpress", r"\bplugins?\b", r"\bcms\b",
    r"jquery", r"responsive", r"\bhtml\b", r"\bcss\b", r"\bhttps?\b(?!://)", r"cach[eé]", r"backlinks?",
    r"indexa\w*", r"\bcontenidos?\b", r"\benlaces?\b", r"relleno", r"core web vitals", r"\bstack\b",
    r"framework", r"anal[ií]tica", r"conversi[oó]n", r"\bcta\b", r"landing", r"\bux\b", r"\bui\b",
    r"\bfrontend\b", r"\bbackend\b", r"servidor", r"hosting", r"dominio", r"\bsitemap\b",
    r"posicionamiento", r"\bkeywords?\b", r"\bmóvil first\b", r"\bapi\b",
]
SECURITY = [r"vulnerab", r"\bhack\w*", r"brecha", r"exploit", r"instalador", r"expuest\w*", r"inyecci", r"malware", r"seguridad"]
HARSH = [r"\bfea\b", r"\bfeo\b", r"chapuza", r"mal hecha", r"horrible", r"desastre", r"vergüenza", r"penosa", r"obsoleta"]
SERVILE = [r"perd[oó]n por", r"no quiero (?:robar|molestar)", r"\bestimad[oa]", r"espero que se encuentre", r"disculpad"]
INVENTED_FIGURES = re.compile(r"\d+\s?%|\d+\s?(?:€|euros)|[+\-]\s?\d+\s?%|x\d+\b", re.I)
WEAK_SUBJECTS = re.compile(r"mini-?informe|ideas para la web|auditor[ií]a|an[aá]lisis", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
PLACEHOLDER = re.compile(r"\[[^\]\n]{1,40}\]|\{\{[^}]*\}\}")
URL = re.compile(r"https?://\S+", re.I)
# Problemas que un email puede nombrar (ver playbooks/sales-angles.md). Si salen más de 3 se avisa.
PROBLEM_FAMILIES = {
    "antigua": r"hace años|antigu|anticuad|desfasad|de otra época",
    "orientarse": r"orientar|buscar d[oó]nde|cuesta encontrar|dif[ií]cil de (?:recorrer|usar|navegar)|no es intuitiv",
    "parte escondida": r"apenas se nota|no se (?:ve|nota|reconoce)|queda escondid|escondid|cuesta darse cuenta",
    "móvil": r"m[oó]vil",
    "contacto": r"bot[oó]n claro|no hay (?:un )?bot[oó]n|cómo reservar|d[oó]nde reservar",
    "google": r"en google",
    "idiomas": r"ingl[eé]s|alem[aá]n|idiomas?",
}


def _config() -> dict:
    return yaml.safe_load((common.CONFIG / "scoring.yaml").read_text(encoding="utf-8")).get("outreach", {})


def find_draft(target: str) -> Path | None:
    path = Path(target)
    if path.suffix == ".md" and path.exists():
        return path
    folder = common.prospect_dir(target) / "outreach"
    drafts = sorted(folder.glob("email-*.md")) if folder.exists() else []
    return drafts[-1] if drafts else None


def sections(text: str) -> dict[str, str]:
    """Trocea por '## ' y descarta todo lo que viene desde '## Notas internas' (o '---')."""
    out: dict[str, str] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip().lower()
            if current.startswith("notas internas") or current.startswith("respaldo") or current.startswith("cuándo"):
                current = None
                continue
            out[current] = ""
        elif line.strip() == "---":
            current = None
        elif current is not None:
            out[current] += line + "\n"
    return out


def _pick(secs: dict[str, str], prefix: str) -> str:
    return next((v for k, v in secs.items() if k.startswith(prefix)), "")


def body_parts(body: str) -> tuple[str, str]:
    """Devuelve (texto del mensaje, firma+baja). El mensaje va entre el saludo y el 'Un saludo'."""
    lines = body.strip().splitlines()
    start = next((i + 1 for i, l in enumerate(lines) if re.match(r"\s*(hola|buenas|buenos d)", l, re.I)), 0)
    end = next((i for i, l in enumerate(lines) if re.match(r"\s*(un saludo|saludos|un abrazo|gracias)\b", l, re.I)), len(lines))
    return "\n".join(lines[start:end]).strip(), "\n".join(lines[end:]).strip()


def _hits(patterns: list[str], text: str) -> list[str]:
    return sorted({m.group(0).lower() for p in patterns for m in re.finditer(p, text, re.I)})


def lint_text(text: str, cfg: dict) -> dict[str, list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    secs = sections(text)
    body_full = _pick(secs, "cuerpo")
    subjects_raw = _pick(secs, "asuntos")
    whatsapp = _pick(secs, "versión whatsapp") or _pick(secs, "version whatsapp")
    if not body_full.strip():
        return {"errors": ["No hay sección '## Cuerpo'"], "warnings": []}
    message, tail = body_parts(body_full)

    # --- cuerpo
    words = len(message.split())
    lo, hi = cfg.get("min_words", 60), cfg.get("max_words", 130)
    if words > hi:
        errors.append(f"Cuerpo de {words} palabras: máximo {hi}. Quita lo que no venda.")
    elif words < lo:
        errors.append(f"Cuerpo de {words} palabras: mínimo {lo}. Falta decir qué ven, qué pierden y qué ofreces.")
    for label, pats in (("Jerga técnica", JARGON), ("Argumento de seguridad", SECURITY),
                        ("Lenguaje duro con la web", HARSH), ("Tono servil o formal", SERVILE)):
        found = _hits(pats, message)
        if found:
            errors.append(f"{label} en el cuerpo: {', '.join(found)}")
    if PLACEHOLDER.search(message + "\n" + tail):
        errors.append("Quedan marcadores sin rellenar o etiquetas [V:...] en el texto que se envía: "
                      + ", ".join(sorted(set(PLACEHOLDER.findall(message + "\n" + tail)))[:4]))
    if INVENTED_FIGURES.search(message):
        errors.append("Cifras o porcentajes en el cuerpo: no se prometen resultados ni se citan datos sin respaldo")
    named = [name for name, rx in PROBLEM_FAMILIES.items() if re.search(rx, message, re.I)]
    if len(named) > 4:
        warnings.append("Parece que nombras muchos problemas (" + ", ".join(named) + "): quédate con los 3 que más duelen")
    questions = message.count("?")
    if questions == 0:
        errors.append("Falta la pregunta final con la oferta de entrada (una sola petición)")
    elif questions > 1:
        errors.append(f"{questions} preguntas: debe haber una sola petición")
    if URL.search(message):
        errors.append("Enlaces en el cuerpo: solo va el de la firma")
    if not re.search(r"\bbaja\b", tail, re.I):
        errors.append("Falta la línea de baja (LSSI) al final")
    if not re.search(r"impablo\.dev", tail, re.I):
        warnings.append("La firma no incluye https://impablo.dev")
    if len(re.findall(r"[¿?]", message)) and not message.strip().splitlines()[-1].strip().endswith(("?", "!", ".")):
        warnings.append("Revisa el final del último párrafo")

    # --- asuntos
    subjects = [re.sub(r"^\s*\d+[.)]\s*", "", l).strip() for l in subjects_raw.splitlines() if l.strip()]
    if len(subjects) != 3:
        errors.append(f"Debe haber 3 asuntos (hay {len(subjects)})")
    for s in subjects:
        if len(s.split()) > 8:
            errors.append(f"Asunto de más de 8 palabras: '{s}'")
        if EMOJI.search(s) or (len(s) > 6 and s.upper() == s):
            errors.append(f"Asunto con emojis o en mayúsculas: '{s}'")
        if WEAK_SUBJECTS.search(s):
            warnings.append(f"Asunto que suena a agencia: '{s}'")
        if _hits(JARGON + SECURITY, s):
            errors.append(f"Jerga o seguridad en un asunto: '{s}'")

    # --- whatsapp
    if whatsapp.strip() and not re.fullmatch(r"\s*\{\{.*\}\}\s*", whatsapp.strip()):
        n = len(whatsapp.split())
        if n > cfg.get("max_whatsapp_words", 65):
            errors.append(f"WhatsApp de {n} palabras: máximo {cfg.get('max_whatsapp_words', 65)}")
        found = _hits(JARGON + SECURITY + HARSH, whatsapp)
        if found:
            errors.append(f"Jerga o lenguaje duro en WhatsApp: {', '.join(found)}")
        if PLACEHOLDER.search(whatsapp):
            errors.append("Marcadores sin rellenar en WhatsApp")
    return {"errors": errors, "warnings": warnings, "words": [str(words)]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Lint de borradores de email de venta.")
    ap.add_argument("target", help="slug del prospecto o ruta a un .md")
    args = ap.parse_args(argv)
    draft = find_draft(args.target)
    if draft is None:
        print(f"No hay borrador para '{args.target}' (prospects/<slug>/outreach/email-*.md)", file=sys.stderr)
        return 2
    result = lint_text(draft.read_text(encoding="utf-8"), _config())
    print(f"Borrador: {draft}")
    if result.get("words"):
        print(f"Palabras del cuerpo: {result['words'][0]}")
    for w in result["warnings"]:
        print(f"AVISO  {w}")
    for e in result["errors"]:
        print(f"ERROR  {e}")
    print("RESULTADO: " + ("FALLA" if result["errors"] else "OK"))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
