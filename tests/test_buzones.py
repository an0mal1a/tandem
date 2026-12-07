"""Varios buzones: las conversaciones nuevas se reparten entre los activos, cada conversación sigue con
el suyo y un buzón pausado solo sigue las que ya tiene."""
import itertools
import os
import shutil
import sqlite3
from dataclasses import asdict

import common
import mailer
import pytest
import review_web
import settings_store
import yaml
from crm import CRM, CRMError
from discovery import Business, load_settings
from site_review import Review
from test_accounts import app_and_queue, user  # noqa: F401  (app_and_queue es un fixture)
from test_crm import OUTREACH, Outbox, first_message, setup  # noqa: F401  (setup es un fixture)
from web_helpers import account_for, signed_in, token_of

UNO, DOS = "hola@impablo.dev", "pablo@ibizaweb.es"
CFG = {**OUTREACH, "limits": {"daily_first_touch": 20, "daily_total": 50}}
BODY = ("Hola, equipo de {name}:\n\nSoy Pablo y diseño webs para restaurantes de Ibiza. He visto vuestra carta en la "
        "web: es un PDF y, desde el móvil, cuesta leer los platos sin ampliar. Con un cliente que decide rápido, eso "
        "puede costaros alguna reserva.\n\nHe pensado una carta ligera que se lea bien en el teléfono. Si os interesa, "
        "os mando un boceto en menos de 48 horas, sin ningún compromiso. ¿Os lo envío?")


IDS = itertools.count(1)


class Boxes:
    """Como review_web.Mailboxes, pero solo apunta lo que enviaría y desde qué buzón."""

    def __init__(self, *senders):
        self.senders = list(senders)
        self.sent = []

    def __call__(self, to, subject, body, in_reply_to, references, html="", attachments=(), sender=""):
        sender = sender or self.senders[0]
        mid = f"<b{next(IDS)}@ibizaweb.es>"
        self.sent.append({"to": to, "sender": sender, "in_reply_to": in_reply_to, "id": mid})
        return mid, sender


def add_lead(queue, manager, name: str, domain: str) -> tuple[int, int]:
    """Un negocio con su primer email preparado en la bandeja. Devuelve (conversación, mensaje)."""
    business = Business(name, "Eivissa", "restauracion", source="dataforseo", source_id=domain,
                        url=f"https://{domain}", category="Restaurante", reviews=40)
    queue.add([business])
    review = asdict(Review("redesign", "media", "Web vieja.", ["La carta es un PDF."], 70))
    review.update(website=f"https://{domain}", lead={"score": 70, "band": "warm", "parts": [], "notes": []})
    queue.assess(business.key, review)
    manager.save_contacts(business.key, [{"email": f"hola@{domain}", "kind": "corporativo",
                                          "source_url": f"https://{domain}/contacto", "how": "mailto"}])
    message_id = manager.start_draft(business.key, subjects=["la carta en el móvil"], body=BODY.format(name=name))
    return manager.message(message_id)["thread_id"], message_id


@pytest.fixture
def three(setup):
    queue, _, _ = setup
    manager = CRM(queue, {**CFG}, load_settings())
    leads = [add_lead(queue, manager, name, domain) for name, domain in
             (("Sa Punta", "sapunta.es"), ("Es Racó", "esraco.es"), ("Cala Bonita", "calabonita.es"))]
    return manager, leads


