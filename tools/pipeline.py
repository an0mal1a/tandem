#!/usr/bin/env python3
"""Gestiona pipeline/index.csv.

    uv run python tools/pipeline.py list [--status contacted]
    uv run python tools/pipeline.py show <slug>
    uv run python tools/pipeline.py set <slug> status=triaged potential=medio
    uv run python tools/pipeline.py due [--days 7]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta

import common


def cmd_list(args) -> int:
    rows = common.read_pipeline()
    if args.status:
        rows = [r for r in rows if r["status"] == args.status]
    if not rows:
        print("(pipeline vacío)")
        return 0
    cols = ["slug", "status", "potential", "renewal", "renewal_score", "opportunity_score", "seo_difficulty", "last_contact"]
    widths = {c: max(len(c), *(len(r[c]) for r in rows)) for c in cols}
    print("  ".join(c.ljust(widths[c]) for c in cols))
    for r in rows:
        print("  ".join(r[c].ljust(widths[c]) for c in cols))
    return 0


def cmd_show(args) -> int:
    row = next((r for r in common.read_pipeline() if r["slug"] == args.slug), None)
    if not row:
        print(f"No existe '{args.slug}' en el pipeline", file=sys.stderr)
        return 1
    print(json.dumps(row, ensure_ascii=False, indent=4))
    return 0


def cmd_set(args) -> int:
    fields = {}
    for pair in args.pairs:
        if "=" not in pair:
            print(f"Formato inválido '{pair}': usa campo=valor", file=sys.stderr)
            return 2
        key, value = pair.split("=", 1)
        fields[key.strip()] = value.strip()
    try:
        row = common.upsert_pipeline(args.slug, **fields)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(row, ensure_ascii=False))
    return 0


def cmd_due(args) -> int:
    limit = date.today() - timedelta(days=args.days)
    due = []
    for r in common.read_pipeline():
        if r["status"] != "contacted" or not r["last_contact"]:
            continue
        try:
            last = date.fromisoformat(r["last_contact"])
        except ValueError:
            continue
        if last <= limit:
            due.append((r["slug"], r["last_contact"], (date.today() - last).days))
    if not due:
        print("(sin seguimientos vencidos)")
        return 0
    for slug, last, days in sorted(due, key=lambda x: x[1]):
        print(f"{slug}\tcontactado {last}\t({days} días sin respuesta)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--status")
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser("show")
    p.add_argument("slug")
    p.set_defaults(fn=cmd_show)
    p = sub.add_parser("set")
    p.add_argument("slug")
    p.add_argument("pairs", nargs="+")
    p.set_defaults(fn=cmd_set)
    p = sub.add_parser("due")
    p.add_argument("--days", type=int, default=7)
    p.set_defaults(fn=cmd_due)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
