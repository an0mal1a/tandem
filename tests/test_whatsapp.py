"""WhatsApp como canal y objetivo del primer contacto: redacción, lint, importación y bandeja."""
from dataclasses import asdict
from urllib.parse import unquote

import pytest

import autopilot
import common
import lint_email
import phones
import sequence
from crm import CRMError
from discovery import Business
from llm import Answer
from site_review import Review
from test_bandeja_libre import client_for
from test_crm import OUTREACH, setup  # noqa: F401  (setup es un fixture)

WA = ("Hola, soy Pablo, hago webs aquí en Ibiza. Vuestras reseñas hablan mucho del arroz, y la carta está en un PDF "
      "que en el móvil cuesta leer sin ampliar. Os he apuntado cómo dejarla fácil de leer. ¿Os lo paso?")
WA_DRAFT = f"""# Secuencia de contacto: Es Racó

Canal: whatsapp
Para: +34 612 34 56 78
Ángulo: la carta solo está en PDF
Lector: dueño ocupado

## WhatsApp
{WA}

---
## Notas internas (no se envían)
- «la carta está en un PDF» -> [V: raw/html/home.html "carta.pdf"]
"""


def add_lead(queue, manager, name="Es Racó", phone="+34612345678", email=None):
    business = Business(name, "Eivissa", "restauracion", source="dataforseo", source_id=name, phone=phone,
                        url="https://esraco.es", category="Restaurante", reviews=60)
    queue.add([business])
    review = asdict(Review("redesign", "media", "Carta en PDF.", ["La carta es un PDF."], 72))
    review.update(website="https://esraco.es", lead={"score": 72, "band": "warm", "parts": [], "notes": []})
    queue.assess(business.key, review)
    if email:
        manager.save_contacts(business.key, [{"email": email, "kind": "corporativo",
                                              "source_url": "https://esraco.es/contacto", "how": "mailto"}])
    return business.key


# --- teléfonos -------------------------------------------------------------------------

@pytest.mark.parametrize("raw, number, kind", [
    ("+34 612 34 56 78", "+34612345678", "móvil"),
    ("612345678", "+34612345678", "móvil"),
    ("0034 722 123 456", "+34722123456", "móvil"),
    ("+34971301234", "+34971301234", "fijo"),
    ("971 30 12 34", "+34971301234", "fijo"),
    ("+44 (0)7700 900123", "+447700900123", "móvil"),
    ("+49 151 2345678", "+491512345678", "móvil"),
    ("+39 06 1234567", "+39061234567", "fijo"),
    ("+39 347 1234567", "+393471234567", "móvil"),
    ("+1 305 555 0100", "+13055550100", ""),
    ("", "", ""),
    ("llamar a recepción", "", ""),
])
def test_phone_normalize_and_kind(raw, number, kind):
    assert phones.normalize(raw) == number
    assert phones.kind(raw) == kind


def test_phone_pretty_and_whatsapp_link():
    assert phones.pretty("+34612345678") == "+34 612 345 678"
    link = phones.wa_link("+34 612 345 678", "Hola, ¿os lo paso?\n\nLínea final.")
    assert link.startswith("https://wa.me/34612345678?text=")
    assert unquote(link.split("text=", 1)[1]) == "Hola, ¿os lo paso?\n\nLínea final."
    assert phones.wa_link("", "x") == "" and phones.wa_link("+34612345678") == "https://wa.me/34612345678"


# --- formato y lint --------------------------------------------------------------------

def test_whatsapp_only_draft_parses_and_lints_ok():
    seq = sequence.parse(WA_DRAFT)
    assert seq.channel == "whatsapp" and seq.phone == "+34612345678" and not seq.steps and seq.whatsapp == WA
    result = lint_email.lint_text(WA_DRAFT, OUTREACH)
    assert result["errors"] == [] and result["warnings"] == []
    text = sequence.render_whatsapp(WA, OUTREACH)
    assert text.startswith(WA) and text.endswith("no vuelvo a escribiros.") and "vuestra ficha de Google" in text