def test_mailer_reads_numbered_mailboxes_without_mixing_credentials():
    env = {"PROSPECTING_SMTP_HOST": "smtp.uno.es", "PROSPECTING_MAIL_FROM": "Pablo <hola@uno.es>",
           "PROSPECTING_SMTP_PASSWORD": "pw1", "PROSPECTING_IMAP_HOST": "imap.uno.es",
           "PROSPECTING_MAIL_TEST_TO": "yo@prueba.es",
           "PROSPECTING_MAIL_FROM_2": "Pablo <Pablo@Dos.es>", "PROSPECTING_SMTP_HOST_2": "smtp.dos.es",
           "PROSPECTING_SMTP_SECURITY_2": "starttls", "PROSPECTING_SMTP_USER_2": "",
           "PROSPECTING_MAIL_FROM_3": "Otro <hola@uno.es>", "PROSPECTING_SMTP_HOST_3": "smtp.tres.es",
           "PROSPECTING_MAIL_FROM_4": "Cuatro <x@cuatro.es>", "PROSPECTING_SMTP_HOST_4": "smtp.cuatro.es",
           "PROSPECTING_SMTP_PORT_4": "abc"}
    configs, errors = mailer.mailboxes(env)
    assert [c.from_email for c in configs] == ["hola@uno.es", "pablo@dos.es"]
    first, second = configs
    assert first.can_receive and first.number == 1
    # El buzón 2 solo usa lo suyo: ni la contraseña ni el IMAP del 1.
    assert second.smtp_password == "" and second.imap_host == "" and not second.can_receive
    assert second.smtp_port == 587 and second.smtp_user == "Pablo@Dos.es" and second.number == 2
    assert second.test_to == "yo@prueba.es"  # el modo prueba vale para todos los buzones
    assert any(e.startswith("Buzón 3:") and "hola@uno.es" in e for e in errors)
    assert any(e.startswith("Buzón 4:") and "PROSPECTING_SMTP_PORT_4" in e for e in errors)
    assert mailer.mailboxes({}) == ([], [])


def test_new_conversations_rotate_and_each_keeps_its_mailbox(three):
    manager, ((a, ma), (b, mb), (c, mc)) = three
    boxes = Boxes(UNO, DOS)
    for message_id in (ma, mb, mc):
        manager.send(message_id, boxes)
    # El que menos ha enviado hoy; a igualdad, el primero.
    assert [s["sender"] for s in boxes.sent] == [UNO, DOS, UNO]
    assert [manager.thread(t)["sender"] for t in (a, b, c)] == [UNO, DOS, UNO]
    # Una conversación empezada sigue con el suyo aunque el otro buzón vaya más descargado.
    manager.reply(b, "Hola de nuevo, ¿pudisteis verlo?", boxes)
    manager.reply(b, "Os dejo también el enlace de la carta.", boxes)
    assert [s["sender"] for s in boxes.sent[3:]] == [DOS, DOS]
    assert manager.sender_choice(manager.thread(b), boxes.senders) == {"locked": DOS}
    assert any("Desde pablo@ibizaweb.es." in e["detail"] for e in manager.events(limit=10))
    assert manager.own_addresses() == {UNO, DOS}
    assert manager.mailbox_stats()[DOS] == {"today": 3, "open": 1}


def test_paused_mailbox_only_follows_its_conversations(three):
    manager, ((a, ma), (_, mb), (_, mc)) = three
    boxes = Boxes(UNO, DOS)
    manager.send(ma, boxes)  # sale del 1
    manager.cfg["mailboxes"] = {"paused": [UNO.upper()]}
    manager.send(mb, boxes)
    manager.send(mc, boxes)
    assert [s["sender"] for s in boxes.sent] == [UNO, DOS, DOS]  # las nuevas, solo desde el activo
    manager.reply(a, "Hola de nuevo, ¿pudisteis verlo?", boxes)
    assert boxes.sent[-1]["sender"] == UNO  # el pausado sigue con las suyas
    # Con todos pausados no empieza ninguna conversación nueva, ni «sin restricciones».
    manager.cfg["mailboxes"] = {"paused": [UNO, DOS]}
    _, md = add_lead(manager.queue, manager, "Can Pep", "canpep.es")
    with pytest.raises(CRMError, match="Todos tus buzones están pausados"):
        manager.send(md, boxes, force=True)
    choice = manager.sender_choice(manager.thread(manager.message(md)["thread_id"]), boxes.senders)
    assert choice["options"] == [] and choice["auto"] == ""


def test_chosen_mailbox_before_the_first_email_and_never_after(three):
    manager, ((a, ma), _, _) = three
    boxes = Boxes(UNO, DOS)
    assert manager.sender_choice(manager.thread(a), boxes.senders) == {
        "missing": "", "options": [UNO, DOS], "chosen": "", "auto": UNO, "paused": ""}
    assert manager.set_sender(a, DOS, boxes.senders)
    assert manager.sender_choice(manager.thread(a), boxes.senders)["chosen"] == DOS
    manager.send(ma, boxes)
    assert boxes.sent[-1]["sender"] == DOS  # el elegido, aunque al 1 le tocaba
    with pytest.raises(CRMError, match="no cambia de buzón"):
        manager.set_sender(a, UNO, boxes.senders)
    # Un buzón pausado no se puede elegir para una conversación nueva.
    manager.cfg["mailboxes"] = {"paused": [UNO]}
    b = three[1][1][0]
    with pytest.raises(CRMError, match="no está activo"):
        manager.set_sender(b, UNO, boxes.senders)


