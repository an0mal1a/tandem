"""Seguimientos de un email 1 preparado en la bandeja: huecos con fecha, relleno de los antiguos y redacción con IA."""
from dataclasses import asdict
from datetime import date, timedelta

import pytest

import sequence
from crm import CRM, CRMError, closing
from discovery import Business, load_settings
from llm import Answer
from site_review import Review
from test_bandeja_libre import BODY, add_plain_lead, client_for
from test_crm import OUTREACH, Outbox, first_message, setup  # noqa: F401  (setup es un fixture)

WEEKDAYS = OUTREACH["sequence"]["send_weekdays"]
STEP2 = ("Hola de nuevo:\n\nUna cosa más que vi: muchas reseñas están en inglés y la web solo en español. Con la "
         "carta en inglés, ese cliente ya no tiene que preguntar por teléfono.")


def add_lead(queue, manager, name: str, email: str) -> str:
    """Otro negocio sin análisis completo, con su email publicado."""
    business = Business(name, "Eivissa", "restauracion", source="dataforseo", source_id=name,
                        url=f"https://{email.partition('@')[2]}", category="Restaurante", reviews=30)
    queue.add([business])
    review = asdict(Review("redesign", "media", "Web vieja.", ["La carta es un PDF."], 70))
    review.update(website=business.url, lead={"score": 70, "band": "warm", "parts": [], "notes": []})
    queue.assess(business.key, review)
    manager.save_contacts(business.key, [{"email": email, "kind": "corporativo",
                                          "source_url": f"{business.url}/contacto", "how": "mailto"}])
    return business.key


def send_from_inbox(manager, lead: str, outbox=None, force: bool = False) -> dict:
    """Prepara el email 1 en la bandeja (sin seguimientos) y lo envía (`force`: sin los topes diarios de las
    pruebas). Devuelve la conversación."""
    mid = manager.start_draft(lead, subjects=["la carta en pdf"], body=BODY)
    manager.send(mid, outbox or Outbox(), force=force)
    return manager.current_thread(lead)


def slots(manager, thread_id: int) -> list[dict]:
    return [m for m in manager.messages(thread_id) if m["step"] and m["step"] > 1]


def all_followups(manager) -> list[dict]:
    buckets = manager.followups(7)
    return buckets["vencidos"] + buckets["hoy"] + buckets["proximos"] + buckets["despues"]


def as_if_sent_on(manager, thread_id: int, day: str) -> None:
    """Deja la conversación como las de antes: email 1 enviado ese día y sin seguimientos."""
    with closing(manager.connect()) as conn, conn:
        conn.execute("DELETE FROM messages WHERE thread_id = ? AND step > 1", (thread_id,))
        conn.execute("UPDATE messages SET sent_at = ? WHERE thread_id = ? AND step = 1", (f"{day}T09:30:00Z", thread_id))


# --- huecos al enviar ------------------------------------------------------------------

def test_first_email_from_the_inbox_gets_dated_followups_to_write(setup):
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    thread = send_from_inbox(manager, other)
    found = slots(manager, thread["id"])
    assert [(m["step"], m["kind"], m["status"], m["body"]) for m in found] == [
        (2, "secuencia", "draft", ""), (3, "cierre", "draft", "")]
    assert all(m["to_addr"] == "hola@sapunta.es" for m in found)
    assert [m["due_at"] for m in found] == [sequence.due_date(manager.today(), day, WEEKDAYS).isoformat()
                                            for day in (4, 11)]
    assert any("Seguimientos sin redactar" in e["detail"] for e in manager.events(other))
    # Sale en «Seguimientos» (solo el siguiente), marcado como sin redactar.
    listed = [f for f in all_followups(manager) if f["thread_id"] == thread["id"]]
    assert [(f["step"], f["empty"]) for f in listed] == [(2, True)]
    # Un hueco vacío no sale nunca, ni sin restricciones.
    with pytest.raises(CRMError, match="vacío"):
        manager.send(found[0]["id"], Outbox(), force=True)


def test_analysis_sequence_keeps_its_own_followups(setup):
    _, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.send(msg["id"], Outbox())
    found = slots(manager, thread["id"])
    assert len(found) == 2 and all(m["body"].strip() for m in found)


