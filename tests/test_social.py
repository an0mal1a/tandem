"""Mensaje por redes (Instagram o Facebook): perfiles, formato, lint, bandeja y baja en todos los canales."""
from dataclasses import asdict

import pytest

import common
import lint_email
import sequence
import social
from crm import CRMError
from discovery import Business
from llm import Answer
from site_review import Review
from test_bandeja_libre import client_for
from test_crm import OUTREACH, setup  # noqa: F401  (setup es un fixture)

DM = ("¡Hola! Vuestro arroz negro sale en casi todas las reseñas de Google, y la carta de la web es un PDF que en el "
      "móvil cuesta leer. Soy Pablo, de Ibiza: os he apuntado cómo dejarla fácil. ¿Os lo paso?")
DM_DRAFT = f"""# Secuencia de contacto: Es Racó

Canal: instagram
Para: https://www.instagram.com/EsRaco/?hl=es
Ángulo: la carta solo está en PDF
Lector: dueño ocupado

## Mensaje por redes
{DM}

---
## Notas internas (no se envían)
- «la carta de la web es un PDF» -> [V: raw/html/home.html "carta.pdf"]
"""


def add_lead(queue, manager, name="Es Racó", phone="+34971301234", url="https://www.instagram.com/esraco/",
             links=None, email=None):
    """Por defecto: sin email, con un fijo y con Instagram como «web» de su ficha de Google."""
    business = Business(name, "Eivissa", "restauracion", source="dataforseo", source_id=name, phone=phone,
                        url=url, category="Restaurante", reviews=60)
    queue.add([business])
    review = asdict(Review("redesign", "media", "Carta en PDF.", ["La carta es un PDF."], 72))
    review.update(website="https://esraco.es", lead={"score": 72, "band": "warm", "parts": [], "notes": []},
                  scan={"emails": [], "social_links": links or []})
    queue.assess(business.key, review)
    if email:
        manager.save_contacts(business.key, [{"email": email, "kind": "corporativo",
                                              "source_url": "https://esraco.es/contacto", "how": "mailto"}])
    return business.key


# --- perfiles ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, profile", [
    ("https://www.instagram.com/CanXumeu/?hl=es", "https://www.instagram.com/canxumeu/"),
    ("instagram.com/es.raco_ibiza", "https://www.instagram.com/es.raco_ibiza/"),
    ("@esraco", "https://www.instagram.com/esraco/"),
    ("https://m.facebook.com/EsRacoIbiza/", "https://www.facebook.com/esracoibiza"),
    ("https://www.facebook.com/profile.php?id=10006", "https://www.facebook.com/10006"),
    ("https://www.facebook.com/pages/Es-Raco/123456", "https://www.facebook.com/123456"),
    ("https://www.instagram.com/p/Cx123/", ""),
    ("https://www.instagram.com/explore/tags/ibiza/", ""),
    ("https://www.facebook.com/sharer/sharer.php?u=x", ""),
    ("https://www.facebook.com/plugins/page.php", ""),
    ("https://esraco.es", ""),
    ("", ""),
])
def test_profile_normalize(raw, profile):
    assert social.normalize(raw) == profile


def test_profile_labels_chat_and_extract():
    assert social.pretty("https://www.instagram.com/esraco/") == "@esraco en Instagram"
    assert social.pretty("https://www.facebook.com/esraco") == "esraco en Facebook"
    assert social.chat_link("https://www.instagram.com/esraco/") == "https://ig.me/m/esraco"
    assert social.chat_link("https://www.facebook.com/esraco") == "https://m.me/esraco"
    assert social.network_label("https://esraco.es") == "redes"
    html = ('<a href="https://instagram.com/EsRaco">IG</a><a href="https://www.instagram.com/esraco/">otra</a>'
            '<a href="https://www.facebook.com/sharer.php?u=1">compartir</a><a href=\'https://fb.com/esraco\'>FB</a>')
    assert social.extract(html) == ["https://www.instagram.com/esraco/", "https://www.facebook.com/esraco"]


