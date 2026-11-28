"""Secuencia de primer contacto: formato del borrador, firma, pie legal y fechas.

El redactor (agente outreach-writer) deja prospects/<slug>/outreach/secuencia-AAAA-MM-DD.md:

    # Secuencia de contacto: Nombre

    Para: info@negocio.com
    Ángulo: ...
    Lector: ...

    ## Email 1 · día 0
    Asuntos:
    1. ...
    2. ...
    3. ...

    Cuerpo:
    Hola, equipo de ...:
    ...

    ## Email 2 · día 4
    Cuerpo:
    ...

    ## Email 3 · día 11 · cierre
    Cuerpo:
    ...

    ## WhatsApp (opcional)
    ...

    ---
    ## Notas internas (no se envían)

El cuerpo NO lleva firma ni línea de baja: las añade la herramienta al enviar
(config/outreach.yaml). También se leen los borradores antiguos (email-*.md, un solo email).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

import common

STEP_RX = re.compile(r"^##\s+Email\s+(\d+)\s*[·\-–|]\s*d[ií]a\s+(\d+)(.*)$", re.I)
HEADER_RX = re.compile(r"^(Para|Ángulo|Angulo|Lector|Canal)\s*:\s*(.+)$", re.I)
SIGNOFF_RX = re.compile(r"^\s*(un saludo|saludos|un abrazo|gracias|atentamente)\b", re.I)
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


@dataclass
class Step:
    number: int
    day: int
    body: str
    subjects: list[str] = field(default_factory=list)
    closing: bool = False


@dataclass
class Sequence:
    to: str = ""
    angle: str = ""
    reader: str = ""
    steps: list[Step] = field(default_factory=list)
    whatsapp: str = ""
    notes: str = ""
    legacy: bool = False


def load_outreach() -> dict:
    return yaml.safe_load((common.CONFIG / "outreach.yaml").read_text(encoding="utf-8")) or {}


def _public_part(text: str) -> tuple[str, str]:
    """Separa lo que se puede enviar de las notas internas (desde una línea '---')."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "---" or re.match(r"^##\s+(notas internas|respaldo)", line, re.I):
            return "\n".join(lines[:i]), "\n".join(lines[i:])
    return text, ""


def _strip_signoff(body: str) -> str:
    lines = body.strip().splitlines()
    for i, line in enumerate(lines):
        if SIGNOFF_RX.match(line):
            return "\n".join(lines[:i]).strip()
    return body.strip()


def _subjects(block: str) -> list[str]:
    return [re.sub(r"^\s*\d+[.)]\s*", "", line).strip() for line in block.splitlines()
            if re.match(r"^\s*\d+[.)]\s*\S", line)]


def parse(text: str) -> Sequence:
    public, notes = _public_part(text)
    has_steps = any(STEP_RX.match(line.strip()) for line in public.splitlines())
    if not has_steps and re.search(r"^##\s+Cuerpo", public, re.M | re.I):
        return parse_legacy(text)
    seq = Sequence(notes=notes)
    current: dict | None = None
    blocks: list[dict] = []
    section = None
    for raw in public.splitlines():
        line = raw.rstrip()
        step = STEP_RX.match(line.strip())
        if step:
            current = {"number": int(step.group(1)), "day": int(step.group(2)),
                       "closing": "cierre" in step.group(3).lower(), "subjects": "", "body": ""}
            blocks.append(current)
            section = None
            continue
        if line.startswith("## "):
            current = None
            section = "whatsapp" if "whatsapp" in line.lower() else None
            continue
        if current is None:
            if section == "whatsapp":
                seq.whatsapp += line + "\n"
            elif header := HEADER_RX.match(line.strip()):
                key, value = header.group(1).lower(), header.group(2).strip()
                if key == "para":
                    found = EMAIL_RX.search(value)
                    seq.to = found.group(0).lower() if found else ""
                elif key.startswith("ángulo") or key.startswith("angulo"):
                    seq.angle = value
                elif key == "lector":
                    seq.reader = value
            continue
        stripped = line.strip()
        if re.match(r"^asuntos?\s*:", stripped, re.I):
            section = "subjects"
            rest = stripped.split(":", 1)[1].strip()
            if rest:
                current["subjects"] += "1. " + rest + "\n"
            continue
        if re.match(r"^cuerpo\s*:", stripped, re.I):
            section = "body"
            rest = stripped.split(":", 1)[1].strip()
            if rest:
                current["body"] += rest + "\n"
            continue
        if section in ("subjects", "body"):
            current[section] += line + "\n"
    for block in blocks:
        seq.steps.append(Step(block["number"], block["day"], _strip_signoff(block["body"]),
                              _subjects(block["subjects"]), block["closing"]))
    seq.steps.sort(key=lambda s: s.number)
    seq.whatsapp = seq.whatsapp.strip()
    return seq


def parse_legacy(text: str) -> Sequence:
    """Borrador antiguo: '## Asuntos', '## Cuerpo' y la firma escrita a mano."""
    public, notes = _public_part(text)
    sections: dict[str, str] = {}
    current = None
    header = ""
    for line in public.splitlines():
        if line.startswith("## "):
            current = line[3:].strip().lower()
            sections[current] = ""
        elif current is not None:
            sections[current] += line + "\n"
        else:
            header += line + "\n"
    body = next((v for k, v in sections.items() if k.startswith("cuerpo")), "")
    subjects = _subjects(next((v for k, v in sections.items() if k.startswith("asunto")), ""))
    whatsapp = next((v for k, v in sections.items() if "whatsapp" in k), "")
    to = EMAIL_RX.search(next((l for l in header.splitlines() if l.lower().startswith("para:")), ""))
    angle = next((l.split(":", 1)[1].strip() for l in header.splitlines() if l.lower().startswith(("ángulo:", "angulo:"))), "")
    return Sequence(to=to.group(0).lower() if to else "", angle=angle,
                    steps=[Step(1, 0, _strip_signoff(body), subjects)] if body.strip() else [],
                    whatsapp=whatsapp.strip(), notes=notes, legacy=True)


def latest_draft(slug: str) -> Path | None:
    folder = common.prospect_dir(slug) / "outreach"
    if not folder.is_dir():
        return None
    sequences = sorted(folder.glob("secuencia-*.md"))
    if sequences:
        return sequences[-1]
    emails = sorted(folder.glob("email-*.md"))
    return emails[-1] if emails else None


def compose(body: str, step: int, cfg: dict, source: str = "vuestra web") -> str:
    """Cuerpo + despedida + firma + pie legal (procedencia y baja)."""
    sender = cfg.get("sender") or {}
    signature = (sender.get("signature") if step == 1 else sender.get("short_signature")) or sender.get("name", "")
    footer = (sender.get("footer") or "").format(source=source or "vuestra web")
    parts = [body.strip(), "Un saludo,\n" + signature.strip()]
    if footer:
        parts.append(footer.strip())
    return "\n\n".join(parts) + "\n"


def next_send_day(start: date, weekdays: list[int] | None) -> date:
    weekdays = weekdays or [0, 1, 2, 3, 4]
    day = start
    for _ in range(8):
        if day.weekday() in weekdays:
            return day
        day += timedelta(days=1)
    return start


def due_date(sent: date | datetime, offset_days: int, weekdays: list[int] | None = None) -> date:
    base = sent.date() if isinstance(sent, datetime) else sent
    return next_send_day(base + timedelta(days=offset_days), weekdays)
