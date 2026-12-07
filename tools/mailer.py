"""Envío por SMTP y lectura de respuestas por IMAP.

Solo envía cuando lo pide una persona desde la bandeja (botón «Enviar»): ni el bot ni los
agentes llaman a `send`. Correo en texto plano (más una alternativa HTML con el mismo texto si
la firma elegida tiene versión HTML), sin píxeles ni enlaces de seguimiento, con cabecera
List-Unsubscribe (mailto) para darse de baja.

Cada cuenta pone su correo en la bandeja (Ajustes › Correo, cifrado). La bandeja y los procesos que
lanza se lo pasan a este módulo con los nombres de siempre (`MailConfig.from_env(variables)`):
    PROSPECTING_SMTP_HOST, PROSPECTING_SMTP_PORT (465), PROSPECTING_SMTP_SECURITY (ssl|starttls)
    PROSPECTING_SMTP_USER, PROSPECTING_SMTP_PASSWORD
    PROSPECTING_MAIL_FROM          "Pablo Diez <hola@tudominio.com>"
    PROSPECTING_IMAP_HOST, PROSPECTING_IMAP_PORT (993), PROSPECTING_IMAP_USER/PASSWORD
                                   (por defecto, los de SMTP)
    PROSPECTING_IMAP_FOLDER        carpeta de entrada (INBOX)
    PROSPECTING_IMAP_SENT_FOLDER   si se rellena, guarda ahí una copia de cada envío
    PROSPECTING_MAIL_TEST_TO       modo prueba: TODO se envía a esta dirección (desde cualquier buzón)

Más buzones (hasta MAX_MAILBOXES): las mismas variables con _2, _3... al final
(PROSPECTING_MAIL_FROM_2, PROSPECTING_SMTP_HOST_2, PROSPECTING_SMTP_PASSWORD_2...). Cada buzón usa
solo las suyas: nunca se mezclan servidores y contraseñas de dos buzones. Para un alias del mismo
buzón, repite servidor, usuario y contraseña con otro remitente. Ver `mailboxes`.
"""
from __future__ import annotations

import base64
import email
import email.policy
import imaplib
import os
import re
import smtplib
import ssl
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr, format_datetime, getaddresses, make_msgid, parseaddr, parsedate_to_datetime

from bs4 import BeautifulSoup

MID_RX = re.compile(r"<[^<>\s]+>")
MAX_MAILBOXES = 5


class MailError(RuntimeError):
    pass


@dataclass
class MailConfig:
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    security: str
    from_header: str
    from_email: str
    imap_host: str = ""
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""
    imap_folder: str = "INBOX"
    sent_folder: str = ""
    test_to: str = ""
    number: int = 1

    @classmethod
    def from_env(cls, variables=None, number: int = 1) -> MailConfig | None:
        """`variables` sustituye al entorno del proceso (la bandeja pasa las claves de cada cuenta).
        `number`: el buzón (1 lee PROSPECTING_SMTP_HOST...; 2, PROSPECTING_SMTP_HOST_2...)."""
        source = os.environ if variables is None else variables
        tail = suffix(number)

        def env(name: str, default: str = "") -> str:
            value = source.get(name + tail)
            return default if value is None or (default and not str(value).strip()) else str(value)

        def port(name: str, default: str) -> int:
            raw = env(name, default).strip()
            if not raw.isdigit():
                raise MailError(f"{name}{tail} debe ser un número de puerto.")
            return int(raw)

        host = env("PROSPECTING_SMTP_HOST").strip()
        sender = env("PROSPECTING_MAIL_FROM").strip()
        if not host or not sender:
            return None
        name, address = parseaddr(sender)
        if "@" not in address:
            raise MailError(f"PROSPECTING_MAIL_FROM{tail} debe ser una dirección válida, p. ej. «Pablo Diez <hola@dominio.com>».")
        security = env("PROSPECTING_SMTP_SECURITY", "ssl").strip().lower()
        if security not in {"ssl", "starttls"}:
            raise MailError(f"PROSPECTING_SMTP_SECURITY{tail} debe ser ssl o starttls.")
        user = env("PROSPECTING_SMTP_USER", address).strip()
        password = env("PROSPECTING_SMTP_PASSWORD")
        return cls(
            smtp_host=host, smtp_port=port("PROSPECTING_SMTP_PORT", "465" if security == "ssl" else "587"),
            smtp_user=user, smtp_password=password, security=security,
            from_header=formataddr((name, address)) if name else address, from_email=address.lower(),
            imap_host=env("PROSPECTING_IMAP_HOST").strip(), imap_port=port("PROSPECTING_IMAP_PORT", "993"),
            imap_user=env("PROSPECTING_IMAP_USER", user).strip(), imap_password=env("PROSPECTING_IMAP_PASSWORD", password),
            imap_folder=env("PROSPECTING_IMAP_FOLDER", "INBOX").strip() or "INBOX",
            sent_folder=env("PROSPECTING_IMAP_SENT_FOLDER").strip(),
            # El modo prueba vale para todos los buzones: con él puesto no sale nada de verdad.
            test_to=str(source.get("PROSPECTING_MAIL_TEST_TO") or "").strip(),
            number=number,
        )

    @property
    def can_receive(self) -> bool:
        return bool(self.imap_host and self.imap_user and self.imap_password)