def test_conversation_whose_mailbox_is_gone(three):
    manager, ((a, ma), (b, mb), _) = three
    manager.send(ma, Boxes("viejo@impablo.dev"))
    manager.send(mb, Boxes("viejo@impablo.dev"))
    boxes = Boxes(UNO, DOS)
    # Con varios buzones no se adivina: hay que elegir con cuál seguir.
    with pytest.raises(CRMError, match="salió desde viejo@impablo.dev"):
        manager.reply(a, "Hola de nuevo, ¿pudisteis verlo?", boxes)
    choice = manager.sender_choice(manager.thread(a), boxes.senders)
    assert choice["missing"] == "viejo@impablo.dev" and choice["options"] == [UNO, DOS]
    manager.cfg["mailboxes"] = {"paused": [DOS]}
    assert manager.set_sender(a, DOS, boxes.senders)  # para seguirla vale también uno pausado
    manager.reply(a, "Hola de nuevo, ¿pudisteis verlo?", boxes)
    assert boxes.sent[-1]["sender"] == DOS and manager.thread(a)["sender"] == DOS
    # Con un solo buzón no hay nada que elegir: sigue desde él y queda apuntado.
    single = Boxes(UNO)
    assert manager.sender_choice(manager.thread(b), single.senders) == {"locked": UNO, "was": "viejo@impablo.dev"}
    manager.reply(b, "Hola de nuevo, ¿pudisteis verlo?", single)
    assert single.sent[-1]["sender"] == UNO
    assert any("salió desde viejo@impablo.dev" in e["detail"] for e in manager.events(limit=10))