# --- formato y lint ---------------------------------------------------------------------

def test_social_draft_parses_renders_and_lints_ok():
    seq = sequence.parse(DM_DRAFT)
    assert seq.channel == "social" and seq.profile == "https://www.instagram.com/esraco/" and seq.social == DM
    assert not seq.steps and not seq.whatsapp
    result = lint_email.lint_text(DM_DRAFT, OUTREACH)
    assert result["errors"] == [] and result["warnings"] == []
    text = sequence.render_manual("social", DM, OUTREACH, "Instagram")
    assert text.startswith(DM) and text.endswith("no vuelvo a escribiros.") and "número" not in text


def test_social_lint_has_its_own_touch():
    assert lint_email.lint_social(DM, OUTREACH) == {"errors": [], "warnings": [], "hard": []}
    tags = lint_email.lint_social(DM.replace("¿Os lo paso?", "¿Os lo paso? #ibiza"), OUTREACH)
    assert any("hashtags" in e for e in tags["errors"])
    link = lint_email.lint_social(DM + " impablo.dev", OUTREACH)
    assert any("enlace" in e for e in link["hard"])
    pitch = "¡Hola! Soy Pablo, hago webs en Ibiza. Vuestra carta de la web es un PDF que en el móvil cuesta leer. ¿Os lo paso?"
    assert any("primera frase" in w for w in lint_email.lint_social(pitch, OUTREACH)["warnings"])
    assert not any("primera frase" in w for w in lint_email.lint_social(pitch, OUTREACH, intro=True)["warnings"])
    # En redes ya se ve quién escribe: no se exige «soy Pablo».
    anonymous = lint_email.lint_social(DM.replace("Soy Pablo, de Ibiza: os", "Os"), OUTREACH)
    assert not any("quién escribe" in w for w in anonymous["warnings"])
    long = lint_email.lint_social(DM + " Muy buena carta de verdad." * 4, OUTREACH)
    assert any("palabras, máximo 45" in e for e in long["errors"])
    offence = lint_email.lint_social(DM.replace("la carta de la web", "la web anticuada"), OUTREACH)
    assert offence["hard"]


# --- bandeja ----------------------------------------------------------------------------

def test_default_channel_follows_order_and_published_addresses(setup):
    queue, manager, _ = setup
    only_profile = add_lead(queue, manager)
    from_web = add_lead(queue, manager, "Can Web", url="https://canweb.es", links=["https://facebook.com/canweb"])
    mobile_and_profile = add_lead(queue, manager, "Can Movil", phone="+34612345678")
    nothing = add_lead(queue, manager, "Can Nada", url="https://cannada.es")
    assert manager.lead_profiles(only_profile) == ["https://www.instagram.com/esraco/"]
    assert manager.lead_profiles(from_web) == ["https://www.facebook.com/canweb"]
    assert manager.default_channel(only_profile) == "social"
    assert manager.default_channel(from_web) == "social"
    assert manager.default_channel(mobile_and_profile) == "whatsapp"
    assert manager.default_channel(nothing) == "email"
    manager.cfg["writer"] = {"channels": ["email", "social", "whatsapp"]}
    assert manager.default_channel(mobile_and_profile) == "social"