def suffix(number: int) -> str:
    """Lo que llevan al final las variables de cada buzón: nada el primero, _2 el segundo..."""
    return "" if number == 1 else f"_{number}"


def has_mailbox(variables, number: int) -> bool:
    """Si `variables` trae el buzón `number` (su servidor SMTP)."""
    return bool(str(variables.get("PROSPECTING_SMTP_HOST" + suffix(number)) or "").strip())


def mailboxes(variables=None) -> tuple[list[MailConfig], list[str]]:
    """Los buzones configurados, en orden, y lo que está mal en los demás: un buzón mal escrito no para
    a los otros. Dos buzones con el mismo remitente cuentan como uno (el primero)."""
    found: list[MailConfig] = []
    errors: list[str] = []
    for number in range(1, MAX_MAILBOXES + 1):
        try:
            cfg = MailConfig.from_env(variables, number)
        except MailError as exc:
            errors.append(f"Buzón {number}: {exc}" if number > 1 else str(exc))
            continue
        if cfg is None:
            continue
        if any(other.from_email == cfg.from_email for other in found):
            errors.append(f"Buzón {number}: {cfg.from_email} ya es el remitente de otro buzón.")
            continue
        found.append(cfg)
    return found, errors


def build(cfg: MailConfig, to: str, subject: str, body: str, in_reply_to: str = "",
          references: list[str] | None = None, html: str = "",
          attachments: list[tuple[str, bytes, str]] | tuple = ()) -> EmailMessage:
    """Texto plano y, si hay `html` (firma HTML), una alternativa HTML con el mismo contenido.
    `attachments`: (nombre, contenido, tipo MIME) de cada archivo adjunto."""
    msg = EmailMessage(policy=email.policy.SMTP)
    real_to = to
    if cfg.test_to:
        note = f"[MODO PRUEBA: este mensaje iba para {to}]"
        body = f"{note}\n\n{body}"
        if html:
            html = re.sub(r"(<body[^>]*>)", lambda m: f"{m.group(1)}<p><b>{note}</b></p>", html, count=1) \
                if "<body" in html else f"<p><b>{note}</b></p>{html}"
        real_to = cfg.test_to
    msg["From"] = cfg.from_header
    msg["To"] = real_to
    msg["Subject"] = subject
    msg["Date"] = format_datetime(datetime.now(timezone.utc).astimezone())
    domain = cfg.from_email.partition("@")[2] or None
    msg["Message-ID"] = make_msgid(domain=domain)
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = " ".join(dict.fromkeys([*(references or []), in_reply_to]))
    msg["List-Unsubscribe"] = f"<mailto:{cfg.from_email}?subject=baja>"
    msg["X-Auto-Response-Suppress"] = "OOF, AutoReply"
    msg.set_content(body, subtype="plain", charset="utf-8", cte="quoted-printable")
    if html:
        msg.add_alternative(html, subtype="html", charset="utf-8", cte="quoted-printable")
    for name, data, mime in attachments:
        maintype, _, subtype = (mime or "").partition("/")
        if not maintype or not subtype:
            maintype, subtype = "application", "octet-stream"
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg


def send(cfg: MailConfig, msg: EmailMessage) -> str:
    """Envía y devuelve el Message-ID. Lanza MailError si el servidor no lo acepta."""
    context = ssl.create_default_context()
    try:
        if cfg.security == "ssl":
            server = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=30, context=context)
        else:
            server = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=30)
            server.starttls(context=context)
        with server:
            if cfg.smtp_password:
                smtp_login(server, cfg.smtp_user, cfg.smtp_password)
            refused = server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"El servidor SMTP no aceptó el mensaje: {exc}") from exc
    except UnicodeError as exc:
        # Lo que smtplib no sabe escribir (antes salía tal cual: «'ascii' codec can't encode...»).
        raise MailError("El servidor SMTP no admite ese texto: revisa que el remitente, el usuario y la dirección "
                        f"de destino no lleven caracteres raros ({getattr(exc, 'reason', exc)}).") from exc
    if refused:
        raise MailError(f"El servidor rechazó el destinatario: {', '.join(refused)}")
    if cfg.sent_folder and cfg.can_receive:
        try:
            save_copy(cfg, msg)
        except (MailError, imaplib.IMAP4.error, OSError, UnicodeError):
            pass  # El envío ya está hecho; la copia en Enviados es opcional.
    return msg["Message-ID"]


def _utf8_plain(user: str, password: str) -> bytes:
    """Respuesta de AUTH PLAIN (RFC 4616): usuario y contraseña en UTF-8."""
    return b"\0" + user.encode("utf-8") + b"\0" + password.encode("utf-8")


def smtp_login(server: smtplib.SMTP, user: str, password: str) -> None:
    """`server.login`, pero con tildes o eñes en el usuario o la contraseña: smtplib los codifica en ASCII y
    fallaba con «'ascii' codec can't encode character...». En ese caso entra con AUTH PLAIN (o LOGIN) en UTF-8,
    que es lo que esperan los servidores."""
    if user.isascii() and password.isascii():
        server.login(user, password)
        return
    server.ehlo_or_helo_if_needed()
    if not server.has_extn("auth"):
        raise smtplib.SMTPNotSupportedError("El servidor no admite AUTH.")
    mechanisms = server.esmtp_features["auth"].upper().split()

    def b64(data: bytes) -> str:
        return base64.b64encode(data).decode("ascii")

    if "PLAIN" in mechanisms:
        code, resp = server.docmd("AUTH", "PLAIN " + b64(_utf8_plain(user, password)))
    elif "LOGIN" in mechanisms:
        code, resp = server.docmd("AUTH", "LOGIN " + b64(user.encode("utf-8")))
        if code == 334:
            code, resp = server.docmd(b64(password.encode("utf-8")))
    else:
        raise smtplib.SMTPNotSupportedError("El servidor solo admite contraseñas sin tildes ni eñes "
                                            f"(AUTH {' '.join(mechanisms)}).")
    if code not in (235, 503):  # 503: ya había entrado
        raise smtplib.SMTPAuthenticationError(code, resp)