def test_whatsapp_lint_is_short_closed_and_blocks_offence():
    ok = lint_email.lint_whatsapp(WA, OUTREACH)
    assert ok["errors"] == [] and ok["hard"] == []
    two = lint_email.lint_whatsapp(WA.replace("¿Os lo paso?", "¿Qué tal? ¿Os lo paso?"), OUTREACH)
    assert any("una sola pregunta" in e for e in two["errors"]) and not two["hard"]
    none = lint_email.lint_whatsapp(WA.replace("¿Os lo paso?", "Os lo paso."), OUTREACH)
    assert any("(tiene 0)" in e for e in none["errors"])
    bad = lint_email.lint_whatsapp(WA.replace("la carta está", "la web anticuada tiene la carta") + " impablo.dev", OUTREACH)
    assert len(bad["hard"]) == 2
    anonymous = lint_email.lint_whatsapp(WA.replace("soy Pablo, ", ""), OUTREACH)
    assert any("quién escribe" in w for w in anonymous["warnings"])
    long = lint_email.lint_whatsapp(WA + " " + "Muy buena carta de verdad." * 6, OUTREACH)
    assert any("palabras, máximo" in e for e in long["errors"])
    unproven = lint_email.lint_text(WA_DRAFT.replace('[V: raw/html/home.html "carta.pdf"]', "visto"), OUTREACH)
    assert any("evidencia" in e for e in unproven["errors"])


# --- bandeja: canal por defecto, borrador y registro -----------------------------------

def test_default_channel_is_whatsapp_only_without_email_and_with_mobile(setup):
    queue, manager, lead = setup
    assert manager.default_channel(lead) == "email"  # Can Xumeu tiene email
    mobile = add_lead(queue, manager)
    landline = add_lead(queue, manager, "Can Fijo", phone="+34971301234")
    both = add_lead(queue, manager, "Can Todo", email="hola@cantodo.es")
    assert manager.default_channel(mobile) == "whatsapp"
    assert manager.default_channel(landline) == "email"
    assert manager.default_channel(both) == "email"


def test_whatsapp_draft_open_link_and_mark_sent(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager)
    mid = manager.start_draft(lead, body=WA, note="IA", channel="whatsapp")
    thread = manager.current_thread(lead)
    msg = manager.message(mid)
    assert thread["channel"] == "whatsapp" and thread["to_addr"] == "+34612345678"
    assert msg["kind"] == "whatsapp" and msg["subject"] == "" and msg["subjects"] == []
    preview = manager.preview(mid)
    assert preview["link"].startswith("https://wa.me/34612345678?text=") and preview["body"].endswith("escribiros.")
    assert manager.lint_problems(msg) == ([], [])
    assert manager.check_whatsapp(msg, thread, preview["to"]) == []
    with pytest.raises(CRMError, match="WhatsApp"):
        manager.send(mid, lambda *a: ("<x>", "y"))
    rows = {r["id"]: r for r in manager.lead_rows()}
    assert rows[lead]["stage"] == "listo" and rows[lead]["whatsapp"] == "+34612345678"
    assert any(d["kind"] == "whatsapp" for d in manager.outbox())
    assert any("WhatsApp listo" in s["text"] for s in manager.suggestions())

    manager.mark_whatsapp_sent(mid)
    msg = manager.message(mid)
    thread = manager.current_thread(lead)
    assert msg["status"] == "sent" and msg["body"].endswith("escribiros.") and thread["status"] == "active"
    assert {r["id"]: r for r in manager.lead_rows()}[lead]["stage"] == "secuencia"
    # Un segundo WhatsApp en frío al mismo número, no; ni otro primer mensaje encima.
    assert any("Ya le has escrito" in p for p in manager.check_whatsapp(msg, thread, "+34612345678"))
    with pytest.raises(CRMError, match="conversación"):
        manager.start_draft(lead, body="x", channel="whatsapp")
    with pytest.raises(CRMError, match="WhatsApp"):
        manager.save_reply_draft(thread["id"], "Hola")
    # «Sin respuesta» cierra un WhatsApp (no hay seguimientos que lo cierren solos).
    manager.set_outcome(thread["id"], "sin_respuesta")
    assert {r["id"]: r for r in manager.lead_rows()}[lead]["stage"] == "cerrado"


