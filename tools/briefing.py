"""Briefing de un negocio interesado: las preguntas (config/briefing.yaml) y cómo van sus respuestas.

Las respuestas se guardan en la base de la bandeja (tabla `briefings` de crm.py), una fila por negocio:

    answers  {clave de pregunta: {"choice": opción elegida, "text": respuesta libre y notas}}
    notes    notas generales

La ficha lo enseña cuando la conversación está en OUTCOMES o ya hay algo apuntado. Nada de esto se
envía: las preguntas pendientes salen como texto para que Pablo las pregunte o las pegue él.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import yaml

import common

PHASES = {"boceto": "Antes del boceto", "proyecto": "Antes de presupuestar"}
# Para qué sirven las preguntas de cada fase, al principio del texto de pendientes.
PHASE_INTROS = {"boceto": "Para preparar el boceto me vendría bien saber:",
                "proyecto": "Para preparar el presupuesto y empezar, me falta saber:"}
# Estados de la conversación (crm.OUTCOMES) en los que la ficha enseña el briefing.
OUTCOMES = ("interesado", "boceto", "ganado")
MAX_TEXT = 4000
MAX_NOTES = 20000


class BriefingError(ValueError):
    """config/briefing.yaml está mal: la ficha lo dice en vez de enseñar un briefing a medias."""


def _line(value) -> str:
    return " ".join(str(value or "").split())


def _block(value: str, limit: int) -> str:
    """Texto de un cuadro: conserva los saltos de línea y quita los espacios de los extremos."""
    return str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:limit]


def load(path: Path | None = None) -> list[dict]:
    """Secciones con sus preguntas, normalizadas: cada pregunta con su fase y opciones {label, extra, warn}."""
    path = path or common.config_file("briefing.yaml")
    if not path.is_file():
        return []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise BriefingError(f"{path.name} no se puede leer: {exc}") from exc
    sections, seen = [], set()
    for section in raw.get("sections") or []:
        phase = section.get("phase") if section.get("phase") in PHASES else "boceto"
        questions = []
        for item in section.get("questions") or []:
            key = _line(item.get("key"))
            if not key or not _line(item.get("ask")):
                raise BriefingError(f"{path.name}: cada pregunta necesita «key» y «ask».")
            if key in seen:
                raise BriefingError(f"{path.name}: la clave «{key}» está repetida.")
            seen.add(key)
            options = [{"label": _line(o.get("label")), "extra": _line(o.get("extra")), "warn": _line(o.get("warn"))}
                       for o in item.get("options") or [] if isinstance(o, Mapping) and _line(o.get("label"))]
            questions.append({"key": key, "label": _line(item.get("label")) or key, "ask": _line(item.get("ask")),
                              "why": _line(item.get("why")),
                              "phase": item.get("phase") if item.get("phase") in PHASES else phase,
                              "options": options})
        if questions:
            sections.append({"key": _line(section.get("key")), "title": _line(section.get("title")) or "Preguntas",
                             "questions": questions})
    return sections


def questions(sections: list[dict]) -> list[dict]:
    return [q for section in sections for q in section["questions"]]


def clean(sections: list[dict], form: Mapping, before: Mapping | None = None) -> dict:
    """Respuestas del formulario de la ficha (c_<clave> la opción, t_<clave> el texto). Solo valen las
    opciones de cada pregunta o la que ya estaba guardada (por si se cambió su texto en el YAML), y se
    conservan las respuestas de preguntas que ya no están en el archivo."""
    before = dict(before or {})
    known = {q["key"] for q in questions(sections)}
    answers = {key: value for key, value in before.items() if key not in known}
    for q in questions(sections):
        choice = _line(form.get(f"c_{q['key']}"))
        previous = (before.get(q["key"]) or {}).get("choice") or ""
        if choice not in [o["label"] for o in q["options"]] and choice != previous:
            choice = ""
        text = _block(form.get(f"t_{q['key']}", ""), MAX_TEXT)
        if choice or text:
            answers[q["key"]] = {"choice": choice, "text": text}
    return answers


def clean_notes(raw: str) -> str:
    return _block(raw, MAX_NOTES)


def state(sections: list[dict], saved: Mapping, name: str = "") -> dict:
    """Lo que enseña la ficha: las fases con sus secciones y preguntas (con lo guardado), cuántas van
    respondidas, los avisos y servicios aparte de lo elegido y los textos para copiar."""
    answers = saved.get("answers") or {}
    phases = []
    for phase, label in PHASES.items():
        groups = []
        for section in sections:
            items = []
            for q in section["questions"]:
                if q["phase"] != phase:
                    continue
                got = answers.get(q["key"]) or {}
                choice, text = got.get("choice") or "", got.get("text") or ""
                option = next((o for o in q["options"] if o["label"] == choice), None)
                items.append({**q, "choice": choice, "text": text, "option": option,
                              "stale": bool(choice) and option is None, "done": bool(choice or text)})
            if items:
                groups.append({"key": section["key"], "title": section["title"], "questions": items})
        total = sum(len(g["questions"]) for g in groups)
        if not total:
            continue
        pending = [q for g in groups for q in g["questions"] if not q["done"]]
        phases.append({"key": phase, "label": label, "groups": groups, "total": total,
                       "done": total - len(pending), "pending_text": pending_text(phase, pending)})
    asked = [q for p in phases for g in p["groups"] for q in g["questions"]]
    warns, extras = [], []
    for q in asked:
        option = q["option"] or {}
        if option.get("warn") and option["warn"] not in warns:
            warns.append(option["warn"])
        if option.get("extra") and option["extra"] not in extras:
            extras.append(option["extra"])
    view = {"phases": phases, "warns": warns, "extras": extras, "notes": saved.get("notes") or "",
            "updated_at": saved.get("updated_at"), "done": sum(p["done"] for p in phases),
            "total": sum(p["total"] for p in phases)}
    view["summary_text"] = summary_text(view, name)
    return view


def pending_text(phase: str, pending: list[dict]) -> str:
    """Las preguntas sin respuesta de una fase, numeradas y tal como se le preguntan al cliente."""
    if not pending:
        return ""
    lines = [PHASE_INTROS.get(phase, "Me falta saber:"), ""]
    lines += [f"{i}. {q['ask']}" for i, q in enumerate(pending, 1)]
    return "\n".join(lines)


def summary_text(view: dict, name: str = "") -> str:
    """Lo respondido, en texto, para una propuesta o para preparar el boceto."""
    lines = []
    for phase in view["phases"]:
        done = [q for g in phase["groups"] for q in g["questions"] if q["done"]]
        if not done:
            continue
        lines += ["", phase["label"].upper()]
        for q in done:
            answer = " ".join(part for part in (q["choice"] + ("." if q["choice"] and q["text"] else ""), q["text"]) if part)
            lines.append(f"- {q['label']}: " + answer.replace("\n", "\n  "))
    for title, items in (("OJO", view["warns"]), ("APARTE, A PRESUPUESTAR", view["extras"])):
        if items:
            lines += ["", title, *[f"- {item}" for item in items]]
    if view["notes"]:
        lines += ["", "NOTAS", view["notes"]]
    if not lines:
        return ""
    return "\n".join([f"Briefing{' de ' + name if name else ''}", *lines])


def progress(view: dict) -> str:
    """«3 de 11 antes del boceto, 0 de 20 antes de presupuestar»."""
    return ", ".join(f"{p['done']} de {p['total']} {p['label'][0].lower()}{p['label'][1:]}" for p in view["phases"])


def focus(view: dict, outcome: str) -> str:
    """La fase que se abre en la ficha: la del boceto hasta tenerla completa o hasta ganar el proyecto."""
    boceto = next((p for p in view["phases"] if p["key"] == "boceto"), None)
    if outcome == "ganado" or not boceto or boceto["done"] >= boceto["total"]:
        return "proyecto"
    return "boceto"