def _imap(cfg: MailConfig) -> imaplib.IMAP4_SSL:
    if not cfg.can_receive:
        raise MailError("Falta el servidor IMAP o su contraseña (Ajustes › Correo).")
    try:
        conn = imaplib.IMAP4_SSL(cfg.imap_host, cfg.imap_port, ssl_context=ssl.create_default_context(), timeout=30)
        if cfg.imap_user.isascii() and cfg.imap_password.isascii():
            conn.login(cfg.imap_user, cfg.imap_password)
        else:
            # LOGIN de imaplib solo admite ASCII: con tildes o eñes, AUTHENTICATE PLAIN en UTF-8.
            conn.authenticate("PLAIN", lambda _challenge: _utf8_plain(cfg.imap_user, cfg.imap_password))
    except (imaplib.IMAP4.error, OSError) as exc:
        raise MailError(f"No se pudo entrar en el buzón IMAP: {exc}") from exc
    except UnicodeError as exc:
        raise MailError(f"El servidor IMAP no admite ese texto ({getattr(exc, 'reason', exc)}).") from exc
    return conn


def save_copy(cfg: MailConfig, msg: EmailMessage) -> None:
    conn = _imap(cfg)
    try:
        conn.append(_mailbox_arg(cfg.sent_folder), "\\Seen", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
    finally:
        conn.logout()


def fetch_since(cfg: MailConfig, last_uid: int, uidvalidity: str, since: datetime | None) -> tuple[list[tuple[int, bytes]], str]:
    """Mensajes nuevos de la carpeta de entrada sin marcarlos como leídos (BODY.PEEK)."""
    conn = _imap(cfg)
    try:
        status, _ = conn.select(_mailbox_arg(cfg.imap_folder), readonly=True)
        if status != "OK":
            raise MailError(f"No existe la carpeta {cfg.imap_folder}.")
        current_validity = ""
        status, data = conn.response("UIDVALIDITY")
        if data and data[0]:
            current_validity = data[0].decode() if isinstance(data[0], bytes) else str(data[0])
        if current_validity != uidvalidity:
            last_uid = 0
        if last_uid:
            status, data = conn.uid("SEARCH", None, f"UID {last_uid + 1}:*")
        else:
            criteria = f'SINCE {since.strftime("%d-%b-%Y")}' if since else "ALL"
            status, data = conn.uid("SEARCH", None, criteria)
        uids = [int(u) for u in (data[0] or b"").split() if int(u) > last_uid]
        messages = []
        for uid in uids[-500:]:
            status, parts = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
            raw = next((part[1] for part in parts or [] if isinstance(part, tuple)), None)
            if status == "OK" and raw:
                messages.append((uid, raw))
        return messages, current_validity
    finally:
        try:
            conn.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def _mailbox_arg(folder: str) -> str:
    """Codifica nombres Unicode en UTF-7 modificado, el formato de IMAP4rev1."""
    if not folder.isascii():
        def encode_part(match: re.Match[str]) -> str:
            part = match[0]
            if part == "&":
                return "&-"
            encoded = base64.b64encode(part.encode("utf-16-be")).decode("ascii").rstrip("=")
            return "&" + encoded.replace("/", ",") + "-"

        folder = re.sub(r"&|[^\x20-\x7e]+", encode_part, folder)
    return folder if folder.startswith('"') else f'"{folder}"'


# --- Lectura y clasificación de lo que llega ---------------------------------------------

QUOTE_START = re.compile(r"^(?:>|El .{5,80} escribi[oó]:|On .{5,80} wrote:|-{2,}\s*(?:Original Message|Mensaje original)|"
                         r"De:\s|From:\s|Enviado desde mi |Sent from my |_{5,})", re.I)
UNSUBSCRIBE_RX = re.compile(r"^\W*(?:baja|darme de baja|dar de baja|unsubscribe|stop|remove|no me escrib\w*|"
                            r"no (?:nos|me) interesa,? (?:no|gracias).*escrib\w*|borr\w* (?:mi|nuestro) (?:email|correo))\b", re.I)
OOO_SUBJECT = re.compile(r"fuera de la oficina|out of (?:the )?office|respuesta autom[aá]tica|automatic reply|auto(?:matic)?[- ]?reply|"
                         r"auto[- ]?respon(?:se|der)|r[ée]ponse automatique|automatische antwort|risposta automatica|"
                         r"abwesenheit|absence|vacaciones|ausente|autoreply", re.I)
BOUNCE_FROM = re.compile(r"mailer-daemon|postmaster|mail delivery|delivery subsystem", re.I)
# «Esta dirección ya no se usa, escribid a...»: el buzón al que se escribió ya no lo lee nadie.
# «Dirección» sola también es la postal: con ella no vale «ha cambiado», solo que ya no funciona.
_MAILBOX_STRICT = (r"(?:direcci[oó]n de (?:correo|e-?mail)|e-?mail address|correo|e-?mail|mail|buz[oó]n|mailbox|inbox|"
                   r"account)")
_MAILBOX = r"\b(?:" + _MAILBOX_STRICT + r"|direcci[oó]n|address)\b"
_GAP = r"(?:[^.\n]|\.(?=\w)){0,80}?"  # sin cruzar el final de la frase (los puntos de un email sí)
MOVED_RX = re.compile(
    _MAILBOX + _GAP + r"(?:ya no (?:est[aá]\b|se (?:usa|utiliza|revisa|atiende|consulta|lee|gestiona|encuentra)|"
    r"es (?:v[aá]lid|operativ)|existe|funciona|opera|(?:l[oa] )?(?:usamos|utilizamos|revisamos|atendemos|leemos|"
    r"consultamos|miramos|gestionamos)\b)|dej(?:ad[oa]|ar[aá]|a|[oó]) de (?:estar|funcionar|usar|utilizar|ser|"
    r"operar|recibir)|desactivad|dad[oa] de baja|obsolet|inactiv|en desuso|fuera de (?:servicio|uso)|no longer|"
    r"(?:has been|was|is) (?:deactivated|discontinued|retired|disabled)|is not (?:monitored|in use|checked))"
    r"|\b" + _MAILBOX_STRICT + r"\b" + _GAP + r"(?:ha cambiado|has changed)"
    r"|ya no (?:usamos|utilizamos|revisamos|atendemos|leemos|consultamos|miramos|gestionamos)\b" + _GAP + _MAILBOX
    + r"|nueva direcci[oó]n de (?:correo|e-?mail)|\bnuevo (?:correo|e-?mail)\b|\bnew (?:e-?mail(?: address)?|mailbox)\b",
    re.I)
EMAIL_RX = re.compile(r"(?<![\w.+-])[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}(?![\w-])")
NOT_A_CONTACT = re.compile(r"^(?:no-?reply|do-?not-?reply|donotreply|mailer-daemon|postmaster|bounces?)$", re.I)


def _text(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html")) if msg.is_multipart() else msg
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, KeyError, AssertionError):
        payload = part.get_payload(decode=True) or b""
        content = payload.decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        content = BeautifulSoup(content, "html.parser").get_text("\n")
    return content if isinstance(content, str) else ""


def visible_reply(text: str) -> str:
    """Lo que ha escrito la persona, sin el mensaje citado debajo."""
    lines = []
    for line in text.replace("\r\n", "\n").splitlines():
        if QUOTE_START.match(line.strip()):
            break
        lines.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:20000]