def test_whatsapp_lint_and_optout_block_marking_as_sent(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager)
    mid = manager.start_draft(lead, body=WA.replace("la carta está", "la web anticuada tiene la carta"), channel="whatsapp")
    with pytest.raises(CRMError, match="ofender"):
        manager.mark_whatsapp_sent(mid)
    assert manager.message(mid)["status"] == "draft"
    with pytest.raises(CRMError, match="número"):
        manager.save_draft(mid, "llámame", "", WA)
    manager.save_draft(mid, "+34 699 11 22 33", "", WA)
    assert manager.current_thread(lead)["to_addr"] == "+34699112233"
    manager.set_outcome(manager.current_thread(lead)["id"], "baja")
    assert manager.suppressed("+34699112233")


def test_switching_channel_keeps_the_right_address(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager, email="hola@esraco.es")
    manager.start_draft(lead, body="x", subjects=["la carta"])
    assert manager.current_thread(lead)["to_addr"] == "hola@esraco.es"
    manager.start_draft(lead, body=WA, channel="whatsapp")
    thread = manager.current_thread(lead)
    assert thread["channel"] == "whatsapp" and thread["to_addr"] == "+34612345678"
    assert len([m for m in manager.messages(thread["id"]) if m["status"] == "draft"]) == 1
    manager.start_draft(lead, body="y", subjects=["la carta"], channel="email")
    assert manager.current_thread(lead)["to_addr"] == "hola@esraco.es"
    with pytest.raises(CRMError, match="Canal"):
        manager.start_draft(lead, body="y", channel="sms")
    no_phone = add_lead(queue, manager, "Sin Tel", phone="")
    with pytest.raises(CRMError, match="teléfono"):
        manager.start_draft(no_phone, body=WA, channel="whatsapp")


def test_analysis_whatsapp_is_imported_when_there_is_no_email(setup):
    queue, manager, lead = setup
    other = add_lead(queue, manager)
    queue.start_analysis(other, "es-raco")
    queue.finish_analysis(other, "done", {"potential": "medio"})
    folder = common.PROSPECTS / "es-raco" / "outreach"
    folder.mkdir(parents=True)
    (folder / "secuencia-2026-11-30.md").write_text(WA_DRAFT, encoding="utf-8")
    assert manager.sync_draft(other, "es-raco")
    thread = manager.current_thread(other)
    msgs = manager.messages(thread["id"])
    assert thread["channel"] == "whatsapp" and thread["source_label"] == "vuestra ficha de Google"
    assert [m["kind"] for m in msgs] == ["whatsapp"] and msgs[0]["body"] == WA
    # Una secuencia de emails con WhatsApp opcional y con email publicado sigue siendo email.
    can_xumeu = (common.PROSPECTS / "can-xumeu" / "outreach" / "secuencia-2026-11-28.md")
    can_xumeu.write_text(can_xumeu.read_text(encoding="utf-8").replace("---\n## Notas", f"## WhatsApp (opcional)\n{WA}\n\n---\n## Notas"),
                         encoding="utf-8")
    manager.sync_draft(lead, "can-xumeu")
    thread = manager.current_thread(lead)
    assert thread["channel"] in (None, "email") and thread["whatsapp"] == WA


# --- web --------------------------------------------------------------------------------