def test_social_draft_copy_open_and_mark_sent(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager)
    mid = manager.start_draft(lead, body=DM, note="IA", channel="social")
    thread = manager.current_thread(lead)
    msg = manager.message(mid)
    assert thread["channel"] == "social" and thread["to_addr"] == "https://www.instagram.com/esraco/"
    assert thread["source_label"] == "Instagram" and msg["kind"] == "social" and msg["subjects"] == []
    preview = manager.preview(mid)
    assert preview["link"] == "https://ig.me/m/esraco" and preview["network"] == "Instagram"
    assert preview["body"].startswith(DM) and preview["body"].endswith("escribiros.") and not preview["prefilled"]
    assert manager.lint_problems(msg) == ([], []) and manager.check_manual(msg, thread, preview["to"]) == []
    with pytest.raises(CRMError, match="Instagram"):
        manager.send(mid, lambda *a: ("<x>", "y"))
    rows = {r["id"]: r for r in manager.lead_rows()}
    assert rows[lead]["stage"] == "listo" and rows[lead]["social"] == "https://www.instagram.com/esraco/"
    assert any(d["kind"] == "social" for d in manager.outbox())
    assert any("mensaje por redes listo" in s["text"] for s in manager.suggestions())

    out = manager.mark_manual_sent(mid)
    assert out["network"] == "Instagram" and out["shown"] == "@esraco en Instagram"
    msg = manager.message(mid)
    thread = manager.current_thread(lead)
    assert msg["status"] == "sent" and msg["body"].endswith("escribiros.") and thread["status"] == "active"
    assert any("Instagram enviado desde tu cuenta" in e["detail"] for e in manager.events(lead))
    assert any("Ya le has escrito" in p for p in manager.check_manual(msg, thread, thread["to_addr"]))
    with pytest.raises(CRMError, match="Instagram"):
        manager.save_reply_draft(thread["id"], "Hola")
    manager.set_outcome(thread["id"], "sin_respuesta")
    assert {r["id"]: r for r in manager.lead_rows()}[lead]["stage"] == "cerrado"


def test_social_profile_is_validated_and_can_be_pasted(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager, url="https://esraco.es")
    mid = manager.start_draft(lead, body=DM, channel="social")
    assert manager.current_thread(lead)["to_addr"] == ""
    msg = manager.message(mid)
    assert any("perfil de Instagram o Facebook" in p for p in manager.check_manual(msg, manager.current_thread(lead), ""))
    with pytest.raises(CRMError, match="perfil"):
        manager.save_draft(mid, "https://esraco.es", "", DM)
    manager.save_draft(mid, "facebook.com/EsRaco", "", DM)
    thread = manager.current_thread(lead)
    assert thread["to_addr"] == "https://www.facebook.com/esraco" and thread["source_label"] == "Facebook"
    assert manager.preview(mid)["link"] == "https://m.me/esraco"


def test_optout_on_one_channel_blocks_every_channel(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager, phone="+34612345678", email="hola@esraco.es")
    manager.start_draft(lead, body="x", subjects=["la carta"])
    thread = manager.current_thread(lead)
    manager.set_outcome(thread["id"], "baja")
    for address in ("hola@esraco.es", "+34612345678", "https://www.instagram.com/esraco/"):
        assert manager.suppressed(address), address
    assert manager.suppressed_lead(lead)


def test_optout_blocks_a_new_channel_and_reset_undoes_it(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager, phone="+34612345678")
    mid = manager.start_draft(lead, body=DM, channel="social")
    manager.mark_manual_sent(mid)
    thread = manager.current_thread(lead)
    with manager.connect() as conn:  # p. ej. lo marcó en la conversación: «no me escribas más»
        conn.execute("UPDATE threads SET slug = 'es-raco' WHERE id = ?", (thread["id"],))
    manager.set_outcome(thread["id"], "baja")
    assert manager.suppressed("+34612345678")
    other = {"kind": "whatsapp", "body": "Hola", "thread_id": thread["id"]}
    assert any("no se le vuelve a escribir" in p for p in manager.check_manual(other, thread, "+34612345678"))
    out = manager.reset_sent("es-raco")
    assert out["suppressions"] >= 2 and not manager.suppressed("+34612345678") and not manager.suppressed_lead(lead)


def test_analysis_social_message_is_imported(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager)
    queue.start_analysis(lead, "es-raco")
    queue.finish_analysis(lead, "done", {"potential": "medio"})
    folder = common.PROSPECTS / "es-raco" / "outreach"
    folder.mkdir(parents=True)
    (folder / "secuencia-2026-11-30.md").write_text(DM_DRAFT, encoding="utf-8")
    assert manager.sync_draft(lead, "es-raco")
    thread = manager.current_thread(lead)
    msgs = manager.messages(thread["id"])
    assert thread["channel"] == "social" and thread["to_addr"] == "https://www.instagram.com/esraco/"
    assert thread["source_label"] == "Instagram" and [m["kind"] for m in msgs] == ["social"] and msgs[0]["body"] == DM