def parse(raw: bytes) -> dict:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    sender_name, sender = parseaddr(str(msg.get("From", "")))
    try:
        when = parsedate_to_datetime(str(msg.get("Date"))).astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError):
        when = datetime.now(timezone.utc)
    refs = MID_RX.findall(str(msg.get("References", "")))
    reply_to = MID_RX.findall(str(msg.get("In-Reply-To", "")))
    text = _text(msg)
    parsed = {
        "message_id": (MID_RX.findall(str(msg.get("Message-ID", ""))) or [""])[0],
        "in_reply_to": reply_to[0] if reply_to else "",
        "references": refs,
        "from_email": sender.lower(), "from_name": sender_name,
        "to": [addr.lower() for _, addr in getaddresses([str(msg.get("To", ""))])],
        "subject": str(msg.get("Subject", ""))[:300],
        "date": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "body": visible_reply(text) or text.strip()[:20000],
        "auto_submitted": str(msg.get("Auto-Submitted", "")).lower(),
        "auto": _automatic(msg),
        # Boletines y listas: no son respuestas aunque vengan del dominio del negocio.
        "bulk": bool(msg.get("List-Id") or msg.get("List-Unsubscribe")
                     or str(msg.get("Precedence", "")).strip().lower() in ("bulk", "list", "junk")),
        "bounce": False, "bounce_recipient": "", "bounce_message_id": "",
    }
    if msg.get_content_type() == "multipart/report" or BOUNCE_FROM.search(f"{sender} {sender_name}"):
        parsed["bounce"] = True
        for part in msg.walk():
            if part.get_content_type() == "message/delivery-status":
                found = re.search(r"Final-Recipient:\s*rfc822;\s*(\S+)", part.as_string(), re.I)
                if found:
                    parsed["bounce_recipient"] = found.group(1).strip("<>").lower()
            if part.get_content_type() in ("message/rfc822", "text/rfc822-headers"):
                ids = re.findall(r"^Message-ID:\s*(<[^>]+>)", part.as_string(), re.I | re.M)
                if ids:
                    parsed["bounce_message_id"] = ids[0]
        if not parsed["bounce_message_id"]:
            ids = re.findall(r"Message-ID:\s*(<[^>]+>)", text, re.I)
            parsed["bounce_message_id"] = ids[0] if ids else ""
    return parsed