def test_reply_and_skip_work_on_the_slots(setup):
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    thread = send_from_inbox(manager, other)
    step2, step3 = slots(manager, thread["id"])
    manager.skip(step2["id"])
    listed = [f for f in all_followups(manager) if f["thread_id"] == thread["id"]]
    assert [f["step"] for f in listed] == [3]
    manager.record_inbound({"message_id": "<r1@sapunta.es>", "in_reply_to": "<m1@impablo.dev>",
                            "references": ["<m1@impablo.dev>"], "from_email": "hola@sapunta.es",
                            "to": ["hola@impablo.dev"], "subject": "Re: la carta en pdf", "date": "2026-12-01T10:00:00Z",
                            "body": "Vale, mándalo."}, "respuesta")
    assert manager.message(step3["id"])["status"] == "skipped"
    assert not [f for f in all_followups(manager) if f["thread_id"] == thread["id"]]


# --- conversaciones que ya estaban enviadas --------------------------------------------

def test_old_conversations_get_their_followups_from_the_first_send(setup):
    queue, manager, _ = setup
    leads = {name: add_lead(queue, manager, name, email) for name, email in
             [("Can Pep", "hola@canpep.es"), ("Es Moli", "hola@esmoli.es"), ("Sa Tanca", "hola@satanca.es"),
              ("Cas Mestre", "hola@casmestre.es"), ("Ca Na Rosa", "hola@canarosa.es")]}
    outbox = Outbox()  # uno para todos: cada envío con su Message-ID
    threads = {name: send_from_inbox(manager, lead, outbox, force=True) for name, lead in leads.items()}
    for thread in threads.values():
        as_if_sent_on(manager, thread["id"], "2026-11-02")
    with closing(manager.connect()) as conn, conn:
        # Es Moli contestó, Sa Tanca se lleva por WhatsApp y a Cas Mestre se le escribió a mano.
        conn.execute("UPDATE threads SET status = 'replied' WHERE id = ?", (threads["Es Moli"]["id"],))
        conn.execute("UPDATE threads SET channel = 'whatsapp' WHERE id = ?", (threads["Sa Tanca"]["id"],))
        conn.execute("""INSERT INTO messages(thread_id, direction, kind, status, body, sent_at)
                        VALUES (?, 'out', 'respuesta_manual', 'sent', 'Hola otra vez', '2026-11-05T10:00:00Z')""",
                     (threads["Cas Mestre"]["id"],))
        # Ca Na Rosa estaba de vacaciones: sus seguimientos se aplazan como los demás.
        conn.execute("""INSERT INTO messages(thread_id, direction, kind, status, body, received_at)
                        VALUES (?, 'in', 'ausencia', 'received', 'Volvemos el lunes', '2026-11-02T12:00:00Z')""",
                     (threads["Ca Na Rosa"]["id"],))
    fresh = CRM(queue, OUTREACH, load_settings())  # al arrancar la bandeja
    sent = date(2026, 11, 2)
    expected = [sequence.due_date(sent, day, WEEKDAYS).isoformat() for day in (4, 11)]
    assert [m["due_at"] for m in slots(fresh, threads["Can Pep"]["id"])] == expected
    assert [m["due_at"] for m in slots(fresh, threads["Ca Na Rosa"]["id"])] == [
        (date.fromisoformat(d) + timedelta(days=7)).isoformat() for d in expected]
    for name in ("Es Moli", "Sa Tanca", "Cas Mestre"):
        assert slots(fresh, threads[name]["id"]) == [], name
    late = {f["thread_id"]: f for f in fresh.followups(7)["vencidos"]}
    assert late[threads["Can Pep"]["id"]]["empty"] and late[threads["Can Pep"]["id"]]["step"] == 2
    # Solo una vez: lo saltado no vuelve.
    fresh.skip(slots(fresh, threads["Can Pep"]["id"])[0]["id"])
    assert fresh.fill_followups() == 0
    assert len(slots(fresh, threads["Can Pep"]["id"])) == 2


def test_a_late_followup_pushes_the_next_one(setup):
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    outbox = Outbox()
    thread = send_from_inbox(manager, other, outbox)
    as_if_sent_on(manager, thread["id"], "2026-10-06")
    manager.fill_followups()
    step2, step3 = slots(manager, thread["id"])
    assert step3["due_at"] < manager.today().isoformat()  # los dos vencidos
    manager.write_followup(step2["id"], STEP2)
    manager.send(step2["id"], outbox)
    assert manager.message(step3["id"])["due_at"] == sequence.due_date(manager.today(), 7, WEEKDAYS).isoformat()


# --- redactarlos -----------------------------------------------------------------------