@pytest.mark.skipif(sqlite3.sqlite_version_info < (3, 35), reason="DROP COLUMN necesita SQLite 3.35")
def test_old_conversations_get_the_mailbox_they_sent_from(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.send(msg["id"], Outbox())  # sale desde hola@impablo.dev
    with sqlite3.connect(queue.root / "queue.sqlite3") as conn:
        conn.execute("ALTER TABLE threads DROP COLUMN sender")  # como estaba antes de los buzones
    again = CRM(queue, OUTREACH, load_settings())
    assert again.thread(thread["id"])["sender"] == UNO


# --- bandeja --------------------------------------------------------------------------------

def clear_mail_env(monkeypatch):
    for name in [n for n in os.environ if n.startswith("PROSPECTING_")]:
        monkeypatch.delenv(name)


def test_owner_mailboxes_come_from_settings_not_the_environment(setup, monkeypatch, tmp_path):
    queue, manager, lead = setup
    folder = tmp_path / "config"
    folder.mkdir()
    for name in ("ibiza.yaml", "outreach.yaml"):
        shutil.copy(common.CONFIG / name, folder / name)
    store = settings_store.Store(ibiza=folder / "ibiza.yaml", outreach=folder / "outreach.yaml")
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    clear_mail_env(monkeypatch)
    # Lo que haya en el entorno no cuenta: el correo de la cuenta principal es el de Ajustes › Correo.
    monkeypatch.setenv("PROSPECTING_SMTP_HOST", "smtp.del-entorno.es")
    monkeypatch.setenv("PROSPECTING_MAIL_FROM", "Otro <otro@del-entorno.es>")
    sent = []
    monkeypatch.setattr(mailer, "send", lambda cfg, message: sent.append((cfg, message)) or message["Message-ID"])
    app = review_web.create_app(queue, load_settings(), outreach=CFG, store=store, spawner=lambda args: None)
    owner = account_for(app)
    app.extensions["tandem_accounts"].set_secrets(owner.id, {
        "smtp_host": "smtp.impablo.dev", "mail_from": f"Pablo <{UNO}>", "smtp_password": "pw1",
        "smtp_host_2": "smtp.ibizaweb.es", "mail_from_2": f"Pablo <{DOS}>", "smtp_password_2": "pw2"})
    client = signed_in(app, owner)
    page = client.get(f"/lead/{lead}").data.decode()
    assert "del-entorno" not in page
    assert "2 buzones" in page and "Automático: ahora saldría desde hola@impablo.dev" in page
    assert f'<option value="{DOS}"' in page
    reply = client.post(f"/mensaje/{msg['id']}/enviar", data={"token": token_of(client), "desde": DOS})
    assert reply.status_code == 303
    assert len(sent) == 1 and sent[0][0].from_email == DOS and DOS in sent[0][1]["From"]
    assert sent[0][0].smtp_password == "pw2"
    hilo = client.get(f"/hilo/{thread['id']}").data.decode()
    assert "el buzón de esta conversación" in hilo
    # Ajustes enseña los dos buzones y cómo añadir otro; pausar el 1 lo apunta en outreach.yaml.
    keys = client.get("/ajustes/correo").data.decode()
    assert UNO in keys and DOS in keys and "será el buzón 3" in keys and "pw2" not in keys
    paused = client.post("/ajustes/buzones", data={"token": token_of(client), "buzon": UNO})
    assert paused.status_code == 303
    assert store.plain("outreach")["mailboxes"]["paused"] == [UNO]
    assert "Pausado: solo sigue las suyas" in client.get("/ajustes/correo").data.decode()
    assert client.post("/ajustes/buzones", data={"token": token_of(client), "buzon": "otro@x.es"}).status_code == 400


def test_accounts_add_a_second_mailbox_in_settings(app_and_queue):
    app, _ = app_and_queue
    ana = user(app)
    client = signed_in(app, ana)
    base = {"token": token_of(client), "mail_from": "Ana <ana@estudio.es>", "smtp_host": "smtp.estudio.es",
            "smtp_security": "ssl", "smtp_password": "clave-uno"}
    page = client.get("/ajustes/correo").data.decode()
    assert "Tu buzón" in page and "será el buzón" not in page  # sin ninguno, el primero se rellena abierto
    assert "Sin buzón: no se puede enviar" in page  # y el menú lo marca
    assert client.post("/ajustes/correo", data=base).status_code == 303
    page = client.get("/ajustes/correo").data.decode()
    assert "Añadir otro buzón (será el buzón 2)" in page and "Sin buzón" not in page
    form = {**base, "mail_from_2": "Ana <ana@frio-estudio.es>", "smtp_host_2": "smtp.frio-estudio.es",
            "smtp_security_2": "starttls", "smtp_password_2": "clave-dos"}
    assert client.post("/ajustes/correo", data=form).status_code == 303
    accounts = app.extensions["tandem_accounts"]
    stored = accounts.secrets(ana.id)
    assert stored["smtp_host_2"] == "smtp.frio-estudio.es" and stored["smtp_password_2"] == "clave-dos"
    assert accounts.env(ana)["PROSPECTING_SMTP_HOST_2"] == "smtp.frio-estudio.es"
    page = client.get("/ajustes/correo").data.decode()
    assert "Buzón 2" in page and "Quitar este buzón" in page and "será el buzón 3" in page
    assert "clave-dos" not in page and "ana@frio-estudio.es" in page and "2 buzones" in page
    # La misma dirección en dos buzones no vale.
    same = client.post("/ajustes/correo", data={**form, "mail_from_2": "Ana <ANA@estudio.es>"})
    assert same.status_code == 400 and "ya es la del buzón 1" in same.data.decode()
    # Pausar escribe en su propio outreach.yaml, no en el de la cuenta principal.
    client.post("/ajustes/buzones", data={"token": token_of(client), "buzon": "ana@estudio.es"})
    own = yaml.safe_load(accounts.workspace(ana).outreach.read_text(encoding="utf-8"))
    assert own["mailboxes"]["paused"] == ["ana@estudio.es"]
    # «Quitar este buzón» borra todo lo suyo.
    client.post("/ajustes/correo", data={**form, "quitar_buzon_2": "1"})
    assert not any(name.endswith("_2") for name in accounts.secrets(ana.id))
