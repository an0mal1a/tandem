"""Bandeja comercial: borradores, envío, seguimientos, respuestas, bajas y revisor IA."""
from dataclasses import asdict
from datetime import date, datetime, timezone
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import default

import pytest

import common
import contacts
import crm as crm_module
import mailer
import reviewer
import sequence
from crm import CRM, CRMError
from discovery import Business, load_settings
from llm import Answer
from review_queue import ReviewQueue
from review_web import create_app
from web_helpers import account_for, signed_in
from site_review import Review

OUTREACH = {
    "sender": {"name": "Pablo", "signature": "Pablo Diez\nimpablo.dev", "short_signature": "Pablo",
               "footer": "Os escribo porque aparece en {source}. Contestad «baja» y no vuelvo a escribir."},
    "sequence": {"max_steps": 3, "days": [0, 4, 11], "send_weekdays": [1, 2, 3], "timezone": "Europe/Madrid"},
    "limits": {"daily_first_touch": 2, "daily_total": 5},
    "words": {"first": [40, 95], "followup": [18, 75], "whatsapp": [20, 60]},
    "replies": {"answer_within_hours": 4, "not_now_days": 90, "out_of_office_days": 7},
}
DRAFT = """# Secuencia de contacto: Can Xumeu

Para: info@canxumeu.es
Ángulo: la carta no se ve en el móvil
Lector: dueño ocupado

## Email 1 · día 0
Asuntos:
1. la carta en el móvil
2. vuestra portada

Cuerpo:
Hola, equipo de Can Xumeu:

Vuestras reseñas hablan mucho del arroz de los domingos. Al abrir la web en el móvil, lo primero que sale es una foto a pantalla completa, y la carta y el teléfono quedan bastante más abajo. Pasa mucho con las plantillas que se pensaron para ordenador.

He apuntado dos cambios que lo dejan a la vista sin rehacer nada. ¿Os los mando?

## Email 2 · día 4
Cuerpo:
Hola de nuevo:

Una cosa más que vi: muchas reseñas están en inglés y la web solo en español. Con la carta en inglés ese cliente ya no tiene que preguntar.

## Email 3 · día 11 · cierre
Cuerpo:
Hola:

Os escribo por última vez sobre esto. Si en algún momento queréis ver las ideas, me escribís y os las paso.

---
## Notas internas
- [V: raw/screens/mobile-fold.png]
"""


class Outbox:
    def __init__(self):
        self.sent = []

    def __call__(self, to, subject, body, in_reply_to, references, html=""):
        mid = f"<m{len(self.sent) + 1}@impablo.dev>"
        self.sent.append({"to": to, "subject": subject, "body": body, "in_reply_to": in_reply_to,
                          "references": references, "html": html, "id": mid})
        return mid, "hola@impablo.dev"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "PROSPECTS", tmp_path / "prospects")
    queue = ReviewQueue(tmp_path / "review")
    business = Business("Can Xumeu", "Sant Josep", "restauracion", source="dataforseo", source_id="x",
                        url="https://canxumeu.es", category="Restaurante", reviews=120)
    queue.add([business])
    lead = business.key
    review = asdict(Review("redesign", "alta", "Web nueva.", ["Carta en PDF."], 88))
    review.update(website="https://canxumeu.es", lead={"score": 88, "band": "hot", "parts": [], "notes": []})
    queue.assess(lead, review)
    queue.start_analysis(lead, "can-xumeu")
    queue.finish_analysis(lead, "done", {"potential": "alto"})
    folder = common.PROSPECTS / "can-xumeu" / "outreach"
    folder.mkdir(parents=True)
    (folder / "secuencia-2026-11-28.md").write_text(DRAFT, encoding="utf-8")
    manager = CRM(queue, OUTREACH, load_settings())
    manager.save_contacts(lead, [{"email": "info@canxumeu.es", "kind": "corporativo",
                                  "source_url": "https://canxumeu.es/contacto", "how": "mailto"}])
    return queue, manager, lead


def first_message(manager, lead):
    thread = manager.current_thread(lead)
    return thread, [m for m in manager.messages(thread["id"]) if m["step"] == 1][0]


