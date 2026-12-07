"""Usuario o contraseña con tildes o eñes: smtplib e imaplib los codifican en ASCII y el envío fallaba con
«'ascii' codec can't encode character '\\xe1' in position 1». Ahora entra en UTF-8 (AUTH PLAIN o LOGIN)."""
import base64
import imaplib
import smtplib

import mailer
import pytest

CFG = {"PROSPECTING_SMTP_HOST": "smtp.example.com", "PROSPECTING_MAIL_FROM": "Pablo <hola@impablo.dev>",
       "PROSPECTING_SMTP_PASSWORD": "Tándem-2026", "PROSPECTING_IMAP_HOST": "imap.example.com"}


class FakeSMTP:
    """Lo justo de smtplib.SMTP_SSL para ver qué se manda al entrar."""
    mechanisms = "PLAIN LOGIN CRAM-MD5"

    def __init__(self, *args, **kwargs):
        self.esmtp_features = {"auth": self.mechanisms}
        self.commands = []
        FakeSMTP.last = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo_or_helo_if_needed(self):
        pass

    def has_extn(self, name):
        return name in self.esmtp_features

    def login(self, user, password):  # el de smtplib: con tildes revienta como el de verdad
        ("\0" + user + "\0" + password).encode("ascii")
        self.commands.append(("login", user))

    def docmd(self, cmd, args=""):
        self.commands.append((cmd, args))
        if cmd == "AUTH" and args.startswith("LOGIN"):
            return 334, b"UGFzc3dvcmQ6"
        return 235, b"ok"

    def send_message(self, msg):
        self.commands.append(("send", msg["To"]))
        return {}


def test_smtp_password_with_accents_logs_in_with_utf8_plain(monkeypatch):
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    cfg = mailer.MailConfig.from_env(CFG)
    mailer.send(cfg, mailer.build(cfg, "info@canxumeu.es", "la carta", "Hola"))
    (cmd, args), send = FakeSMTP.last.commands
    assert cmd == "AUTH" and args.startswith("PLAIN ")
    assert base64.b64decode(args[6:]) == "\0hola@impablo.dev\0Tándem-2026".encode("utf-8")
    assert send == ("send", "info@canxumeu.es")


def test_smtp_login_mechanism_and_plain_ascii_passwords(monkeypatch):
    monkeypatch.setattr(FakeSMTP, "mechanisms", "LOGIN")
    server = FakeSMTP()
    mailer.smtp_login(server, "pablo", "contraseña")
    (auth, first), (answer, _) = server.commands  # AUTH LOGIN <usuario>; luego la contraseña sola
    assert auth == "AUTH" and first.startswith("LOGIN ")
    assert [base64.b64decode(first[6:]), base64.b64decode(answer)] == [b"pablo", "contraseña".encode()]
    ascii_only = FakeSMTP()
    mailer.smtp_login(ascii_only, "pablo", "sin-tildes")
    assert ascii_only.commands == [("login", "pablo")]  # sin tildes, el login de siempre
    monkeypatch.setattr(FakeSMTP, "mechanisms", "CRAM-MD5")
    with pytest.raises(smtplib.SMTPNotSupportedError, match="sin tildes"):
        mailer.smtp_login(FakeSMTP(), "pablo", "contraseña")


def test_rejected_login_is_a_clear_mail_error(monkeypatch):
    class Refused(FakeSMTP):
        def docmd(self, cmd, args=""):
            return 535, b"5.7.8 Username and Password not accepted"

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", Refused)
    cfg = mailer.MailConfig.from_env(CFG)
    with pytest.raises(mailer.MailError, match="no aceptó el mensaje"):
        mailer.send(cfg, mailer.build(cfg, "info@canxumeu.es", "la carta", "Hola"))


def test_imap_password_with_accents_uses_authenticate_plain(monkeypatch):
    seen = []

    class FakeIMAP:
        def __init__(self, *args, **kwargs):
            pass

        def login(self, user, password):
            seen.append(("login", user))

        def authenticate(self, mechanism, authobject):
            seen.append((mechanism, authobject(b"")))
            return "OK", [b"ok"]

    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeIMAP)
    mailer._imap(mailer.MailConfig.from_env(CFG))
    assert seen == [("PLAIN", "\0hola@impablo.dev\0Tándem-2026".encode("utf-8"))]
    mailer._imap(mailer.MailConfig.from_env({**CFG, "PROSPECTING_SMTP_PASSWORD": "sin-tildes"}))
    assert seen[-1] == ("login", "hola@impablo.dev")