def test_lead_page_prepares_and_registers_a_whatsapp(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager)
    calls = []

    def drafter(card, ai, **options):
        calls.append(options)
        return {"subjects": [], "body": WA, "note": "IA (prueba): carta en PDF"}

    client, token = client_for(queue, drafter=drafter)
    page = client.get(f"/lead/{lead}").data.decode()
    assert 'value="whatsapp" checked' in page and "Se propone WhatsApp" in page and "+34 612 345 678" in page
    response = client.post(f"/lead/{lead}/preparar", data={"token": token, "modo": "ia", "indicaciones": "  en   inglés "})
    assert response.status_code == 303
    assert calls == [{"channel": "whatsapp", "instructions": "en inglés", "objective": ""}]
    assert client.post(f"/lead/{lead}/preparar", data={"token": token, "modo": "ia", "canal": "sms"}).status_code == 400
    page = client.get(f"/lead/{lead}").data.decode()
    assert "Mensaje de WhatsApp" in page and "Abrir en WhatsApp" in page and "https://wa.me/34612345678?text=" in page
    assert "Indicaciones: en inglés" in page
    assert "WhatsApp" in client.get("/enviar").data.decode()
    msg = manager.messages(manager.current_thread(lead)["id"])[0]
    assert client.post(f"/mensaje/{msg['id']}/whatsapp").status_code == 403
    response = client.post(f"/mensaje/{msg['id']}/whatsapp", data={"token": token, "body": "texto sin guardar"})
    assert response.status_code == 303
    sent = manager.message(msg["id"])
    assert sent["status"] == "sent" and sent["body"].startswith(WA)  # se registra lo guardado, que es lo que llevaba el enlace
    page = client.get(f"/lead/{lead}").data.decode()
    assert "La conversación sigue en WhatsApp" in page and "Escribir un mensaje" not in page
    thread = manager.current_thread(lead)
    hilo = client.get(f"/hilo/{thread['id']}").data.decode()
    assert "Sin respuesta" in hilo and "Escribir un mensaje" not in hilo and "Pausar" not in hilo
    response = client.post(f"/hilo/{thread['id']}/sugerir", data={"token": token})
    assert response.status_code == 303


def test_analysis_whatsapp_version_can_replace_the_emails(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager, email="hola@esraco.es")
    queue.start_analysis(lead, "es-raco")
    queue.finish_analysis(lead, "done", {"potential": "alto"})
    folder = common.PROSPECTS / "es-raco" / "outreach"
    folder.mkdir(parents=True)
    emails = (common.PROSPECTS / "can-xumeu" / "outreach" / "secuencia-2026-11-28.md").read_text(encoding="utf-8")
    (folder / "secuencia-2026-11-30.md").write_text(
        emails.replace("info@canxumeu.es", "hola@esraco.es")
        .replace("---\n## Notas", f"## WhatsApp (opcional)\n{WA}\n\n---\n## Notas"), encoding="utf-8")
    client, token = client_for(queue, drafter=lambda card, ai, **_: pytest.fail("no debe llamar a la IA"))
    page = client.get(f"/lead/{lead}").data.decode()
    assert manager.current_thread(lead)["channel"] == "email"
    assert "Usar la versión WhatsApp" in page and "Preparar otro mensaje" in page
    client.post(f"/lead/{lead}/preparar", data={"token": token, "modo": "version_wa"})
    thread = manager.current_thread(lead)
    assert thread["channel"] == "whatsapp" and thread["to_addr"] == "+34612345678"
    assert [m["kind"] for m in manager.messages(thread["id"]) if m["status"] == "draft"] == ["whatsapp"]
    page = client.get(f"/lead/{lead}").data.decode()
    assert "Usar la secuencia del análisis" in page
    client.post(f"/lead/{lead}/importar", data={"token": token})
    thread = manager.current_thread(lead)
    assert thread["channel"] == "email" and thread["to_addr"] == "hola@esraco.es"


# --- redactor y piloto ------------------------------------------------------------------