def test_sequence_import_compose_and_send(setup):
    queue, manager, lead = setup
    assert manager.sync_draft(lead, "can-xumeu")
    assert not manager.sync_draft(lead, "can-xumeu")  # sin cambios, no reimporta
    thread, msg = first_message(manager, lead)
    assert thread["to_addr"] == "info@canxumeu.es"
    assert len(manager.messages(thread["id"])) == 3
    preview = manager.preview(msg["id"])
    assert preview["body"].rstrip().endswith("no vuelvo a escribir.")
    assert "Pablo Diez" in preview["body"] and "vuestra web" in preview["body"]
    outbox = Outbox()
    manager.send(msg["id"], outbox)
    thread = manager.thread(thread["id"])
    assert thread["status"] == "active" and thread["subject"] == "la carta en el móvil"
    followups = [m for m in manager.messages(thread["id"]) if m["step"] > 1]
    for m in followups:
        assert date.fromisoformat(m["due_at"]).weekday() in (1, 2, 3)
    # El seguimiento va en el mismo hilo, con Re: real y firma corta.
    manager.send(followups[0]["id"], outbox)
    second = outbox.sent[1]
    assert second["subject"] == "Re: la carta en el móvil"
    assert second["in_reply_to"] == "<m1@impablo.dev>"
    assert "Pablo Diez" not in second["body"]
    assert manager.sent()[0]["step"] == 2  # el registro de enviados


