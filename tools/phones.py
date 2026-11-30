#!/usr/bin/env python3
"""Teléfonos de las fichas: formato, móvil o fijo, y enlace para abrir WhatsApp.

El WhatsApp de primer contacto solo se propone a móviles: un fijo (8xx/9xx en España) casi nunca
tiene WhatsApp. El número sale de la ficha de Google del negocio y nunca se adivina.

    uv run python tools/phones.py "+34 612 34 56 78"     ->  +34612345678 móvil
"""
from __future__ import annotations

import re
import sys
from urllib.parse import quote

# Prefijo de país -> cómo empiezan sus móviles (número nacional, sin el 0 de marcación).
# España y los países de donde vienen más negocios y clientes de Ibiza; el resto es «desconocido».
MOBILE_PREFIXES: dict[str, tuple[str, ...]] = {
    "34": ("6", "7"),             # España (6xx y 71-74)
    "44": ("7",),                 # Reino Unido
    "31": ("6",),                 # Países Bajos
    "39": ("3",),                 # Italia
    "33": ("6", "7"),             # Francia
    "49": ("15", "16", "17"),     # Alemania
    "32": ("4",),                 # Bélgica
    "351": ("9",),                # Portugal
    "353": ("8",),                # Irlanda
    "41": ("7",),                 # Suiza
    "43": ("6",),                 # Austria
}
MOBILE, LANDLINE, UNKNOWN = "móvil", "fijo", ""


def normalize(raw: str | None) -> str:
    """'+34 612 34 56 78', '0034612345678' o '612345678' -> '+34612345678'. Vacío si no es un número."""
    text = (raw or "").strip()
    if not text:
        return ""
    digits = re.sub(r"\D", "", text)
    if text.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif len(digits) == 9 and digits[0] in "6789":
        digits = "34" + digits  # número español escrito sin prefijo
    elif not (len(digits) == 11 and digits.startswith("34")):
        return ""
    # «+44 (0)7700...»: el 0 de marcación nacional sobra tras el prefijo (salvo en Italia).
    country, national = split(digits)
    if country and country != "39" and digits[len(country):].startswith("0"):
        digits = country + national
    return f"+{digits}" if 8 <= len(digits) <= 15 else ""


def split(number: str) -> tuple[str, str]:
    """('34', '612345678') de un número normalizado. País vacío si no está en la tabla."""
    digits = number.lstrip("+")
    for country in sorted(MOBILE_PREFIXES, key=len, reverse=True):
        if digits.startswith(country):
            national = digits[len(country):]
            if country in ("39",):  # Italia conserva el 0 de los fijos: 39 0x... es fijo
                return country, national
            return country, national.lstrip("0")
    return "", digits


def kind(raw: str | None) -> str:
    """'móvil', 'fijo' o '' (no se sabe: país fuera de la tabla o número raro)."""
    number = normalize(raw)
    if not number:
        return UNKNOWN
    country, national = split(number)
    if not country:
        return UNKNOWN
    if country == "34" and len(national) != 9:
        return UNKNOWN
    return MOBILE if national.startswith(MOBILE_PREFIXES[country]) else LANDLINE


def is_mobile(raw: str | None) -> bool:
    return kind(raw) == MOBILE


def pretty(raw: str | None) -> str:
    """'+34 612 345 678' para leerlo de un vistazo. Otros países: '+44 7700900123'."""
    number = normalize(raw)
    if not number:
        return (raw or "").strip()
    country, national = split(number)
    if country == "34" and len(national) == 9:
        return f"+34 {national[:3]} {national[3:6]} {national[6:]}"
    if country:
        return f"+{country} {national}"
    return number


def wa_link(raw: str | None, text: str = "") -> str:
    """Enlace que abre un chat de WhatsApp con ese número y el texto escrito (no lo envía)."""
    number = normalize(raw)
    if not number:
        return ""
    link = f"https://wa.me/{number.lstrip('+')}"
    return f"{link}?text={quote(text, safe='')}" if text.strip() else link


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print(__doc__.strip())
        return 2
    for raw in args:
        number = normalize(raw)
        print(f"{raw!r}: {number or 'no parece un número'}" + (f" {kind(number) or 'desconocido'}" if number else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