# --- redactor ---------------------------------------------------------------------------

def test_first_message_writer_for_social(setup):
    import first_email
    queue, manager, _ = setup
    lead = add_lead(queue, manager)
    card = queue.card(lead)
    prompt = first_email.build_prompt(card, None, OUTREACH, "social")
    assert "mensaje directo por Instagram para Es Racó" in prompt and "sin hashtags" in prompt
    assert "Cómo escribe Pablo por Instagram y Facebook" in prompt and "Tres asuntos" not in prompt
    assert "No digas que has visto sus publicaciones" in prompt

    class FakeLLM:
        def json(self, prompt, schema, system=""):
            assert "subjects" not in schema["properties"] and "Instagram o Facebook" in system
            return Answer({"body": DM, "fact": "carta en PDF", "note": "ok"}, "fake")

    out = first_email.draft(card, None, OUTREACH, llm=FakeLLM(), channel="social")
    assert out["subjects"] == [] and out["body"] == DM and out["channel"] == "social"


# --- web --------------------------------------------------------------------------------

def test_lead_page_prepares_and_registers_a_social_message(setup):
    queue, manager, _ = setup
    lead = add_lead(queue, manager)
    calls = []

    def drafter(card, ai, **options):
        calls.append(options)
        return {"subjects": [], "body": DM, "note": "IA (prueba): carta en PDF"}

    client, token = client_for(queue, drafter=drafter)
    page = client.get(f"/lead/{lead}").data.decode()
    assert 'value="social" checked' in page and "Se propone un mensaje por redes" in page
    assert "@esraco en Instagram" in page
    assert client.post(f"/lead/{lead}/preparar", data={"token": token, "modo": "ia"}).status_code == 303
    assert calls == [{"channel": "social", "instructions": "", "objective": ""}]
    page = client.get(f"/lead/{lead}").data.decode()
    assert "Mensaje por Instagram" in page and "Abrir en Instagram" in page and "https://ig.me/m/esraco" in page
    assert "Texto para pegar en Instagram" in page and "no deja poner el texto" in page
    assert "Instagram" in client.get("/enviar").data.decode()
    msg = manager.messages(manager.current_thread(lead)["id"])[0]
    assert client.post(f"/mensaje/{msg['id']}/enviado").status_code == 403
    response = client.post(f"/mensaje/{msg['id']}/enviado", data={"token": token}, follow_redirects=True)
    assert "Mensaje por Instagram registrado como enviado a @esraco en Instagram" in response.data.decode()
    assert manager.message(msg["id"])["status"] == "sent"
    page = client.get(f"/lead/{lead}").data.decode()
    assert "La conversación sigue en Instagram" in page and "Escribir un mensaje" not in page
    thread = manager.current_thread(lead)
    hilo = client.get(f"/hilo/{thread['id']}").data.decode()
    assert "@esraco en Instagram" in hilo and "Escribir un mensaje" not in hilo
    response = client.post(f"/hilo/{thread['id']}/sugerir", data={"token": token}, follow_redirects=True)
    assert "va por Instagram" in response.data.decode()


def test_autopilot_asks_for_a_social_message_without_email_or_mobile():
    import autopilot
    review = {"lead": {}, "scan": {"social_links": ["https://www.instagram.com/esraco/"]}}
    text = autopilot.prompt("https://esraco.es", None, review, profiles=["https://www.instagram.com/esraco/"])
    assert "Canal: instagram" in text and "playbooks/social-style.md" in text and "@esraco en Instagram" in text
    mobile = autopilot.prompt("https://esraco.es", None, review, phone="+34612345678",
                              profiles=["https://www.instagram.com/esraco/"])
    assert "Canal: whatsapp" in mobile and "Canal: instagram" not in mobile