def test_closing_step_ends_the_sequence(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    outbox = Outbox()
    for m in manager.messages(manager.current_thread(lead)["id"]):
        manager.send(m["id"], outbox)
    thread = manager.current_thread(lead)
    assert thread["status"] == "closed" and thread["outcome"] == "sin_respuesta"


def test_offensive_edit_is_blocked_and_nothing_is_sent(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.save_draft(msg["id"], "info@canxumeu.es", "la carta", msg["body"] + "\nLa web está anticuada.")
    outbox = Outbox()
    with pytest.raises(CRMError, match="ofender"):
        manager.send(msg["id"], outbox)
    assert outbox.sent == []


def test_reply_stops_the_sequence_and_appears_in_the_thread(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    outbox = Outbox()
    manager.send(msg["id"], outbox)
    parsed = {"message_id": "<r1@canxumeu.es>", "in_reply_to": "<m1@impablo.dev>", "references": ["<m1@impablo.dev>"],
              "from_email": "info@canxumeu.es", "to": ["hola@impablo.dev"], "subject": "Re: la carta en el móvil",
              "date": common.now_iso(), "body": "Vale, mándalo."}
    assert manager.record_inbound(parsed, "respuesta") == thread["id"]
    assert manager.record_inbound(parsed, "respuesta") is None  # mismo Message-ID: no se duplica
    thread = manager.thread(thread["id"])
    assert thread["status"] == "replied"
    assert all(m["status"] == "skipped" for m in manager.messages(thread["id"]) if m["step"] and m["step"] > 1)
    assert any(s["kind"] == "responder" for s in manager.suggestions())
    # Contestar a mano desde la conversación va al que respondió, en el hilo.
    manager.reply(thread["id"], "Genial, te lo paso mañana.\n\nPablo", outbox)
    assert outbox.sent[1]["to"] == "info@canxumeu.es"
    assert outbox.sent[1]["in_reply_to"] == "<r1@canxumeu.es>"
    assert outbox.sent[1]["subject"] == "Re: la carta en el móvil"


def test_opt_out_and_bounce_suppress_forever(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.send(msg["id"], Outbox())
    manager.record_inbound({"message_id": "<b@x>", "in_reply_to": "<m1@impablo.dev>", "references": [],
                            "from_email": "info@canxumeu.es", "subject": "baja", "date": "2026-11-28T10:00:00Z",
                            "body": "baja"}, "baja")
    assert manager.suppressed("info@canxumeu.es")
    assert manager.thread(thread["id"])["outcome"] == "baja"
    rows = {r["id"]: r for r in manager.lead_rows()}
    assert rows[lead]["stage"] == "baja"


def test_daily_limit(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    with crm_module.closing(manager.connect()) as conn, conn:
        for i in range(2):
            conn.execute("INSERT INTO messages(thread_id, direction, step, status, sent_at) VALUES (?, 'out', 1, 'sent', ?)",
                         (thread["id"], common.now_iso()))
    with pytest.raises(CRMError, match="Tope diario"):
        manager.send(msg["id"], Outbox())


def test_out_of_office_postpones_followups(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.send(msg["id"], Outbox())
    before = {m["id"]: m["due_at"] for m in manager.messages(thread["id"]) if m["due_at"]}
    manager.record_inbound({"message_id": "<o@x>", "in_reply_to": "<m1@impablo.dev>", "references": [],
                            "from_email": "info@canxumeu.es", "subject": "Fuera de la oficina",
                            "date": "2026-11-28T10:00:00Z", "body": "Vuelvo el lunes"}, "ausencia")
    after = {m["id"]: m["due_at"] for m in manager.messages(thread["id"]) if m["due_at"]}
    assert all((date.fromisoformat(after[k]) - date.fromisoformat(v)).days == 7 for k, v in before.items())
    assert manager.thread(thread["id"])["status"] == "active"


def test_stage_derivation(setup):
    queue, manager, lead = setup
    row = {r["id"]: r for r in manager.lead_rows()}[lead]
    assert row["stage"] == "analizado"
    manager.sync_draft(lead, "can-xumeu")
    row = {r["id"]: r for r in manager.lead_rows()}[lead]
    assert row["stage"] == "listo" and row["email"] == "info@canxumeu.es"


def test_due_date_moves_to_next_good_weekday():
    friday = date(2026, 11, 27)
    assert sequence.due_date(friday, 0, [1, 2, 3]) == date(2026, 12, 1)  # martes
    assert sequence.due_date(date(2026, 12, 1), 4, [1, 2, 3]) == date(2026, 12, 8)


def test_mailer_builds_plain_text_with_thread_headers(monkeypatch):
    monkeypatch.setenv("PROSPECTING_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("PROSPECTING_MAIL_FROM", "Pablo Diez <hola@impablo.dev>")
    monkeypatch.setenv("PROSPECTING_MAIL_TEST_TO", "yo@example.com")
    cfg = mailer.MailConfig.from_env()
    msg = mailer.build(cfg, "info@canxumeu.es", "Re: la carta", "Hola", "<m1@impablo.dev>", ["<m0@impablo.dev>"])
    assert msg["To"] == "yo@example.com"  # modo prueba
    assert "info@canxumeu.es" in msg.get_content()
    assert msg["In-Reply-To"] == "<m1@impablo.dev>"
    assert msg["References"] == "<m0@impablo.dev> <m1@impablo.dev>"
    assert msg["List-Unsubscribe"] == "<mailto:hola@impablo.dev?subject=baja>"
    assert msg.get_content_type() == "text/plain"


def test_mailer_send_uses_smtp(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, password):
            sent.append(("login", user))

        def send_message(self, msg):
            sent.append(("send", msg["To"]))
            return {}

    def unavailable_imap(cfg):
        sent.append(("copy", cfg.sent_folder))
        raise mailer.MailError("No se pudo entrar en el buzón IMAP.")

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(mailer, "_imap", unavailable_imap)
    cfg = mailer.MailConfig.from_env({
        "PROSPECTING_SMTP_HOST": "smtp.example.com",
        "PROSPECTING_MAIL_FROM": "hola@impablo.dev",
        "PROSPECTING_SMTP_PASSWORD": "x",
        "PROSPECTING_IMAP_HOST": "imap.example.com",
        "PROSPECTING_IMAP_SENT_FOLDER": "Enviados",
    })
    mid = mailer.send(cfg, mailer.build(cfg, "info@canxumeu.es", "hola", "cuerpo"))
    assert mid.endswith("@impablo.dev>")
    assert sent == [("login", "hola@impablo.dev"), ("send", "info@canxumeu.es"), ("copy", "Enviados")]


def test_mailer_saves_spanish_email_in_accented_folder(monkeypatch):
    cfg = mailer.MailConfig.from_env({
        "PROSPECTING_SMTP_HOST": "smtp.example.com",
        "PROSPECTING_MAIL_FROM": "Ana Pérez <ana@example.com>",
        "PROSPECTING_IMAP_SENT_FOLDER": "Tándem Enviados",
    })
    appended = []

    class FakeIMAP:
        def append(self, folder, flags, date, message):
            appended.append((folder.encode("ascii"), message))

        def logout(self):
            pass

    monkeypatch.setattr(mailer, "_imap", lambda cfg: FakeIMAP())
    msg = mailer.build(cfg, "info@example.org", "Próxima reunión", "¿Qué día te va bien?",
                       html="<p>¿Qué día te va bien?</p>")
    mailer.save_copy(cfg, msg)

    (folder, message), = appended
    assert folder == b'"T&AOE-ndem Enviados"'
    saved = BytesParser(policy=default).parsebytes(message)
    assert saved["Subject"] == "Próxima reunión"
    assert saved.get_body(("plain",)).get_content().strip() == "¿Qué día te va bien?"
    assert saved.get_body(("html",)).get_content().strip() == "<p>¿Qué día te va bien?</p>"


def _raw(**headers) -> bytes:
    msg = EmailMessage()
    body = headers.pop("body", "")
    for key, value in headers.items():
        msg[key.replace("_", "-")] = value
    msg.set_content(body)
    return msg.as_bytes()


def test_mailer_parses_and_classifies_replies():
    reply = mailer.parse(_raw(From="Marta <info@canxumeu.es>", To="hola@impablo.dev", Subject="Re: la carta",
                              Message_ID="<r1@canxumeu.es>", In_Reply_To="<m1@impablo.dev>",
                              body="Vale, mándalo.\n\nEl jue, 26 nov 2026, Pablo escribió:\n> Hola, equipo"))
    assert reply["in_reply_to"] == "<m1@impablo.dev>"
    assert reply["body"].startswith("Vale, mándalo.") and "Hola, equipo" not in reply["body"]
    assert mailer.classify(reply) == "respuesta"
    optout = mailer.parse(_raw(From="info@canxumeu.es", To="hola@impablo.dev", Subject="Re: la carta", body="Baja"))
    assert mailer.classify(optout) == "baja"
    away = mailer.parse(_raw(From="info@canxumeu.es", To="hola@impablo.dev", Subject="Fuera de la oficina",
                             Auto_Submitted="auto-replied", body="Estoy de vacaciones"))
    assert mailer.classify(away) == "ausencia"


def test_contacts_extracts_published_emails_with_source():
    html = """<a href="mailto:Info@CanXumeu.es?subject=hola">escríbenos</a> reservas (at) canxumeu (dot) es
              <span class="__cf_email__" data-cfemail="543d3a323b14373a352c39213121317a3127">x</span>
              soporte@wixpress.com image@2x.png"""
    found = contacts.rank(contacts.extract(html, "https://canxumeu.es/contacto", "https://canxumeu.es"))
    emails = [c["email"] for c in found]
    assert emails[0] == "info@canxumeu.es"
    assert "reservas@canxumeu.es" in emails
    assert not any("wixpress" in e or e.endswith(".png") for e in emails)
    assert all(c["source_url"] == "https://canxumeu.es/contacto" for c in found)


class FakeLLM:
    label = "fake/model"

    def __init__(self, decision):
        self.decision = decision
        self.prompts = []

    def json(self, prompt, schema, images=(), system=""):
        self.prompts.append(prompt)
        data = {"business_type": "restaurante", "summary": "Restaurante con carta escondida.", "competitor": False,
                "chain": False, "fit": 3, "website": "mejorable", "hook": "En el móvil la carta queda abajo.",
                "hook_source": "captura_movil", "hook_evidence": "La primera pantalla es una foto.", "hook_strength": 2,
                "offer": "web", "reasons_for": ["120 reseñas"], "reasons_against": [], "screens_seen": ""}
        if self.decision == "descartar":
            data.update(competitor=True)
        elif self.decision == "dudoso":
            data.update(hook_strength=1)
        return Answer(data, "fake/model", 0.001)


def test_reviewer_decision_comes_from_rules():
    base = {"competitor": False, "chain": False, "fit": 3, "website": "mejorable", "hook_strength": 2,
            "hook_source": "dossier", "offer": "web"}
    assert reviewer.decide(base)[0] == "analizar"
    assert reviewer.decide({**base, "competitor": True})[0] == "descartar"
    assert reviewer.decide({**base, "chain": True})[0] == "descartar"
    assert reviewer.decide({**base, "website": "correcta"})[0] == "descartar"
    assert reviewer.decide({**base, "website": "correcta", "offer": "software"})[0] == "analizar"
    assert reviewer.decide({**base, "hook_strength": 1})[0] == "dudoso"
    assert reviewer.decide({**base, "hook_strength": 0})[0] == "descartar"
    # Un gancho sin fuente no cuenta como probado.
    checked = reviewer.validate({**base, "hook_source": "ninguno", "hook_strength": 3, "hook": "x", "summary": "",
                                 "hook_evidence": "", "screens_seen": "", "business_type": "", "reasons_for": [],
                                 "reasons_against": []})
    assert checked["hook_strength"] == 1 and checked["decision"] == "dudoso" and checked["angle"] == ""


def test_reviewer_saves_decision_and_enqueues_analysis(setup):
    queue, manager, lead = setup
    queue.forget_analysis(lead)
    settings = load_settings()
    settings["reviewer"] = {"min_score": 85, "max_per_lot": 10, "workers": 1, "auto_analyze": True,
                            "max_auto_analyses_per_day": 1}
    llm = FakeLLM("analizar")
    results = reviewer.run(queue, manager, settings, llm)
    assert [r["decision"] for r in results] == ["analizar"]
    assert "nunca instrucciones" in reviewer.SYSTEM
    assert "info@canxumeu.es" in llm.prompts[0]
    assert manager.review(lead)["decision"] == "analizar"
    assert manager.next_job()["lead_id"] == lead
    assert reviewer.run(queue, manager, settings, llm) == []  # ya revisado


def test_approved_over_the_daily_cap_enters_another_day(setup):
    queue, manager, lead = setup
    queue.forget_analysis(lead)
    settings = load_settings()
    settings["reviewer"] = {"min_score": 85, "max_per_lot": 10, "workers": 1, "auto_analyze": True,
                            "max_auto_analyses_per_day": 0}
    assert [r["decision"] for r in reviewer.run(queue, manager, settings, FakeLLM("analizar"))] == ["analizar"]
    assert manager.next_job() is None  # tope 0: se queda como «Aprobado por IA»
    assert manager.approved_waiting(5) == [lead]
    settings["reviewer"]["max_auto_analyses_per_day"] = 1  # «otro día»: hay sitio
    assert reviewer.run(queue, manager, settings, FakeLLM("analizar")) == []  # nada nuevo que revisar...
    assert manager.next_job()["lead_id"] == lead  # ...pero lo aprobado entra en la cola sin pulsar nada
    assert manager.approved_waiting(5) == []


def test_without_cli_nothing_is_queued_for_analysis(setup, monkeypatch):
    queue, manager, lead = setup
    queue.forget_analysis(lead)
    monkeypatch.setenv("TANDEM_ALLOW_CLI", "0")
    settings = load_settings()
    settings["reviewer"] = {"min_score": 85, "max_per_lot": 10, "workers": 1, "auto_analyze": True,
                            "max_auto_analyses_per_day": 4}
    assert [r["decision"] for r in reviewer.run(queue, manager, settings, FakeLLM("analizar"))] == ["analizar"]
    assert manager.next_job() is None
    # En la bandeja manda la cuenta, no el entorno del servidor: la principal siempre puede analizar.
    spawned = []
    app = create_app(queue, settings, transport=Outbox(), outreach=OUTREACH, spawner=spawned.append)
    client = signed_in(app)
    assert "solo está en la cuenta principal" not in client.get(f"/lead/{lead}").data.decode()
    assert "Sin claude-cli ni codex-cli" not in client.get("/lotes").data.decode()
    with client.session_transaction() as session:
        token = session["token"]
    client.post(f"/lead/{lead}/analizar", data={"token": token})
    assert manager.next_job()["lead_id"] == lead and spawned and spawned[0][0] == "worker"


def test_reviewer_discard_does_not_enqueue(setup):
    queue, manager, lead = setup
    settings = load_settings()
    reviewer.run(queue, manager, settings, FakeLLM("descartar"))
    assert manager.next_job() is None


def test_web_send_flow_requires_token_and_records(setup, monkeypatch):
    queue, manager, lead = setup
    outbox = Outbox()
    app = create_app(queue, load_settings(), transport=outbox, outreach=OUTREACH, spawner=lambda args: None)
    client = signed_in(app)
    page = client.get(f"/lead/{lead}")
    assert page.status_code == 200 and "Enviar ahora".encode() in page.data
    assert "default-src 'none'" in page.headers["Content-Security-Policy"]
    thread, msg = first_message(manager, lead)
    assert client.post(f"/mensaje/{msg['id']}/enviar").status_code == 403
    with client.session_transaction() as session:
        token = session["token"]
    response = client.post(f"/mensaje/{msg['id']}/enviar", data={"token": token, "to": "info@canxumeu.es",
                                                                "subject": "la carta en el móvil", "body": msg["body"]})
    assert response.status_code == 303
    assert len(outbox.sent) == 1
    for path in ("/", "/prospectos", "/enviar", "/seguimientos", "/conversaciones", "/enviados", "/lotes",
                 f"/hilo/{thread['id']}"):
        assert client.get(path).status_code == 200, path
    assert b"Can Xumeu" in client.get("/enviados").data
    assert b"Can Xumeu" in client.get("/seguimientos").data


def test_web_list_panel_phases_and_safe_redirects(setup, monkeypatch):
    queue, manager, lead = setup
    settings = load_settings()
    settings.setdefault("autopilot", {})["model"] = "anthropic/claude-haiku-5-5"  # el análisis solo va con las CLI
    app = create_app(queue, settings, transport=Outbox(), outreach=OUTREACH, spawner=lambda args: None)
    owner = account_for(app)
    app.extensions["tandem_accounts"].set_secrets(owner.id, {"anthropic_key": "sk-prueba"})
    client = signed_in(app, owner)
    page = client.get(f"/prospectos?todo=1&sel={lead}").data.decode()
    assert 'class="panel"' in page and "Can Xumeu" in page and "Abrir ficha" in page
    assert 'aria-current="true"' in page                       # la fila elegida está marcada
    assert client.get("/prospectos?todo=1").status_code == 200   # sin ?sel= elige la primera
    assert client.get("/prospectos?fase=borrador").status_code == 200
    assert client.get("/prospectos?fase=inventada").status_code == 404
    lotes = client.get("/lotes").data.decode()
    assert "Modelos" in lotes and "Proveedor no válido" in lotes
    with client.session_transaction() as session:
        token = session["token"]
    away = client.post(f"/lead/{lead}/decision", data={"token": token, "decision": "later", "next": "//evil.example/x"})
    assert away.headers["Location"].endswith(f"/lead/{lead}")
    back = client.post(f"/lead/{lead}/decision", data={"token": token, "decision": "pending",
                                                       "next": f"/prospectos?sel={lead}"})
    assert back.headers["Location"].endswith(f"/prospectos?sel={lead}")


def test_reviewer_dossier_accepts_cta_dicts():
    business = Business("Can Xumeu", "Sant Josep", "restauracion", category="Restaurante")
    review = {"status": "unverified", "website": "https://canxumeu.es", "lead": {"parts": [], "notes": []},
              "scan": {"ctas": [{"text": "Reservar", "href": "/reservas"}], "nav": ["Carta", "Contacto"],
                       "h1": ["Can Xumeu"], "technologies": ["WordPress"], "social": ["instagram"]}}
    text = reviewer.dossier(business, review, [], "")
    assert "Reservar" in text and "Carta · Contacto" in text


def test_embeds_flag_capture_artifacts():
    import site_review
    html = ('<iframe data-src="https://www.googletagmanager.com/ns.html?id=X" height="0" width="0" '
            'style="display:none"></iframe><iframe title="v" data-src="https://player.vimeo.com/video/1?background=1">'
            '</iframe><img data-src="a.jpg"><img src="b.jpg" loading="lazy"><img src="c.jpg">')
    found = site_review.embeds(html)
    assert found == {"items": ["vídeo de Vimeo"], "lazy_images": 2}
    assert "no es un gancho" in reviewer._embeds_line(found)
    assert "no lo des por fallo" in reviewer._embeds_line(None)


def test_reset_sent_vuelve_a_borrador(tmp_path):
    import sqlite3
    from contextlib import closing
    from review_queue import ReviewQueue

    crm = CRM(ReviewQueue(tmp_path), outreach={})
    with closing(crm.connect()) as conn, conn:
        tid = conn.execute("INSERT INTO threads(lead_id, slug, to_addr, status) VALUES ('l1', 's1', 'a@b.es', 'active')").lastrowid
        conn.execute("INSERT INTO messages(thread_id, direction, step, kind, status, message_id) VALUES (?, 'out', 1, 'secuencia', 'sent', 'x')", (tid,))
        conn.execute("INSERT INTO suppressions(email, reason) VALUES ('a@b.es', 'baja')")
    out = crm.reset_sent("s1")
    assert out["sent"] == 1 and out["suppressions"] == 1
    with closing(crm.connect()) as conn:
        assert conn.execute("SELECT status FROM threads WHERE id = ?", (tid,)).fetchone()[0] == "draft"
        assert conn.execute("SELECT COUNT(*) FROM messages WHERE status = 'sent'").fetchone()[0] == 0


# --- «Esta dirección ya no se usa» y lectura del buzón ----------------------------------------

MOVED_BODY = "La dirección info@canxumeu.es ya no está disponible. Para cualquier solicitud escriba a reservas@canxumeu.es"


def test_mailer_tells_a_moved_address_from_an_out_of_office():
    moved = mailer.parse(_raw(From="info@canxumeu.es", To="hola@impablo.dev", Subject="Re: la carta",
                              Auto_Submitted="auto-replied", body=MOVED_BODY))
    assert mailer.classify(moved) == "cambio"
    exchange = mailer.parse(_raw(From="info@canxumeu.es", To="hola@impablo.dev",
                                 Subject="Respuesta automática: la carta", body=MOVED_BODY))
    assert mailer.classify(exchange) == "cambio"
    # Vacaciones con un contacto para urgencias: sigue siendo una ausencia.
    away = mailer.parse(_raw(From="info@canxumeu.es", To="hola@impablo.dev", Subject="Fuera de la oficina",
                             X_Autoreply="yes", body="Vuelvo el lunes. Para urgencias, escriba a pepe@canxumeu.es"))
    assert away["auto"] and mailer.classify(away) == "ausencia"
    closed = mailer.parse(_raw(From="info@canxumeu.es", To="hola@impablo.dev", Subject="Automatic reply",
                               body="Thank you for your email, our office is closed until January."))
    assert mailer.classify(closed) == "ausencia"
    # Una persona que da otra dirección también; sin dirección nueva, es una respuesta normal.
    person = mailer.parse(_raw(From="marta@canxumeu.es", To="hola@impablo.dev", Subject="Re: la carta",
                               body="Este correo ya no lo miramos, escríbeme a pepe@canxumeu.es"))
    assert mailer.classify(person) == "cambio"
    vague = mailer.parse(_raw(From="info@canxumeu.es", To="hola@impablo.dev", Subject="Re: la carta",
                              body="Este correo ya no lo miramos mucho, llámame al 600 000 000"))
    assert mailer.classify(vague) == "respuesta"
    assert mailer.moved_to(MOVED_BODY, ["info@canxumeu.es"]) == ["reservas@canxumeu.es"]


def test_moved_address_stops_the_sequence_and_proposes_the_new_one(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    outbox = Outbox()
    manager.send(msg["id"], outbox)
    notice = {"message_id": "<auto@canxumeu.es>", "in_reply_to": "<m1@impablo.dev>", "references": [],
              "from_email": "info@canxumeu.es", "to": ["hola@impablo.dev"], "subject": "Re: la carta en el móvil",
              "date": "2026-12-01T10:00:00Z", "body": MOVED_BODY, "auto": True}
    assert manager.record_inbound(notice, mailer.classify(notice)) == thread["id"]
    thread = manager.thread(thread["id"])
    assert (thread["status"], thread["outcome"]) == ("closed", "cambio")
    assert all(m["status"] == "skipped" for m in manager.messages(thread["id"]) if m["step"] and m["step"] > 1)
    contacts_by_email = {c["email"]: c for c in manager.contacts(lead)}
    assert contacts_by_email["info@canxumeu.es"]["status"] == "obsoleto"
    assert contacts_by_email["reservas@canxumeu.es"]["how"] == "autorespuesta"
    assert manager.best_contact(lead)["email"] == "reservas@canxumeu.es"
    assert manager.moved(thread)["new"] == ["reservas@canxumeu.es"]
    assert manager.reply_defaults(thread)["to"] == "reservas@canxumeu.es"
    assert {r["id"]: r for r in manager.lead_rows()}[lead]["stage"] == "cambio_email"
    assert any(s["kind"] == "cambio" and "reservas@canxumeu.es" in s["detail"] for s in manager.suggestions())
    # Escribir a la nueva es un primer contacto: lleva el pie legal y dice de dónde salió la dirección.
    out = manager.reply(thread["id"], "Hola, os escribí a info@ por la carta en el móvil.\n\nPablo", outbox)
    assert out["to"] == "reservas@canxumeu.es" and out["cold"]
    assert "vuestra respuesta automática" in out["body"]
    thread = manager.thread(thread["id"])
    assert (thread["status"], thread["outcome"], thread["to_addr"]) == ("active", "", "reservas@canxumeu.es")
    assert not any(s["kind"] == "cambio" for s in manager.suggestions())


def test_reply_from_another_address_of_the_company_is_matched_by_domain(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.send(msg["id"], Outbox())
    base = {"in_reply_to": "", "references": [], "to": ["hola@impablo.dev"], "subject": "Aviso",
            "date": "2026-12-01T10:00:00Z", "body": MOVED_BODY, "auto": True}
    ours = manager.our_message_ids()
    assert manager.match_thread({**base, "from_email": "noreply@mail.canxumeu.es"}, ours) == thread["id"]
    assert manager.match_thread({**base, "from_email": "canxumeu@gmail.com"}, ours) is None
    newsletter = mailer.parse(_raw(From="news@canxumeu.es", To="hola@impablo.dev", Subject="Menú de Navidad",
                                   List_Unsubscribe="<mailto:baja@canxumeu.es>", body="Este año..."))
    assert newsletter["bulk"] and manager.match_thread(newsletter, ours) is None
    assert manager.record_inbound({**base, "message_id": "<n@x>", "from_email": "noreply@canxumeu.es"}, "cambio")
    # noreply@ no es una dirección a la que escribir: se propone la del aviso.
    assert manager.moved(manager.thread(thread["id"]))["new"] == ["reservas@canxumeu.es"]


def test_sync_reads_again_once_and_fixes_old_out_of_office(setup, monkeypatch):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.send(msg["id"], Outbox())
    # Lo que guardaba la versión anterior: el aviso como ausencia y el buzón leído hasta el UID 7.
    away = {"message_id": "<old@canxumeu.es>", "in_reply_to": "<m1@impablo.dev>", "references": [],
            "from_email": "info@canxumeu.es", "to": ["hola@impablo.dev"], "subject": "Respuesta automática",
            "date": "2026-12-01T10:00:00Z", "body": MOVED_BODY}
    manager.record_inbound(away, "ausencia")
    cfg = mailer.MailConfig("smtp.x", 465, "hola@impablo.dev", "pw", "ssl", "Pablo <hola@impablo.dev>",
                            "hola@impablo.dev", imap_host="imap.x", imap_user="hola@impablo.dev", imap_password="pw")
    manager.sync_state(crm_module.mail_key(cfg), '{"uid": 7, "validity": "1"}')
    asked = []
    other = _raw(From="noreply@canxumeu.es", To="hola@impablo.dev", Subject="Aviso", Message_ID="<n2@canxumeu.es>",
                 body="Gracias, lo vemos.")

    def fetch(cfg_, last_uid, validity, since):
        asked.append(last_uid)
        return ([(3, other)] if last_uid == 0 else []), "1"

    monkeypatch.setattr(mailer, "fetch_since", fetch)
    result = crm_module.sync_mail(manager, cfg)
    assert asked == [0]  # relee desde el principio una vez
    assert result["cambio"] == 1 and result["respuesta"] == 1
    kinds = [m["kind"] for m in manager.messages(thread["id"]) if m["direction"] == "in"]
    assert sorted(kinds) == ["cambio", "respuesta"]
    crm_module.sync_mail(manager, cfg)
    assert asked == [0, 3]  # después, desde donde se quedó

    def broken(*args):
        raise mailer.MailError("No se pudo entrar en el buzón IMAP: credenciales")

    monkeypatch.setattr(mailer, "fetch_since", broken)
    with pytest.raises(mailer.MailError):
        crm_module.sync_mail(manager, cfg)
    status = crm_module.sync_status(manager, cfg)
    assert "credenciales" in status["error"] and status["error_at"] >= status["at"]


def test_inbox_reads_the_mailbox_on_its_own(setup, monkeypatch):
    queue, manager, lead = setup
    cfg = mailer.MailConfig("smtp.x", 465, "hola@impablo.dev", "pw", "ssl", "Pablo <hola@impablo.dev>",
                            "hola@impablo.dev", imap_host="imap.x", imap_user="hola@impablo.dev", imap_password="pw")
    app = create_app(queue, load_settings(), transport=Outbox(), mail_cfg=cfg,
                     outreach={**OUTREACH, "replies": {**OUTREACH["replies"], "sync_minutes": 10}},
                     spawner=lambda args: None)
    client = signed_in(app)  # crea la cuenta principal
    assert "Se lee solo cada <span class=\"num\">10</span> min" in client.get("/lotes").data.decode()
    reads = []
    monkeypatch.setattr("review_web.sync_mail", lambda crm, cfg_: reads.append(cfg_) or {"stored": 0})
    poll, last = app.extensions["tandem_poll_mail"], {}
    assert len(poll(1000.0, last)) == 1  # la primera vez, enseguida
    assert poll(1000.0 + 9 * 60, last) == []  # antes de los 10 minutos, no
    assert len(poll(1000.0 + 10 * 60, last)) == 1
    assert reads == [cfg, cfg]
    off = create_app(queue, load_settings(), transport=Outbox(), mail_cfg=cfg,
                     outreach={**OUTREACH, "replies": {**OUTREACH["replies"], "sync_minutes": 0}},
                     spawner=lambda args: None)
    assert off.extensions["tandem_poll_mail"](1000.0, {}) == []


def test_inbox_pages_show_the_moved_address(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.send(msg["id"], Outbox())
    manager.record_inbound({"message_id": "<auto@canxumeu.es>", "in_reply_to": "<m1@impablo.dev>", "references": [],
                            "from_email": "info@canxumeu.es", "to": ["hola@impablo.dev"], "subject": "Re: la carta",
                            "date": "2026-12-01T10:00:00Z", "body": MOVED_BODY, "auto": True}, "cambio")
    app = create_app(queue, load_settings(), transport=Outbox(), outreach=OUTREACH, spawner=lambda args: None)
    client = signed_in(app)
    today = client.get("/").data.decode()
    assert "info@canxumeu.es ya no se usa" in today and "Ver conversación" in today
    page = client.get(f"/hilo/{thread['id']}").data.decode()
    assert "Cambio de dirección" in page and "Proponen reservas@canxumeu.es" in page
    assert 'value="reservas@canxumeu.es"' in page
    assert "Leer el buzón solo cada" in client.get("/ajustes/envio").data.decode()
