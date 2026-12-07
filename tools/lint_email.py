#!/usr/bin/env python3
"""Comprueba una secuencia de emails antes de enviarla.

Lee prospects/<slug>/outreach/secuencia-*.md (o el email-*.md antiguo, o una ruta) y valida
solo lo que se envía: asuntos, cuerpos y WhatsApp. Las notas internas (desde '---') no se
evalúan, salvo para exigir que los hechos citados tengan evidencia [V: ...].

Bloquean el envío desde la bandeja (lo que puede ofender o meter en un lío):
    - juicios sobre la web o el negocio que pueden ofender (anticuada, fea, chapuza...)
    - argumentos de seguridad o legales (van por /disclose, nunca como venta)
    - marcadores sin rellenar o etiquetas [V: ...] en el texto
    - enlaces en el primer email

Errores (se ven en rojo; corrígelos salvo que tengas un buen motivo):
    - reproches e imperativos (deberíais, perdéis clientes, nadie...), comparaciones con la
      competencia, cifras inventadas, jerga técnica, frases de IA o de plantilla
    - longitud fuera de config/outreach.yaml, más de una pregunta, asuntos largos o vendedores

El WhatsApp (sección «## WhatsApp», o el único mensaje de un borrador con «Canal: whatsapp») pasa
las mismas reglas, más corto (words.whatsapp) y con exactamente una pregunta cerrada.

El objetivo («Objetivo:» en la cabecera, ver «objectives» en config/outreach.yaml) puede cambiar
las longitudes y permitir que Pablo se presente al empezar (venta directa). Lo que ofende o habla
de seguridad bloquea igual con cualquier objetivo.

    uv run python tools/lint_email.py <slug | ruta.md>
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import common
import sequence

OFFENSIVE = [
    r"anticuad[ao]s?", r"\bviej[ao]s?\b", r"\bfe[ao]s?\b", r"obsolet[ao]s?", r"desfasad[ao]s?", r"de hace (?:unos )?años",
    r"se ve antigu[ao]", r"\bantigu[ao]\b", r"chapuza", r"desastre", r"horrible", r"penos[ao]", r"\bcutre", r"lamentable",
    r"vergüenza", r"vergonzos[ao]", r"mal hech[ao]", r"no funciona", r"\brot[ao]s?\b", r"da pena", r"deja mucho que desear",
    r"p[ée]sim[ao]", r"nefast[ao]", r"amateur", r"poco profesional", r"descuidad[ao]", r"abandonad[ao]", r"\bmala\b",
    r"\bmalo\b", r"un error grave", r"errores graves",
]
REPROACH = [
    r"deber[ií]ais", r"deber[ií]as", r"\bdeb[eé]is\b", r"ten[eé]is que", r"tienes que", r"\bhay que\b", r"necesit[aá]is",
    r"os falta\b", r"est[aá]is perdiendo", r"\bperd[eé]is\b", r"perdiendo clientes", r"\bnadie\b", r"ning[uú]n cliente",
    r"\bse van?\b a la competencia", r"os est[aá] costando",
]
COMPETITION = [r"competencia", r"competidor", r"vuestros vecinos", r"otros (?:restaurantes|hoteles|negocios) (?:de la zona|de ibiza) (?:tienen|ya)"]
SECURITY = [
    r"vulnerab", r"\bhack\w*", r"brecha", r"exploit", r"instalador", r"expuest[ao]s?", r"inyecci", r"malware", r"seguridad",
    r"\bcookies?\b", r"\brgpd\b", r"\bgdpr\b", r"protecci[oó]n de datos", r"aviso legal", r"\blssi\b", r"multa", r"sanci[oó]n",
    r"certificado", r"\bssl\b", r"no es segur[ao]",
]
JARGON = [
    r"\bseo\b", r"\bh[1-6]\b", r"\bmeta\b", r"schema", r"wordpress", r"\bplugins?\b", r"\bcms\b", r"jquery", r"responsive",
    r"\bhtml\b", r"\bcss\b", r"cach[eé]", r"backlinks?", r"indexa\w*", r"core web vitals", r"\bstack\b", r"framework",
    r"anal[ií]tica", r"conversi[oó]n", r"\bcta\b", r"landing", r"\bux\b", r"\bui\b", r"frontend", r"backend", r"servidor",
    r"hosting", r"\bsitemap\b", r"posicionamiento", r"keywords?", r"mobile first", r"\bapi\b", r"tr[aá]fico", r"\brebote\b",
    r"usabilidad", r"lighthouse", r"pagespeed", r"\bdominio\b", r"plantilla de wix",
]
AI_TELLS = [
    r"—", r"espero que (?:este|estéis|estés|se encuentre|os encontréis)", r"me llamo", r"mi nombre es", r"te escribo porque",
    r"os escribo porque", r"quer[ií]a comentar", r"al siguiente nivel", r"potenciar", r"impulsar vuestro", r"soluci[oó]n integral",
    r"sinergia", r"aprovechar al m[aá]ximo", r"no es (?:solo )?\w+(?: \w+)?, es\b", r"\bsin m[aá]s\b", r"en resumen",
    r"hoy en d[ií]a", r"en la era digital", r"mundo digital", r"presencia (?:digital|online)", r"perd[oó]n por",
    r"no quiero (?:robar|molestar)", r"\bestimad[oa]s?\b", r"disculpad la molestia", r"de calidad\b", r"a medida de vuestras necesidades",
]
INVENTED_FIGURES = re.compile(r"\d+\s?%|\d+\s?(?:€|euros)|[+\-]\s?\d+\s?%|\bx\d+\b|\bel doble\b|\bel triple\b", re.I)
SALESY_SUBJECT = re.compile(r"informe|auditor[ií]a|an[aá]lisis|propuesta|oferta|presupuesto|gratis|urgente|oportunidad|descuento|mejora tu|mejorar vuestra", re.I)
FAKE_THREAD = re.compile(r"^\s*(re|fwd?|rv)\s*:", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
PLACEHOLDER = re.compile(r"\[[^\]\n]{1,60}\]|\{\{[^}]*\}\}|<[A-ZÁÉÍÓÚ][^>]{0,40}>")
URL = re.compile(r"https?://\S+|www\.\S+|\b[a-z0-9-]+\.(?:com|es|dev|net|org)\b(?:/\S*)?", re.I)
OPENS_WITH_SELF = re.compile(r"^\s*(?:hola[^\n]*\n+)?\s*(soy pablo|me llamo|mi nombre)", re.I)
# Primera frase de un mensaje directo que habla de quien escribe o de lo que vende (es lo que se ve
# en la vista previa de «Solicitudes de mensajes»).
OPENS_WITH_PITCH = re.compile(r"^\s*¡?(?:(?:hola|buenas)[^\n\w]*)?[^\n.?!]{0,25}?\b(soy pablo|me llamo|mi nombre|os escribo para|"
                              r"te escribo para|quer[ií]a ofrecer|ofrezco|hago webs|me dedico|somos una?\b)", re.I)
# Problemas que un email puede nombrar (ver playbooks/sales-angles.md). Si salen demasiados, se avisa.
PROBLEM_FAMILIES = {
    "antigua": r"hace años|antigu|anticuad|desfasad|de otra época",
    "orientarse": r"orientar|buscar d[oó]nde|cuesta encontrar|dif[ií]cil de (?:recorrer|usar|navegar)|no es intuitiv",
    "parte escondida": r"apenas se nota|no se (?:ve|nota|reconoce)|queda escondid|escondid|cuesta darse cuenta",
    "móvil": r"m[oó]vil",
    "contacto": r"bot[oó]n claro|no hay (?:un )?bot[oó]n|cómo reservar|d[oó]nde reservar",
    "google": r"en google",
    "idiomas": r"ingl[eé]s|alem[aá]n|idiomas?",
}
HASHTAG = re.compile(r"(?<![\w&])#\w+")
MANUAL_LABELS = {"whatsapp": "WhatsApp", "social": "mensaje por redes"}


def find_draft(target: str) -> Path | None:
    path = Path(target)
    if path.suffix == ".md" and path.exists():
        return path
    return sequence.latest_draft(target)


def _hits(patterns: list[str], text: str) -> list[str]:
    return sorted({m.group(0).lower() for p in patterns for m in re.finditer(p, text, re.I)})


def _words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def _range(cfg: dict, key: str, default: tuple[int, int]) -> tuple[int, int]:
    value = (cfg.get("words") or {}).get(key) or default
    return int(value[0]), int(value[1])


def lint_step(body: str, subjects: list[str], step: int, closing: bool, cfg: dict,
              require_options: bool = True, intro: bool = False) -> dict[str, list[str]]:
    """Un email de la secuencia (sin firma ni pie). Devuelve errors, warnings y hard (⊆ errors).

    En el borrador se piden tres asuntos; al enviar solo se mira el elegido (require_options=False).
    `intro`: el objetivo deja que Pablo se presente al empezar (venta directa)."""
    errors: list[str] = []
    warnings: list[str] = []
    hard: list[str] = []

    def fail(message: str, blocking: bool = False) -> None:
        errors.append(message)
        if blocking:
            hard.append(message)

    if not body.strip():
        fail("El cuerpo está vacío.", True)
        return {"errors": errors, "warnings": warnings, "hard": hard}
    found = _hits(OFFENSIVE, body)
    if found:
        fail(f"Puede ofender: {', '.join(found)}. Describe lo que ve su cliente, sin juzgar la web.", True)
    found = _hits(SECURITY, body)
    if found:
        fail(f"Habla de seguridad o de temas legales ({', '.join(found)}): eso va por /disclose, nunca en la venta.", True)
    marks = sorted(set(PLACEHOLDER.findall(body)))
    if marks:
        fail(f"Quedan marcadores o etiquetas sin rellenar: {', '.join(marks[:4])}.", True)
    if URL.search(body):
        fail("Hay enlaces en el cuerpo. El primer email va sin enlaces (la web sale en la firma).", step == 1)
    found = _hits(REPROACH, body)
    if found:
        fail(f"Suena a reproche o a afirmación que no puedes probar: {', '.join(found)}.")
    found = _hits(COMPETITION, body)
    if found:
        fail(f"Compara con la competencia ({', '.join(found)}): al dueño le escuece y no lo puedes probar bien.")
    if INVENTED_FIGURES.search(body):
        fail("Cifras de porcentajes, dinero o multiplicadores: no se pueden probar en un primer contacto.")
    found = _hits(JARGON, body)
    if found:
        fail(f"Jerga técnica: {', '.join(found)}. Dilo como lo notaría su cliente.")
    found = _hits(AI_TELLS, body)
    if found:
        fail(f"Frases de plantilla o de IA: {', '.join(found)}.")
    named = [name for name, rx in PROBLEM_FAMILIES.items() if re.search(rx, body, re.I)]
    if step == 1 and len(named) > 4:
        warnings.append("Parece que nombras muchos problemas (" + ", ".join(named) + "): quédate con los 3 que más duelen.")
    if re.search(r"contestad «?baja|responde[dm]?e? «?\"?baja", body, re.I):
        warnings.append("La línea de baja la añade la herramienta al enviar: quítala del cuerpo.")
    if OPENS_WITH_SELF.search(body) and not intro:
        warnings.append("Empieza hablando de ti. Abre con lo que has visto de su negocio.")
    if not re.match(r"\s*(hola|buenas|buenos d[ií]as)", body, re.I):
        warnings.append("No empieza con un saludo («Hola, ...»).")

    lo, hi = _range(cfg, "first" if step == 1 else "followup", (40, 95) if step == 1 else (18, 75))
    count = _words(body)
    if count > hi:
        fail(f"Email {step}: {count} palabras, máximo {hi}. Quita lo que no ayude a que contesten.")
    elif count < lo:
        fail(f"Email {step}: {count} palabras, mínimo {lo}.")
    questions = body.count("?")
    if step == 1 and questions != 1:
        fail(f"El primer email debe tener exactamente una pregunta (tiene {questions}): la petición.")
    elif step > 1 and questions > 1:
        fail(f"Email {step}: {questions} preguntas. Una como mucho.")
    if closing and not re.search(r"\b(último|última|ultimo|ultima|no vuelvo|no os escribo|lo dejo|cierro)\b", body, re.I):
        warnings.append("El email de cierre no dice que es el último. Dilo y cúmplelo.")

    if step == 1:
        if require_options and len(subjects) < 2:
            fail("Faltan asuntos: pon tres opciones en el email 1.")
        if not subjects:
            fail("Falta el asunto.", True)
        for subject in subjects:
            n = len(subject.split())
            if n == 0 or n > 5:
                fail(f"Asunto «{subject}»: {n} palabras. Entre 1 y 5, como un email entre conocidos.")
            if FAKE_THREAD.match(subject):
                fail(f"Asunto «{subject}»: nada de Re:/Fwd: falsos.", True)
            if EMOJI.search(subject) or "!" in subject or re.search(r"\b[A-ZÁÉÍÓÚÑ]{4,}\b", subject):
                fail(f"Asunto «{subject}»: sin emojis, exclamaciones ni mayúsculas.")
            if SALESY_SUBJECT.search(subject):
                fail(f"Asunto «{subject}»: suena a venta o a informe. Mejor algo concreto de su negocio.")
            for found in _hits(OFFENSIVE + SECURITY, subject):
                fail(f"Asunto «{subject}»: «{found}» no puede ir en un asunto.", True)
    return {"errors": errors, "warnings": warnings, "hard": hard}


def lint_free(body: str, subject: str, cold: bool) -> dict[str, list[str]]:
    """Mensaje libre de la bandeja (fuera de la secuencia). Sin límites de palabras ni de preguntas.

    A quien nunca ha contestado (`cold`) le aplican las reglas del primer contacto que bloquean:
    nada que ofenda, nada de seguridad o temas legales. Si ya hay conversación, solo se avisa."""
    hard: list[str] = []
    warnings: list[str] = []
    if not body.strip():
        hard.append("El mensaje está vacío.")
    marks = sorted(set(PLACEHOLDER.findall(body)))
    if marks:
        hard.append(f"Quedan marcadores sin rellenar: {', '.join(marks[:4])}.")
    text = f"{subject}\n{body}"
    found = _hits(OFFENSIVE, text)
    if found:
        message = f"Puede ofender: {', '.join(found)}. Describe lo que ve su cliente, sin juzgar."
        (hard if cold else warnings).append(message)
    found = _hits(SECURITY, text)
    if found:
        message = f"Habla de seguridad o de temas legales ({', '.join(found)}): eso va por /disclose, nunca en la venta."
        (hard if cold else warnings).append(message)
    if cold:
        found = _hits(REPROACH + COMPETITION, body)
        if found:
            warnings.append(f"Suena a reproche o a comparación: {', '.join(found)}.")
        if INVENTED_FIGURES.search(body):
            warnings.append("Cifras de porcentajes o dinero: en frío no se pueden probar.")
        if FAKE_THREAD.match(subject or "") and not subject.lower().startswith("re:"):
            warnings.append("Asunto con Fwd:/Rv: falso.")
    return {"hard": hard, "warnings": warnings}


def lint_whatsapp(text: str, cfg: dict, first: bool = True, intro: bool = False) -> dict[str, list[str]]:
    """Un WhatsApp de primer contacto (sin la línea final que añade la bandeja).

    Mismas reglas que el email 1, pero más corto y con exactamente una pregunta, de sí o no. Como
    no hay firma, avisa si no dice quién escribe. Devuelve errors, warnings y hard (⊆ errors)."""
    return lint_chat(text, cfg, "whatsapp", first, intro)


def lint_social(text: str, cfg: dict, first: bool = True, intro: bool = False) -> dict[str, list[str]]:
    """Un mensaje directo por Instagram o Facebook (sin la línea final que añade la bandeja).

    Como el WhatsApp, pero la primera frase es lo único que se ve en «Solicitudes de mensajes»:
    tiene que hablar de ellos, no de ti (salvo con un objetivo con intro). Sin hashtags. No hace
    falta decir quién escribe: lo dice tu perfil."""
    return lint_chat(text, cfg, "social", first, intro)


def lint_chat(text: str, cfg: dict, channel: str, first: bool = True, intro: bool = False) -> dict[str, list[str]]:
    social_dm = channel == "social"
    errors: list[str] = []
    warnings: list[str] = []
    hard: list[str] = []

    def fail(message: str, blocking: bool = False) -> None:
        errors.append(message)
        if blocking:
            hard.append(message)

    if not text.strip():
        fail("El mensaje está vacío.", True)
        return {"errors": errors, "warnings": warnings, "hard": hard}
    found = _hits(OFFENSIVE, text)
    if found:
        fail(f"Puede ofender: {', '.join(found)}. Describe lo que ve su cliente, sin juzgar.", True)
    found = _hits(SECURITY, text)
    if found:
        fail(f"Habla de seguridad o de temas legales ({', '.join(found)}): eso va por /disclose, nunca en la venta.", True)
    marks = sorted(set(PLACEHOLDER.findall(text)))
    if marks:
        fail(f"Quedan marcadores sin rellenar: {', '.join(marks[:4])}.", True)
    if URL.search(text):
        fail("Sin enlaces en el primer mensaje: de un desconocido, un enlace parece spam."
             if social_dm else "Sin enlaces en el primer WhatsApp: parece spam y WhatsApp lo marca.", first)
    found = _hits(REPROACH, text)
    if found:
        fail(f"Suena a reproche o a afirmación que no puedes probar: {', '.join(found)}.")
    found = _hits(COMPETITION, text)
    if found:
        fail(f"Compara con la competencia ({', '.join(found)}).")
    if INVENTED_FIGURES.search(text):
        fail("Cifras de porcentajes, dinero o multiplicadores: no se pueden probar en un primer contacto.")
    found = _hits(JARGON, text)
    if found:
        fail(f"Jerga técnica: {', '.join(found)}. Dilo como lo notaría su cliente.")
    found = _hits(AI_TELLS, text)
    if found:
        fail(f"Frases de plantilla o de IA: {', '.join(found)}.")
    lo, hi = _range(cfg, channel, (12, 45) if social_dm else (15, 50))
    count = _words(text)
    if count > hi:
        fail(f"{count} palabras, máximo {hi}: " + ("un mensaje directo se lee en la vista previa."
                                                     if social_dm else "un WhatsApp se lee de un vistazo."))
    elif count < lo:
        fail(f"{count} palabras, mínimo {lo}.")
    questions = text.count("?")
    if first and questions != 1:
        fail(f"Tiene que acabar en una sola pregunta cerrada, de sí o no (tiene {questions}).")
    elif questions > 1:
        fail(f"{questions} preguntas. Una como mucho.")
    if len(EMOJI.findall(text)) > 1:
        warnings.append("Más de un emoji: con uno basta, o ninguno.")
    if re.search(r"\bbaja\b|no (?:os )?vuelvo a escribir", text, re.I):
        warnings.append("La línea de «no vuelvo a escribir» la añade la bandeja: quítala del mensaje.")
    name = str((cfg.get("sender") or {}).get("name") or "").split(" ")[0]
    if not social_dm and first and name and not re.search(rf"\b{re.escape(name)}\b", text, re.I):
        warnings.append(f"No dice quién escribe («soy {name}»): en WhatsApp no hay firma.")
    if social_dm:
        if HASHTAG.search(text):
            fail("Sin hashtags: es un mensaje a una persona, no una publicación.")
        if first and not intro and OPENS_WITH_PITCH.search(text):
            warnings.append("La primera frase habla de ti o de lo que vendes, y es lo único que se ve antes de "
                            "abrir la solicitud. Empieza por algo suyo.")
    if not re.match(r"\s*¡?(hola|buenas|buenos d[ií]as)", text, re.I):
        warnings.append("No empieza con un saludo («Hola, ...»).")
    return {"errors": errors, "warnings": warnings, "hard": hard}


def lint_text(text: str, cfg: dict | None = None) -> dict[str, list[str]]:
    cfg = cfg if cfg is not None else sequence.load_outreach()
    seq = sequence.parse(text)
    errors: list[str] = []
    warnings: list[str] = []
    hard: list[str] = []
    key, goal = sequence.objective(cfg, seq.objective)
    if seq.objective and key != seq.objective.strip().lower() and seq.objective.strip().lower() != str(goal.get("label") or "").lower():
        warnings.append(f"Objetivo «{seq.objective}» desconocido: se revisa como «{goal.get('label') or key}».")
    intro = bool(goal.get("intro"))
    cfg = sequence.with_objective(cfg, key)
    if not seq.steps and not seq.whatsapp and not seq.social:
        return {"errors": ["No hay ningún «## Email 1 · día 0» con «Cuerpo:», ni «## WhatsApp», ni "
                           "«## Mensaje por redes»."], "warnings": [], "hard": []}
    for label, text_, check in (("WhatsApp", seq.whatsapp, lint_whatsapp), ("Redes", seq.social, lint_social)):
        if not text_:
            continue
        result = check(text_, cfg, intro=intro)
        errors += [f"{label}: {e}" for e in result["errors"]]
        warnings += [f"{label}: {w}" for w in result["warnings"]]
        hard += [f"{label}: {e}" for e in result["hard"]]
    if seq.social and not seq.steps and not seq.profile:
        warnings.append("Falta «Para:» con el enlace a su perfil de Instagram o Facebook (se puede poner en la bandeja).")
    if not seq.steps:
        if seq.whatsapp and not seq.social and seq.channel != "whatsapp":
            warnings.append("Solo hay WhatsApp: pon «Canal: whatsapp» en la cabecera.")
        if "[V:" not in seq.notes:
            errors.append("Las notas internas no tienen evidencia [V: ...]: cada error que se menciona tiene que estar probado.")
        return {"errors": errors, "warnings": warnings, "hard": hard}
    max_steps = int((cfg.get("sequence") or {}).get("max_steps") or 3)
    if seq.legacy:
        warnings.append("Borrador con el formato antiguo (un solo email). Rehazlo como secuencia con /email.")
    if len(seq.steps) > max_steps:
        errors.append(f"{len(seq.steps)} emails: máximo {max_steps} (config/outreach.yaml, ver el aviso legal).")
    numbers = [s.number for s in seq.steps]
    if numbers != list(range(1, len(numbers) + 1)):
        errors.append(f"Los emails deben ir numerados 1, 2, 3... (hay {numbers}).")
    if seq.steps[0].day != 0:
        errors.append("El email 1 es el día 0.")
    days = [s.day for s in seq.steps]
    if days != sorted(days) or len(set(days)) != len(days):
        errors.append(f"Los días deben ir creciendo (hay {days}).")
    if not seq.legacy and len(seq.steps) > 1 and not seq.steps[-1].closing:
        warnings.append("El último email no está marcado como «cierre».")
    if not seq.legacy:
        if not seq.angle:
            warnings.append("Falta «Ángulo:» en la cabecera.")
        if not seq.reader:
            warnings.append("Falta «Lector:» en la cabecera (quién crees que lo va a leer).")
    if not seq.to:
        warnings.append("Falta «Para:» con el email de contacto (se puede poner en la bandeja).")
    for step in seq.steps:
        result = lint_step(step.body, step.subjects, step.number, step.closing, cfg, intro=intro)

        def label(message: str, n: int = step.number) -> str:
            return message if message.startswith("Email") else f"Email {n}: {message}"

        errors += [label(e) for e in result["errors"]]
        warnings += [label(w) for w in result["warnings"]]
        hard += [label(e) for e in result["hard"]]
    if "[V:" not in seq.notes:
        errors.append("Las notas internas no tienen evidencia [V: ...]: cada error que se menciona tiene que estar probado.")
    return {"errors": errors, "warnings": warnings, "hard": hard}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", help="slug del prospecto o ruta a un borrador .md")
    args = parser.parse_args(argv)
    path = find_draft(args.target)
    if path is None:
        print(f"No hay borradores para {args.target}", file=sys.stderr)
        return 2
    result = lint_text(path.read_text(encoding="utf-8"))
    print(f"Revisando {path.relative_to(common.ROOT) if path.is_relative_to(common.ROOT) else path}")
    for e in result["errors"]:
        print(f"  ERROR{' (bloquea el envío)' if e in result['hard'] else ''}: {e}")
    for w in result["warnings"]:
        print(f"  AVISO: {w}")
    if not result["errors"]:
        print("  OK: se puede enviar." + (" Revisa los avisos." if result["warnings"] else ""))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