def test_first_message_writer_for_whatsapp(setup):
    import first_email
    queue, manager, _ = setup
    lead = add_lead(queue, manager)
    card = queue.card(lead)
    prompt = first_email.build_prompt(card, None, OUTREACH, "whatsapp", "en inglés")
    assert "primer WhatsApp para Es Racó" in prompt and "soy Pablo" in prompt and "INDICACIONES DE PABLO" in prompt
    assert "Cómo escribe Pablo por WhatsApp" in prompt and "Tres asuntos" not in prompt

    class FakeLLM:
        def json(self, prompt, schema, system=""):
            assert "subjects" not in schema["properties"] and "WhatsApp" in system
            return Answer({"body": WA + "\n\nUn saludo,\nPablo", "fact": "carta en PDF", "note": "ok"}, "fake")

    out = first_email.draft(card, None, OUTREACH, llm=FakeLLM(), channel="whatsapp")
    assert out["subjects"] == [] and out["body"] == WA and out["channel"] == "whatsapp"


def test_autopilot_prompt_asks_for_whatsapp_only_without_email_and_with_mobile():
    review = {"lead": {"sector_label": "Restauración", "score": 90}}
    text = autopilot.prompt("https://esraco.es", None, review, phone="+34612345678")
    assert "Canal: whatsapp" in text and "+34 612 345 678" in text
    assert "Canal: whatsapp" not in autopilot.prompt("https://esraco.es", None, review, phone="+34971301234")
    contact = {"email": "hola@esraco.es", "source_url": "https://esraco.es"}
    assert "Canal: whatsapp" not in autopilot.prompt("https://esraco.es", None, review, contact=contact, phone="+34612345678")


# --- objetivo del primer contacto ---------------------------------------------------------

DIRECT = ("Hola, equipo de Apartamentos del Rey:\n\nSoy Pablo, hago webs y programas a medida en Ibiza. Os encontré "
          "en Google y abrí vuestra web desde el móvil: se ve la de escritorio en miniatura y el botón para reservar "
          "está dentro del menú.\n\nQuien está eligiendo apartamento en Cala Portinatx decide en segundos, y "
          "reservar directo tiene que verse a la primera.\n\nHago webs que se entienden nada más abrirlas: los "
          "apartamentos a la vista, cómo llegar a la playa, las fotos de cada uno y reservar en un toque. ¿Os preparo un boceto gratis de cómo quedaría vuestra "
          "página de inicio? Sin compromiso.")


def test_objectives_resolve_by_key_label_and_default():
    # El de serie: se presenta por su sector, mejoras probadas, la solución pensada y un boceto sin compromiso.
    assert sequence.objective(OUTREACH)[0] == "boceto"
    goal = sequence.objective(OUTREACH)[1]
    assert "boceto sin ningún compromiso" in goal["goal"] and "¿Os lo envío?" in goal["goal"] and goal["intro"] is True
    assert sequence.with_objective(OUTREACH, "boceto")["words"]["first"] == [50, 120]
    assert sequence.objective(OUTREACH, "Venta directa")[0] == "venta"
    assert sequence.objective(OUTREACH, "otro")[0] == "boceto"
    assert sequence.objective({**OUTREACH, "writer": {"objective": "contacto"}})[0] == "contacto"
    cfg = {**OUTREACH, "writer": {"objective": "venta"}}
    assert sequence.objective(cfg)[0] == "venta"
    assert sequence.with_objective(OUTREACH, "venta")["words"]["first"] == [50, 120]
    assert sequence.with_objective(OUTREACH, "contacto") is OUTREACH
    custom = {**OUTREACH, "objectives": {"Reunion": {"label": "Pedir una reunión", "goal": "Un café de 15 minutos."}}}
    assert sequence.objective(custom, "pedir una reunión")[0] == "reunion"