def _automatic(msg: EmailMessage) -> bool:
    """Lo ha escrito un programa (vacaciones, «esta dirección ya no se usa»...), no una persona."""
    submitted = str(msg.get("Auto-Submitted", "")).strip().lower()
    return bool((submitted and submitted != "no") or msg.get("X-Autoreply") or msg.get("X-Autorespond")
                or str(msg.get("Precedence", "")).strip().lower() == "auto_reply")


def moved_to(text: str, exclude=()) -> list[str]:
    """Direcciones que propone un aviso de «esta dirección ya no se usa», en el orden en que salen.
    `exclude`: la que ya no vale, la nuestra..."""
    skip = {e.lower() for e in exclude if e}
    found = []
    for match in EMAIL_RX.finditer(text or ""):
        address = match.group(0).strip(".").lower()
        if address not in skip and not NOT_A_CONTACT.match(address.partition("@")[0]) and address not in found:
            found.append(address)
    return found


def is_automatic(parsed: dict) -> bool:
    auto = parsed.get("auto_submitted", "")
    return bool(parsed.get("auto") or (auto and auto != "no") or OOO_SUBJECT.search(parsed.get("subject", "")))


def is_moved(parsed: dict) -> bool:
    return bool(MOVED_RX.search(parsed.get("body", "")) or MOVED_RX.search(parsed.get("subject", "")))


def classify(parsed: dict) -> str:
    """rebote · cambio · ausencia · baja · respuesta (lo demás lo valora la persona).

    «cambio»: la dirección a la que se escribió ya no se usa (lo dice una respuesta automática, o una
    persona que da otra dirección). Lo que no es eso y es automático, «ausencia»."""
    if parsed.get("bounce"):
        return "rebote"
    moved = is_moved(parsed)
    if is_automatic(parsed):
        return "cambio" if moved else "ausencia"
    first = next((line for line in parsed.get("body", "").splitlines() if line.strip()), "")
    if UNSUBSCRIBE_RX.match(first.strip()) or re.fullmatch(r"\W*baja\W*", parsed.get("body", "").strip(), re.I):
        return "baja"
    if moved and moved_to(parsed.get("body", ""), [parsed.get("from_email", ""), *(parsed.get("to") or [])]):
        return "cambio"
    return "respuesta"
