"""Adjuntos en los emails, «Enviar sin restricciones» y la copia de config/ que trae la imagen."""
import io

import pytest

import common
import crm as crm_module
import mailer
from crm import CRMError
from discovery import load_settings
from review_web import create_app
from test_crm import OUTREACH, first_message, setup  # noqa: F401 (setup es un fixture)
from web_helpers import signed_in, token_of

PDF = b"%PDF-1.4 boceto"


class Outbox:
    """Como el de test_crm, pero guarda también los adjuntos."""

    def __init__(self):
        self.sent = []

    def __call__(self, to, subject, body, in_reply_to, references, html="", attachments=()):
        self.sent.append({"to": to, "subject": subject, "body": body, "attachments": list(attachments)})
        return f"<m{len(self.sent)}@impablo.dev>", "hola@impablo.dev"


def test_attachments_are_checked_and_go_with_the_email(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    assert manager.add_attachments(msg["id"], [("C:\\fakepath\\Boceto Can Xumeu.pdf", PDF)]) == ["Boceto Can Xumeu.pdf"]
    with pytest.raises(CRMError, match="tipo de archivo"):
        manager.add_attachments(msg["id"], [("virus.exe", b"MZ")])
    with pytest.raises(CRMError, match="vacío"):
        manager.add_attachments(msg["id"], [("nada.pdf", b"")])
    _, msg = first_message(manager, lead)
    assert [a["name"] for a in msg["attachments"]] == ["Boceto Can Xumeu.pdf"]
    hard, soft = manager.lint_problems(msg)
    assert not hard and any("adjuntos" in s for s in soft)
    outbox = Outbox()
    out = manager.send(msg["id"], outbox)
    assert outbox.sent[0]["attachments"] == [("Boceto Can Xumeu.pdf", PDF, "application/pdf")]
    assert out["attachments"] == ["Boceto Can Xumeu.pdf"]
    assert "Adjuntos: Boceto Can Xumeu.pdf" in manager.events(lead)[0]["detail"]
    # Enviado, ya no se toca.
    with pytest.raises(CRMError, match="borrador"):
        manager.add_attachments(msg["id"], [("otro.pdf", PDF)])


def test_attachment_limits(setup, monkeypatch):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    _, msg = first_message(manager, lead)
    monkeypatch.setattr(crm_module, "ATTACH_MAX_BYTES", 10)
    with pytest.raises(CRMError, match="máximo por email"):
        manager.add_attachments(msg["id"], [("boceto.pdf", PDF)])
    monkeypatch.setattr(crm_module, "ATTACH_MAX_BYTES", 10_000)
    monkeypatch.setattr(crm_module, "ATTACH_MAX_FILES", 1)
    with pytest.raises(CRMError, match="Como mucho 1"):
        manager.add_attachments(msg["id"], [("a.pdf", PDF), ("b.pdf", PDF)])


def test_attachments_move_to_the_new_first_email_and_orphans_are_cleaned(setup):
    queue, manager, lead = setup
    first = manager.start_draft(lead, body="Hola", subjects=["la carta"])
    manager.add_attachments(first, [("boceto.pdf", PDF)])
    stored = manager.attachments(first)[0]["stored"]
    second = manager.start_draft(lead, body="Hola otra vez", subjects=["la carta"])
    assert second != first
    assert [a["name"] for a in manager.attachments(second)] == ["boceto.pdf"]
    name = manager.remove_attachment(second, manager.attachments(second)[0]["id"])
    assert name == "boceto.pdf" and not (manager.attachment_dir / stored).exists()
    # Un archivo que no es de ningún mensaje se borra (pasado el margen).
    (manager.attachment_dir / "suelto.pdf").write_bytes(PDF)
    manager.prune_attachments(min_age=0)
    assert not (manager.attachment_dir / "suelto.pdf").exists()


def test_force_skips_lint_and_caps_but_never_opt_outs(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, msg = first_message(manager, lead)
    manager.save_draft(msg["id"], "info@canxumeu.es", "la carta", msg["body"] + "\nLa web está anticuada. https://x.es")
    with crm_module.closing(manager.connect()) as conn, conn:
        for _ in range(2):  # tope diario de primeros contactos (2 en OUTREACH)
            conn.execute("INSERT INTO messages(thread_id, direction, step, status, sent_at) VALUES (?, 'out', 1, 'sent', ?)",
                         (thread["id"], common.now_iso()))
    outbox = Outbox()
    with pytest.raises(CRMError, match="ofender"):
        manager.send(msg["id"], outbox)
    out = manager.send(msg["id"], outbox, force=True)
    assert len(outbox.sent) == 1
    assert any("Tope diario" in p for p in out["forced"]) and any("ofender" in p for p in out["forced"])
    assert "Sin restricciones" in manager.events(lead)[0]["detail"]
    # Una baja bloquea siempre, también sin restricciones.
    second = [m for m in manager.messages(thread["id"]) if m["step"] == 2][0]
    with crm_module.closing(manager.connect()) as conn, conn:
        manager.suppress(conn, "info@canxumeu.es", "baja")
    with pytest.raises(CRMError, match="baja"):
        manager.send(second["id"], outbox, force=True)
    assert len(outbox.sent) == 1


def test_mailer_attaches_files(monkeypatch):
    monkeypatch.setenv("PROSPECTING_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("PROSPECTING_MAIL_FROM", "Pablo Diez <hola@impablo.dev>")
    cfg = mailer.MailConfig.from_env()
    msg = mailer.build(cfg, "info@canxumeu.es", "la carta", "Hola", html="<p>Hola</p>",
                       attachments=[("Boceto año.pdf", PDF, "application/pdf"), ("raro", b"x", "")])
    assert msg.get_content_type() == "multipart/mixed"
    files = list(msg.iter_attachments())
    assert [f.get_filename() for f in files] == ["Boceto año.pdf", "raro"]
    assert files[0].get_content() == PDF and files[1].get_content_type() == "application/octet-stream"
    body = msg.get_body(("html", "plain"))
    assert body.get_content_type() == "text/html"


def test_web_upload_download_remove_and_force(setup):
    queue, manager, lead = setup
    outbox = Outbox()
    app = create_app(queue, load_settings(), transport=outbox, outreach=OUTREACH, spawner=lambda args: None)
    client = signed_in(app)
    client.get(f"/lead/{lead}")  # importa la secuencia
    _, msg = first_message(manager, lead)
    token = token_of(client)
    big = PDF + b"0" * 600_000  # más que el MAX_CONTENT_LENGTH general (400 KB)
    form = {"token": token, "to": "info@canxumeu.es", "subject": "la carta en el móvil", "body": msg["body"],
            "adjuntos": [(io.BytesIO(big), "boceto.pdf"), (io.BytesIO(b""), "")]}
    response = client.post(f"/mensaje/{msg['id']}/guardar", data=form, content_type="multipart/form-data")
    assert response.status_code == 303
    files = manager.attachments(msg["id"])
    assert [f["name"] for f in files] == ["boceto.pdf"]
    page = client.get(f"/lead/{lead}")
    assert b"boceto.pdf" in page.data and b"Sin restricciones" in page.data
    download = client.get(f"/adjunto/{files[0]['id']}")
    assert download.status_code == 200 and download.data == big
    assert download.headers["Content-Disposition"].startswith("attachment")
    response = client.post(f"/mensaje/{msg['id']}/guardar", data={"token": token, "body": msg["body"],
                                                                  "quitar_adjunto": str(files[0]["id"])})
    assert response.status_code == 303 and manager.attachments(msg["id"]) == []
    # Con lo que el lint bloquea, solo sale marcando «Sin restricciones».
    body = msg["body"] + "\nLa web está anticuada."
    client.post(f"/mensaje/{msg['id']}/enviar", data={"token": token, "to": "info@canxumeu.es",
                                                     "subject": "la carta en el móvil", "body": body})
    assert outbox.sent == []
    client.post(f"/mensaje/{msg['id']}/enviar", data={"token": token, "to": "info@canxumeu.es", "subject": "la carta en el móvil",
                                                     "body": body, "sin_restricciones": "1",
                                                     "adjuntos": (io.BytesIO(PDF), "boceto.pdf")},
                content_type="multipart/form-data")
    assert len(outbox.sent) == 1 and outbox.sent[0]["attachments"][0][0] == "boceto.pdf"
    # Lo demás sigue con el límite general.
    assert client.post("/lotes/lanzar", data={"token": token, "x": "0" * 500_000}).status_code == 413


def test_new_config_files_reach_the_mounted_volume(tmp_path, monkeypatch):
    base, volume = tmp_path / "imagen", tmp_path / "config"
    (base / "cuenta").mkdir(parents=True)
    volume.mkdir()
    (base / "briefing.yaml").write_text("sections: []", encoding="utf-8")
    (base / "outreach.yaml").write_text("de la imagen", encoding="utf-8")
    (base / "cuenta" / "profile.md").write_text("perfil", encoding="utf-8")
    (volume / "outreach.yaml").write_text("editado en Ajustes", encoding="utf-8")
    assert common.seed_config(base, volume) == ["briefing.yaml", "cuenta/profile.md"]
    assert (volume / "outreach.yaml").read_text(encoding="utf-8") == "editado en Ajustes"
    assert common.seed_config(base, volume) == []
    # Si no se pudo copiar, config_file() lee el de la imagen.
    monkeypatch.setattr(common, "CONFIG", tmp_path / "vacia")
    monkeypatch.setattr(common, "CONFIG_BASE", base)
    monkeypatch.delenv("TANDEM_CONFIG_DIR", raising=False)
    assert common.config_file("briefing.yaml") == base / "briefing.yaml"
    assert common.config_file("no-existe.yaml") == tmp_path / "vacia" / "no-existe.yaml"
