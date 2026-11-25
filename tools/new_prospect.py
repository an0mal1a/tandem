#!/usr/bin/env python3
"""Crea (o reutiliza) la carpeta de un prospecto y lo registra en el pipeline.

Uso:
    uv run python tools/new_prospect.py "https://www.ejemplo.com" --name "Ejemplo SL"
    uv run python tools/new_prospect.py "Clínica Dental Sol" --url https://sol.example --gbp inbox/sol.txt

Imprime un JSON con el slug y la ruta. Es idempotente: si ya existe, no pisa nada.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

import common


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Crea la carpeta de un prospecto (idempotente).")
    ap.add_argument("target", help="URL/dominio o nombre de la empresa")
    ap.add_argument("--name", help="Nombre de la empresa")
    ap.add_argument("--url", help="URL de la web (si target es un nombre)")
    ap.add_argument("--gbp", help="Enlace a la ficha de Google, o ruta a un archivo con su texto pegado")
    ap.add_argument("--notes", default="", help="Notas libres")
    args = ap.parse_args(argv)

    url = args.url
    name = args.name
    if common.looks_like_url(args.target):
        url = url or args.target
    else:
        name = name or args.target
    url = common.normalize_url(url) if url else ""
    if not name:
        name = (urlparse(url).hostname or args.target) if url else args.target
        name = name.removeprefix("www.")

    slug = common.slugify(url or name)
    base = common.prospect_dir(slug)
    created = not (base / "meta.json").exists()
    for sub in ("raw", "derived", "outreach"):
        (base / sub).mkdir(parents=True, exist_ok=True)

    meta = common.load_meta(slug)
    meta.setdefault("slug", slug)
    meta.setdefault("created", common.now_iso())
    for key, value in (("name", name), ("url", url)):
        if value and not meta.get(key):
            meta[key] = value

    if args.gbp:
        gbp_path = Path(args.gbp)
        if gbp_path.is_file():
            shutil.copyfile(gbp_path, base / "raw" / "gbp.md")
            meta["gbp"] = "raw/gbp.md"
        else:
            meta["gbp"] = args.gbp
    common.save_meta(slug, meta)

    input_md = base / "input.md"
    if not input_md.exists():
        input_md.write_text(
            f"# Entrada\n\n- Nombre: {name}\n- URL: {url or '(sin web conocida)'}\n"
            f"- Ficha de Google: {meta.get('gbp', '(no indicada)')}\n"
            f"- Notas: {args.notes or '-'}\n- Alta: {meta['created']}\n",
            encoding="utf-8",
        )
    notes_md = base / "notes.md"
    if not notes_md.exists():
        notes_md.write_text(f"# Notas: {name}\n\nSeguimiento, respuestas y bajas.\n", encoding="utf-8")

    row_fields = {"name": name, "url": url, "notes": args.notes}
    if created:
        common.upsert_pipeline(slug, **row_fields)
    print(json.dumps({"slug": slug, "path": str(base), "created": created,
                      "name": meta.get("name", name), "url": meta.get("url", url)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