def test_direct_sale_lints_with_its_own_length_and_intro():
    contacto = lint_email.lint_step(DIRECT, ["vuestra web"], 1, False, OUTREACH)
    assert any("máximo 95" in e for e in contacto["errors"])
    assert any("Empieza hablando de ti" in w for w in contacto["warnings"])
    venta = lint_email.lint_step(DIRECT, ["vuestra web", "reservas en el rey", "la portada"], 1, False,
                                 sequence.with_objective(OUTREACH, "venta"), intro=True)
    assert venta["errors"] == [] and venta["warnings"] == [] and venta["hard"] == []
    # Con cualquier objetivo, lo que ofende bloquea.
    rude = lint_email.lint_step(DIRECT.replace("en miniatura", "anticuada"), ["vuestra web"], 1, False,
                                sequence.with_objective(OUTREACH, "venta"), intro=True)
    assert rude["hard"]
    draft = WA_DRAFT.replace("Canal: whatsapp", "Canal: whatsapp\nObjetivo: Venta directa")
    assert sequence.parse(draft).objective == "Venta directa" and lint_email.lint_text(draft, OUTREACH)["warnings"] == []
    unknown = lint_email.lint_text(WA_DRAFT.replace("Canal: whatsapp", "Canal: whatsapp\nObjetivo: subasta"), OUTREACH)
    assert any("desconocido" in w for w in unknown["warnings"])


def test_objective_is_kept_in_the_thread_and_used_by_the_inbox(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager, email="reservas@delrey.es")
    mid = manager.start_draft(lead, subjects=["vuestra web"], body=DIRECT, objective="venta")
    assert manager.current_thread(lead)["objective"] == "venta"
    assert manager.lint_problems(manager.message(mid)) == ([], [])
    manager.start_draft(lead, subjects=["vuestra web"], body=DIRECT)
    assert manager.current_thread(lead)["objective"] == "boceto"
    hard, soft = manager.lint_problems(manager.messages(manager.current_thread(lead)["id"])[0])
    assert not hard and not any("Empieza hablando de ti" in w for w in soft)  # el de serie se presenta
    manager.start_draft(lead, subjects=["vuestra web"], body=DIRECT, objective="contacto", replace=True)
    hard, soft = manager.lint_problems(manager.messages(manager.current_thread(lead)["id"])[0])
    assert not hard and any("máximo 95" in e for e in soft) and any("Empieza hablando de ti" in w for w in soft)

    calls = []

    def drafter(card, ai, **options):
        calls.append(options)
        return {"subjects": ["vuestra web"], "body": DIRECT, "note": "IA"}

    client, token = client_for(queue, drafter=drafter)
    page = client.get(f"/lead/{lead}").data.decode()
    assert 'name="objetivo"' in page and "Venta directa" in page and "Contacto inicial" in page
    assert "Mejoras y boceto gratis" in page and "/ajustes/mensajes" in page
    assert client.post(f"/lead/{lead}/preparar", data={"token": token, "modo": "ia", "objetivo": "subasta"}).status_code == 400
    client.post(f"/lead/{lead}/preparar", data={"token": token, "modo": "ia", "objetivo": "venta", "canal": "email"})
    assert calls == [{"channel": "email", "instructions": "", "objective": "venta"}]
    assert manager.current_thread(lead)["objective"] == "venta"
    page = client.get(f"/lead/{lead}").data.decode()
    assert "<dd>Venta directa</dd>" in page and 'name="objetivo" value="venta"' in page


def test_writer_prompt_follows_the_objective(setup):
    import first_email
    queue, manager, _ = setup
    card = queue.card(add_lead(queue, manager))
    venta = first_email.build_prompt(card, None, OUTREACH, "email", "", "venta")
    assert "OBJETIVO DE ESTE MENSAJE: Venta directa" in venta and "primera frase di quién eres" in venta
    assert "Entre 50 y 120" in venta
    boceto = first_email.build_prompt(card, None, OUTREACH)
    assert "OBJETIVO DE ESTE MENSAJE: Mejoras y boceto gratis" in boceto and "primera frase di quién eres" in boceto
    assert "adaptado a su sector" in boceto and "diseño webs para empresas de eventos y bodas" in boceto
    assert "Entre 50 y 120" in boceto and "boceto sin ningún compromiso" in boceto
    contacto = first_email.build_prompt(card, None, OUTREACH, "email", "", "contacto")
    assert "OBJETIVO DE ESTE MENSAJE: Contacto inicial" in contacto and "Entre 40 y 95" in contacto