def test_followup_prompt_reads_what_was_sent(setup):
    import followup_email
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    thread = send_from_inbox(manager, other)
    history = manager.messages(thread["id"])
    prompt = followup_email.build_prompt(queue.card(other), None, OUTREACH, history, 2, False)
    assert "la carta de la web es un PDF" in prompt and "Hola de nuevo" in prompt and "La carta es un PDF." in prompt
    assert "Pablo Diez" not in prompt.split("LO QUE YA SE LE HA ESCRITO")[1]  # sin firma ni pie
    closing_prompt = followup_email.build_prompt(queue.card(other), None, OUTREACH, history, 3, True,
                                                 instructions="en inglés")
    assert "el último de la secuencia" in closing_prompt and "«en inglés»" in closing_prompt

    class FakeLLM:
        def json(self, prompt, schema, system=""):
            return Answer({"body": STEP2 + "\n\nUn saludo,\nPablo", "fact": "reseñas en inglés", "note": "idioma",
                           "skipped": ""}, "fake")

    out = followup_email.draft(queue.card(other), None, OUTREACH, history, 2, False, llm=FakeLLM())
    assert out["body"] == STEP2 and out["note"].startswith("IA (fake)") and "reseñas en inglés" in out["note"]


def test_lead_page_drafts_a_followup_with_ai(setup):
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    thread = send_from_inbox(manager, other)
    step2, step3 = slots(manager, thread["id"])
    calls = []

    def writer(card, ai, thread_row, messages, msg, instructions=""):
        calls.append((card["id"], msg["step"], instructions, [m["step"] for m in messages if m["status"] == "sent"]))
        return {"body": STEP2, "note": "IA (prueba): reseñas en inglés", "skipped": ""}

    client, token = client_for(queue, followup_writer=writer)
    page = client.get(f"/lead/{other}").data.decode()
    assert "Sin redactar" in page and "Redactar con IA" in page and "El cuerpo está vacío" not in page
    url = f"/mensaje/{step2['id']}/redactar"
    assert client.post(url, data={"indicaciones": "x"}).status_code == 403
    response = client.post(url, data={"token": token, "indicaciones": "  habla   del inglés "})
    assert response.status_code == 303 and response.headers["Location"].endswith(f"/lead/{other}#m{step2['id']}")
    assert calls == [(other, 2, "habla del inglés", [1])]
    saved = manager.message(step2["id"])
    assert saved["body"] == STEP2 and saved["note"].startswith("IA (prueba)") and "habla del inglés" in saved["note"]
    page = client.get(f"/lead/{other}").data.decode()
    assert "Volver a redactar con IA" in page and "reseñas en inglés" in page
    # Desde la conversación vuelve a la conversación.
    response = client.post(f"/mensaje/{step3['id']}/redactar", data={"token": token, "next": "hilo"})
    assert response.headers["Location"].endswith(f"/hilo/{thread['id']}")
    # Lo que no es un seguimiento pendiente no se redacta aquí.
    first = [m for m in manager.messages(thread["id"]) if m["step"] == 1][0]
    client.post(f"/mensaje/{first['id']}/redactar", data={"token": token})
    assert len(calls) == 2


def test_ai_failure_keeps_the_slot_and_seguimientos_lists_it(setup):
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    thread = send_from_inbox(manager, other)
    step2, _ = slots(manager, thread["id"])

    def broken(*_, **__):
        raise RuntimeError("sin cuota")

    client, token = client_for(queue, followup_writer=broken)
    client.post(f"/mensaje/{step2['id']}/redactar", data={"token": token})
    assert manager.message(step2["id"])["body"] == ""
    assert "sin cuota" in client.get(f"/lead/{other}").data.decode()
    # Vencido y sin redactar: en «Seguimientos» y en «Hoy», con «Redactar».
    with closing(manager.connect()) as conn, conn:
        conn.execute("UPDATE messages SET due_at = ? WHERE id = ?",
                     ((manager.today() - timedelta(days=1)).isoformat(), step2["id"]))
    page = client.get("/seguimientos").data.decode()
    assert "Sa Punta" in page and "sin redactar" in page and ">Redactar<" in page
    assert "sin redactar" in client.get("/").data.decode()
    # Lejos en el tiempo, sigue a la vista en «Más adelante».
    with closing(manager.connect()) as conn, conn:
        conn.execute("UPDATE messages SET due_at = ? WHERE id = ?",
                     ((manager.today() + timedelta(days=30)).isoformat(), step2["id"]))
    page = client.get("/seguimientos").data.decode()
    assert "Más adelante" in page and "Sa Punta" in page
