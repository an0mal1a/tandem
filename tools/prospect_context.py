"""Lo que se sabe de un prospecto para escribirle: ficha, puntos débiles comprobados, lo que está bien, análisis y en
qué punto está la conversación (el primer mensaje enviado, si han contestado, qué toca ahora).

Lo leen todas las IAs que escriben (primer mensaje, seguimientos y mensajes de la conversación) y la bandeja lo
enseña junto al cuadro de escribir, para que Pablo vea lo mismo que la IA.

- **Débil** es solo lo comprobado: lo que vio el escaneo, el gancho del revisor IA con su prueba y, en la cuenta
  principal, lo que el análisis completo puntúa 2 o 3 con evidencia (dimensiones, líneas de negocio que no se ven,
  web y Google que no cuentan lo mismo). Es lo único que un mensaje puede señalar.
- **Bien** es lo que no se critica y se puede elogiar si es verdad: la ficha de Google (reseñas, fotos) y las
  razones para no vender del análisis (`counter_signals`).
- **Situación** decide qué mensaje toca (ver «Del sí a la venta» en playbooks/reply-handling.md).

El análisis (prospects/<slug>/) es de la cuenta principal: las demás pasan el slug vacío.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime

import common
import sequence

SLUG_RX = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")
DIMENSIONS = {
    "visual_design": "Aspecto", "clarity": "Se entiende al entrar", "usability": "Fácil de recorrer", "mobile": "Móvil",
    "conversion": "Reservar o contactar", "technology": "Tecnología", "trust": "Confianza", "content": "Contenido",
    "seo_foundation": "Base para Google", "performance": "Velocidad",
}
# Dimensiones que no se cuentan en un mensaje de venta aunque puntúen alto (técnicas o que suenan a seguridad).
QUIET_DIMENSIONS = ("technology", "seo_foundation", "performance")
FIVE_SECONDS = {"what_they_do": "qué hacen", "for_whom": "para quién", "where": "dónde", "next_action": "qué hacer después"}
VERDICTS = {"nueva": "web nueva", "mejorar": "mejorar la que tiene", "mantener": "mantener: la web está bien"}
SITUATIONS = {
    "sin_enviar": "Todavía no se les ha escrito",
    "en_frio": "No han contestado nunca",
    "responder": "Han contestado: te toca responder",
    "tras_respuesta": "Contestaron, pero lo último es tuyo y no han vuelto a escribir",
    "reactivar": "Dijeron «ahora no»: toca retomarlo",
    "cerrada": "Conversación cerrada",
}
# Entradas que no son una respuesta suya (no cambian a quién le toca hablar).
NOT_A_REPLY = ("ausencia", "rebote", "cambio")
CLOSED = ("baja", "rebote", "no_interesa", "perdido")
# Seguimientos sin respuesta, después de que contestaran, antes de dar la conversación por parada
# («Cuando dejan de contestar» en playbooks/reply-handling.md).
MAX_NUDGES = 2
# Líneas de «evidence» que hablan del propio escaneo, no de su web (site_review.py): no son algo que contarle.
SCAN_NOTES = re.compile(r"^(?:No se pudo|Las capturas no|La evaluación visual|La revisión automática|La búsqueda por "
                        r"nombre|Aparecen posibles webs|Web indicada|Dominio localizado|Se obtuvo una página|La web "
                        r"restringe|La URL|La portada (?:respondió|parece|devolvió))", re.I)
TAG_RX = re.compile(r"\s*\[(?:V:[^\]]*|D|N/V)\]")


def _json(path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _section(text: str, number: str, limit: int) -> str:
    """El texto de la sección «## <número>. …» de analysis.md, en una línea."""
    found = re.search(rf"^##\s+{re.escape(number)}\.?\s[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.M | re.S)
    if not found:
        return ""
    clean = " ".join(found.group(1).split())
    return clean[:limit] + ("…" if len(clean) > limit else "")


def _proof(items) -> str:
    return " ".join(str(e) for e in (items or [])[:2] if e)


def plain(text: str) -> str:
    """Sin las etiquetas de evidencia ([V: …], [D], [N/V]): para enseñarlo en la bandeja."""
    return TAG_RX.sub("", text or "").strip()


def facts(review: dict, ai: dict | None) -> list[str]:
    """Lo comprobado sin análisis completo: lo que vio el escaneo y el gancho del revisor IA con su prueba."""
    found = [str(e) for e in review.get("evidence") or [] if e and not SCAN_NOTES.search(str(e))][:6]
    if ai and ai.get("hook_evidence") and int(ai.get("hook_strength") or 0) >= 2:
        found.insert(0, f"{ai.get('hook') or 'Gancho'} (prueba: {ai['hook_evidence']})")
    return found


def google_strengths(business: dict) -> list[str]:
    """Lo que luce de su ficha de Google: se puede elogiar porque cualquiera lo ve."""
    out = []
    reviews, rating = int(business.get("reviews") or 0), float(business.get("rating") or 0)
    shown = f"{rating:.1f}".replace(".", ",")
    if reviews >= 20 and rating >= 4.5:
        out.append(f"{reviews} reseñas en Google, con un {shown} de 5")
    elif reviews >= 50 and rating >= 4.0:
        out.append(f"{reviews} reseñas en Google ({shown} de 5)")
    if int(business.get("photos") or 0) >= 30:
        out.append(f"Ficha de Google cuidada: {business['photos']} fotos")
    return out


def analysis(slug: str) -> dict:
    """Lo que dejó el análisis completo: veredicto, puntos débiles con prueba, lo que está bien y el siguiente
    paso que recomienda. Vacío si no hay análisis."""
    if not slug or not SLUG_RX.fullmatch(slug):
        return {}
    folder = common.prospect_dir(slug)
    assessment = _json(folder / "derived" / "assessment.json")
    renewal = _json(folder / "derived" / "renewal.json")
    try:
        text = (folder / "analysis.md").read_text(encoding="utf-8")
    except OSError:
        text = ""
    if not (assessment or renewal or text):
        return {}
    pitches = {r.get("dimension"): r.get("pitch") for r in renewal.get("top_reasons") or [] if isinstance(r, dict)}
    weak: list[dict] = []
    for key, dim in (assessment.get("dimensions") or {}).items():
        if not isinstance(dim, dict) or key in QUIET_DIMENSIONS:
            continue
        score = int(dim.get("score") or 0)
        if score >= 2 and dim.get("evidence"):
            what = pitches.get(key) or dim.get("note") or ""
            weak.append({"text": f"{DIMENSIONS.get(key, key)}: {what}".strip(": "), "proof": _proof(dim["evidence"])})
    for line in assessment.get("business_lines") or renewal.get("business_lines") or []:
        visible = (line or {}).get("visible")
        if visible in ("no", "partial") and line.get("evidence"):
            weak.append({"text": f"«{line.get('name')}» {'no aparece' if visible == 'no' else 'apenas se ve'} en la web",
                         "proof": _proof(line["evidence"])})
    identity = assessment.get("identity_check") or renewal.get("identity_check") or {}
    if identity.get("match") in ("no", "partial") and identity.get("evidence"):
        weak.append({"text": f"Google y la web no cuentan lo mismo. Google: «{identity.get('google_says')}». "
                             f"La web: «{identity.get('web_says')}»", "proof": _proof(identity["evidence"])})
    test = assessment.get("five_second_test") or renewal.get("five_second_test") or {}
    return {
        "slug": slug,
        "verdict": renewal.get("verdict") or assessment.get("verdict") or "",
        "score": renewal.get("renewal_score"),
        "weak": weak[:6],
        "good": [str(s) for s in (renewal.get("counter_signals") or assessment.get("counter_signals") or []) if s][:4],
        "unclear": [FIVE_SECONDS.get(k, k) for k, v in test.items() if v == "no"],
        "opportunities": _section(text, "6b", 700),
        "potential": _section(text, "7", 500),
        "next_step": _section(text, "9", 600),
    }


def _when(msg: dict) -> str:
    return msg.get("sent_at") or msg.get("received_at") or ""


def _days(iso: str, today: date) -> int | None:
    try:
        return (today - datetime.strptime(iso[:10], "%Y-%m-%d").date()).days
    except (TypeError, ValueError):
        return None


def conversation(thread: dict | None, messages: list[dict], today: date | None = None) -> dict:
    """En qué punto está: el primer mensaje enviado, quién habló el último y qué toca ahora (`situation`)."""
    today = today or date.today()
    if not thread:
        return {"situation": "sin_enviar", "situation_label": SITUATIONS["sin_enviar"], "first": None, "sent": 0,
                "replies": 0, "last": None, "days": None, "unanswered": 0, "pending": 0, "farewell": False,
                "outcome": "", "remind_at": "", "objective": "", "angle": "", "channel": "email"}
    real = sorted((m for m in messages if m.get("status") in ("sent", "received")), key=lambda m: (_when(m), m["id"]))
    talk = [m for m in real if not (m["direction"] == "in" and m.get("kind") in NOT_A_REPLY)]
    sent = [m for m in talk if m["direction"] == "out"]
    replies = [m for m in talk if m["direction"] == "in"]
    last = talk[-1] if talk else None
    after_reply = talk[talk.index(replies[-1]) + 1:] if replies else talk
    outcome = thread.get("outcome") or ""
    if not sent:
        situation = "sin_enviar"
    elif last and last["direction"] == "in":
        situation = "responder"
    elif outcome in CLOSED:
        situation = "cerrada"
    elif outcome == "no_ahora":
        situation = "reactivar"
    elif replies or outcome in ("interesado", "boceto", "ganado") or thread.get("status") == "replied":
        situation = "tras_respuesta"
    else:
        situation = "en_frio"
    first = sent[0] if sent else None
    label = SITUATIONS[situation]
    if situation == "cerrada":
        label += f" ({sequence_outcome(outcome)})"
    return {
        "situation": situation, "situation_label": label,
        "first": {"at": _when(first), "subject": first.get("subject") or "", "kind": first.get("kind") or "",
                  "body": sequence._strip_signoff(first.get("body") or "")} if first else None,
        "sent": len(sent), "replies": len(replies),
        "last": {"direction": last["direction"], "at": _when(last)} if last else None,
        "days": _days(_when(last), today) if last else None,
        "unanswered": sum(1 for m in after_reply if m["direction"] == "out"),
        "pending": sum(1 for m in messages if m.get("direction") == "out" and m.get("status") == "draft"
                       and (m.get("step") or 0) > 1),
        "farewell": any(m.get("kind") == "cierre" and m.get("status") == "sent" for m in messages),
        "outcome": outcome, "remind_at": thread.get("remind_at") or "", "objective": thread.get("objective") or "",
        "angle": thread.get("angle") or "", "channel": thread.get("channel") or "email",
    }


def sequence_outcome(outcome: str) -> str:
    import crm
    return crm.OUTCOMES.get(outcome, outcome) or "sin estado"


def build(card: dict, ai: dict | None, thread: dict | None = None, messages: list[dict] | None = None,
          slug: str = "", briefing: str = "", today: date | None = None) -> dict:
    """Todo lo que hace falta para escribirle. `slug` solo en la cuenta principal (lee prospects/<slug>/);
    `briefing` es el texto de lo apuntado (tools/briefing.summary_text)."""
    business, review = card.get("business") or {}, card.get("review") or {}
    lead = review.get("lead") or {}
    found = analysis(slug)
    weak = [{"text": f, "proof": ""} for f in facts(review, ai)] + found.get("weak", [])
    seen, unique = set(), []
    for item in weak:
        key = plain(item["text"]).lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(item)
    return {
        "name": business.get("name") or "",
        "category": business.get("category") or "",
        "town": business.get("town") or "",
        "website": review.get("website") or business.get("url") or "",
        "pitch": lead.get("pitch") or "",
        "weak": unique[:8],
        "good": google_strengths(business) + found.get("good", []),
        "against": [str(r) for r in (ai or {}).get("reasons_against") or [] if r][:3],
        "ai": {k: (ai or {}).get(k) for k in ("business_type", "summary", "offer", "hook", "hook_strength")} if ai else None,
        "analysis": found,
        "briefing": (briefing or "").strip(),
        "conversation": conversation(thread, messages or [], today),
    }


def as_text(known: dict, name: str = "Pablo") -> str:
    """Para el prompt: lo que se sabe, en bloques. Los mensajes enteros van aparte (el historial de cada redactor)."""
    talk = known.get("conversation") or {}
    lines = [f"NEGOCIO: {known.get('name') or '-'} · {known.get('category') or '-'} · {known.get('town') or '-'}"
             + (f" · web: {known['website']}" if known.get("website") else " · sin web propia")]
    if talk.get("situation") != "sin_enviar":
        first = talk.get("first") or {}
        status = [f"SITUACIÓN: {talk.get('situation_label')}"]
        if talk.get("objective"):
            status.append(f"objetivo del primer contacto: {talk['objective']}")
        if talk.get("angle"):
            status.append(f"ángulo: {talk['angle']}")
        if talk.get("outcome"):
            status.append(f"estado: {sequence_outcome(talk['outcome'])}")
        lines.append(" · ".join(status))
        lines.append(f"Primer mensaje enviado el {(first.get('at') or '-')[:10]}"
                     + (f" (asunto «{first['subject']}»)" if first.get("subject") else "")
                     + f". Mensajes de {name}: {talk.get('sent', 0)}. Respuestas suyas: {talk.get('replies', 0)}."
                     + (f" Lo último es {'suyo' if talk['last']['direction'] == 'in' else 'de ' + name}, hace "
                        f"{talk['days']} días." if talk.get("last") and talk.get("days") is not None else "")
                     + (f" Mensajes de {name} sin respuesta desde su última respuesta: {talk['unanswered']}."
                        if talk.get("replies") and talk.get("unanswered") else "")
                     + (f" Recordatorio de «ahora no»: {talk['remind_at']}." if talk.get("remind_at") else "")
                     + (" Ya se envió el email de despedida de la secuencia." if talk.get("farewell") else ""))
    lines += ["", "PUNTOS DÉBILES COMPROBADOS (lo único que se puede señalar, contado como lo ve su cliente):"]
    lines += [f"- {w['text']}" + (f" {w['proof']}" if w.get("proof") else "") for w in known.get("weak") or []] or ["- ninguno"]
    lines += ["", "LO QUE ESTÁ BIEN (se puede elogiar si es verdad; nunca se critica):"]
    lines += [f"- {g}" for g in known.get("good") or []] or ["- nada destacado"]
    if known.get("against"):
        lines += ["", "POR QUÉ PODRÍA NO NECESITARLO (revisor IA; no lo contradigas):"]
        lines += [f"- {a}" for a in known["against"]]
    ai = known.get("ai")
    if ai:
        lines += ["", f"REVISOR IA: {ai.get('business_type') or '-'}. {ai.get('summary') or ''} Le vendería: "
                      f"{ai.get('offer') or '-'}. Gancho ({ai.get('hook_strength', '-')}/3): {ai.get('hook') or '-'}."]
    found = known.get("analysis") or {}
    if found:
        lines += ["", "ANÁLISIS COMPLETO: " + (VERDICTS.get(found.get("verdict"), found.get("verdict") or "sin veredicto"))
                  + (f" ({found['score']}/100 de renovación)" if found.get("score") is not None else "") + "."]
        if found.get("unclear"):
            lines.append("En los primeros 5 segundos no queda claro: " + ", ".join(found["unclear"]) + ".")
        for label, key in (("Oportunidades", "opportunities"), ("Potencial como cliente", "potential"),
                           ("Siguiente paso recomendado", "next_step")):
            if found.get(key):
                lines.append(f"{label}: {found[key]}")
    if known.get("pitch"):
        lines += ["", f"QUÉ SE LE OFRECERÍA POR SU SECTOR: {known['pitch']}"]
    if known.get("briefing"):
        lines += ["", "LO QUE YA TE HAN CONTADO (briefing):", known["briefing"][:2500]]
    return "\n".join(lines)
