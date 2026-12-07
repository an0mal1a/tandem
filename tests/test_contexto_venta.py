"""Lo que se sabe del negocio al escribirle (prospect_context) y el siguiente mensaje según el punto de la venta."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import common
import first_email
import followup_email
import prospect_context
import replies
from llm import Answer
from test_bandeja_libre import add_plain_lead, client_for
from test_crm import OUTREACH, Outbox, setup  # noqa: F401  (setup es un fixture)
from test_seguimientos import send_from_inbox

ASSESSMENT = {
    "dimensions": {
        "mobile": {"score": 2, "evidence": ["[V: raw/screens/mobile-fold.png]"], "note": "El teléfono queda abajo."},
        "technology": {"score": 3, "evidence": ['[V: derived/legacy.json "jquery 1.4"]']},  # técnica: no se cuenta
        "visual_design": {"score": 0, "evidence": [], "note": "Cuidada."},
    },
    "business_lines": [{"name": "Restaurante", "visible": "partial", "evidence": ['[V: derived/text/home.txt "carta"]']},
                       {"name": "Hotel", "visible": "yes", "evidence": ["[V: raw/gbp.md]"]}],
    "identity_check": {"match": "yes", "evidence": ["[V: raw/gbp.md]"]},
    "five_second_test": {"what_they_do": "yes", "for_whom": "no"},
}
RENEWAL = {"verdict": "mejorar", "renewal_score": 48,
           "top_reasons": [{"dimension": "mobile", "pitch": "En el móvil el teléfono queda debajo de tres fotos."}],
           "counter_signals": ["La ficha de Google tiene fotos muy buenas."]}
ANALYSIS = ("# Can Xumeu\n\n## 7. Potencial como cliente\nAlto: abre todo el año.\n\n"
            "## 9. Siguiente paso recomendado\nBoceto de la portada móvil con la carta [D].\n")


def write_analysis(slug: str) -> None:
    folder = common.PROSPECTS / slug
    (folder / "derived").mkdir(parents=True, exist_ok=True)
    (folder / "derived" / "assessment.json").write_text(json.dumps(ASSESSMENT), encoding="utf-8")
    (folder / "derived" / "renewal.json").write_text(json.dumps(RENEWAL), encoding="utf-8")
    (folder / "analysis.md").write_text(ANALYSIS, encoding="utf-8")


def reply_from(manager, thread: dict, body: str = "Vale, mándalo.", mid: str = "<r1@sapunta.es>") -> None:
    last = [m for m in manager.messages(thread["id"]) if m["status"] == "sent"][-1]
    parsed = {"message_id": mid, "in_reply_to": last["message_id"], "references": [last["message_id"]],
              "from_email": thread["to_addr"], "to": ["hola@impablo.dev"], "subject": "Re: la carta en pdf",
              "date": common.now_iso(), "body": body}
    assert manager.record_inbound(parsed, "respuesta") == thread["id"]


# --- lo que se sabe -----------------------------------------------------------------------

def test_analysis_gives_proven_weak_points_and_what_is_good(setup):
    queue, _, lead = setup
    write_analysis("can-xumeu")
    card = queue.card(lead)
    known = prospect_context.build(card, None, slug="can-xumeu")
    texts = [w["text"] for w in known["weak"]]
    assert "Carta en PDF." in texts  # lo que vio el escaneo
    assert "Móvil: En el móvil el teléfono queda debajo de tres fotos." in texts
    assert "«Restaurante» apenas se ve en la web" in texts
    assert not any("Tecnología" in t or "Hotel" in t for t in texts)  # lo técnico y lo que se ve bien, fuera
    assert "La ficha de Google tiene fotos muy buenas." in known["good"]
    assert known["analysis"]["verdict"] == "mejorar" and known["analysis"]["unclear"] == ["para quién"]
    assert known["analysis"]["next_step"].startswith("Boceto de la portada móvil")
    text = prospect_context.as_text(known)
    assert "PUNTOS DÉBILES COMPROBADOS" in text and "[V: raw/screens/mobile-fold.png]" in text
    assert "ANÁLISIS COMPLETO: mejorar la que tiene (48/100" in text and "Siguiente paso recomendado: Boceto" in text
    assert prospect_context.plain("Boceto de la portada [D] y la carta [V: raw/x.md \"carta\"]") == "Boceto de la portada y la carta"
    # Sin slug (las demás cuentas) no se lee prospects/.
    assert prospect_context.build(card, None)["analysis"] == {}


def test_situation_follows_the_conversation(setup):
    queue, manager, _ = setup
    lead = add_plain_lead(queue, manager)
    assert prospect_context.conversation(None, [])["situation"] == "sin_enviar"
    outbox = Outbox()
    thread = send_from_inbox(manager, lead, outbox)

    def talk():
        return prospect_context.conversation(manager.thread(thread["id"]), manager.messages(thread["id"]))

    cold = talk()
    assert cold["situation"] == "en_frio" and cold["sent"] == 1 and cold["pending"] == 2
    assert cold["first"]["subject"] == "la carta en pdf" and cold["first"]["body"].startswith("Hola, equipo de Sa Punta")
    reply_from(manager, thread)
    assert talk()["situation"] == "responder"
    manager.reply(thread["id"], "Genial, el jueves os lo mando.\n\nUn saludo,\nPablo", outbox)
    quiet = talk()
    assert quiet["situation"] == "tras_respuesta" and quiet["unanswered"] == 1 and quiet["replies"] == 1
    manager.set_outcome(thread["id"], "no_ahora", "2027-01-15")
    assert talk()["situation"] == "reactivar" and talk()["remind_at"] == "2027-01-15"
    manager.set_outcome(thread["id"], "no_interesa")
    assert talk()["situation"] == "cerrada" and "No le interesa" in talk()["situation_label"]


# --- quién redacta qué ----------------------------------------------------------------------

def test_no_message_after_the_farewell_or_a_no_without_a_reason():
    farewell = {"conversation": {"situation": "en_frio", "farewell": True}}
    with pytest.raises(replies.NothingToWrite, match="despidió"):
        replies.check(farewell)
    replies.check(farewell, "han abierto un segundo local")  # con un motivo nuevo, sí
    with pytest.raises(replies.NothingToWrite, match="cerrada"):
        replies.check({"conversation": {"situation": "cerrada", "outcome": "no_interesa"}})
    replies.check({"conversation": {"situation": "en_frio", "farewell": False}})


def test_next_message_prompt_reads_the_context_and_the_stage(setup):
    queue, manager, _ = setup
    lead = add_plain_lead(queue, manager)
    outbox = Outbox()
    thread = send_from_inbox(manager, lead, outbox)
    reply_from(manager, thread, "Vale, prepáralo")
    manager.reply(thread["id"], "Perfecto, el jueves os lo mando.\n\nUn saludo,\nPablo", outbox)
    manager.set_outcome(thread["id"], "boceto")
    thread = manager.thread(thread["id"])
    messages = manager.messages(thread["id"])
    known = prospect_context.build(queue.card(lead), None, thread, messages)
    seen = {}

    class FakeLLM:
        def json(self, prompt, schema, system=""):
            seen.update(prompt=prompt, schema=schema)
            return Answer({"type": "seguimiento", "reply": "Hola:\n\nHe añadido la carta.", "note": "boceto",
                           "skipped": "nada"}, "fake")

    out = replies.suggest(thread, messages, llm=FakeLLM(), cfg=OUTREACH, profile="Perfil", known=known,
                          instructions="propón el martes")
    prompt = seen["prompt"]
    assert "Contestaron antes (estado: Boceto)" in prompt and "Cuando dejan de contestar" in prompt
    assert "PUNTOS DÉBILES COMPROBADOS" in prompt and "La carta es un PDF." in prompt
    assert "Primer mensaje enviado el" in prompt and "Vale, prepáralo" in prompt
    assert "INDICACIONES DE PABLO" in prompt and "«propón el martes»" in prompt
    assert "seguimiento" in seen["schema"]["properties"]["type"]["enum"]
    assert out["type"] == "seguimiento" and out["situation"] == "tras_respuesta" and out["skipped"] == "nada"


def test_first_message_and_followups_see_strengths_and_the_analysis(setup):
    queue, manager, lead = setup
    write_analysis("can-xumeu")
    card = queue.card(lead)
    card["business"]["rating"] = 4.7
    known = prospect_context.build(card, None, slug="can-xumeu")
    assert known["good"][0] == "120 reseñas en Google, con un 4,7 de 5"
    prompt = first_email.build_prompt(card, None, OUTREACH, known=known)
    assert "LO QUE ESTÁ BIEN" in prompt and "120 reseñas en Google, con un 4,7 de 5" in prompt
    assert "Móvil: En el móvil el teléfono queda debajo de tres fotos." in prompt.split("HECHOS COMPROBADOS")[1]
    assert "Siguiente paso recomendado: Boceto de la portada" in prompt
    other = add_plain_lead(queue, manager)
    thread = send_from_inbox(manager, other)
    closing = followup_email.build_prompt(queue.card(other), None, OUTREACH, manager.messages(thread["id"]), 3, True)
    assert "Resumen para escribirle" in closing and "contestad solo con un número" in closing
    second = followup_email.build_prompt(queue.card(other), None, OUTREACH, manager.messages(thread["id"]), 2, False)
    assert "Usa otra palanca" in second and "«¿Os lo mando?»" in second


# --- la bandeja ---------------------------------------------------------------------------

def test_inbox_shows_what_you_know_and_drafts_the_next_message(setup):
    queue, manager, _ = setup
    lead = add_plain_lead(queue, manager)
    thread = send_from_inbox(manager, lead)
    calls = []

    def suggester(thread_row, messages, known=None, instructions=""):
        calls.append((known["conversation"]["situation"], instructions, [w["text"] for w in known["weak"]]))
        return {"type": "seguimiento", "reply": "Hola de nuevo:\n\nUna idea más.\n\nUn saludo,", "note": "idea",
                "skipped": ""}

    client, token = client_for(queue, suggester=suggester)
    page = client.get(f"/hilo/{thread['id']}").data.decode()
    assert "Lo que sabes de Sa Punta" in page and "Primer mensaje enviado" in page and "La carta es un PDF." in page
    assert "Redactar con IA" in page and "mensaje en frío" in page
    assert "Lo que sabes de Sa Punta" in client.get(f"/lead/{lead}").data.decode()
    response = client.post(f"/hilo/{thread['id']}/sugerir",
                           data={"token": token, "indicaciones": " han  abierto terraza ", "next": "lead"})
    assert response.status_code == 303 and response.headers["Location"].endswith(f"/lead/{lead}#escribir")
    assert calls == [("en_frio", "han abierto terraza", ["La carta es un PDF."])]
    draft = manager.reply_draft(thread["id"])
    assert draft["body"].startswith("Hola de nuevo") and "Indicaciones: han abierto terraza" in draft["note"]
    # Cerrada y sin motivo: no se llama a la IA.
    manager.set_outcome(thread["id"], "no_interesa")
    response = client.post(f"/hilo/{thread['id']}/sugerir", data={"token": token}, follow_redirects=True)
    assert "está cerrada" in response.data.decode() and len(calls) == 1


def test_today_reminds_a_conversation_that_went_quiet(setup):
    queue, manager, _ = setup
    manager.cfg = {**manager.cfg, "replies": {**manager.cfg["replies"], "nudge_after_days": 3}}
    lead = add_plain_lead(queue, manager)
    outbox = Outbox()
    thread = send_from_inbox(manager, lead, outbox)
    now = datetime.now(timezone.utc)
    assert manager.nudges(now + timedelta(days=5)) == []  # nunca han contestado: eso lo lleva la secuencia
    reply_from(manager, thread)
    manager.reply(thread["id"], "Os lo mando el jueves.\n\nUn saludo,\nPablo", outbox)
    assert manager.nudges(now) == []  # recién escrito
    found = manager.nudges(now + timedelta(days=4))
    assert [(s["kind"], s["level"]) for s in found] == [("empujar", "alta")] and "4 días sin escribir" in found[0]["text"]
    manager.reply(thread["id"], "Hola de nuevo: he añadido la carta.\n\nUn saludo,\nPablo", outbox)
    found = manager.nudges(now + timedelta(days=4))
    assert [(s["kind"], s["level"]) for s in found] == [("empujar", "media")] and "márcalo" in found[0]["detail"]
    manager.reply(thread["id"], "Lo dejo aquí.\n\nUn saludo,\nPablo", outbox)
    assert manager.nudges(now + timedelta(days=4)) == []  # tres sin respuesta: ya no se insiste
