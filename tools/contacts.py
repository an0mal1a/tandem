"""Emails de contacto publicados por el negocio en su propia web.

Solo se leen las páginas ya descargadas de forma pasiva (portada, contacto, aviso legal). Cada
email se guarda con la URL y la fecha en que se encontró: es la procedencia que exige el RGPD
(art. 14) y la que se cita en el pie del mensaje.

    corporativo   dominio del email = dominio de la web (info@negocio.com en negocio.com)
    gratuito      Gmail, Hotmail, etc. publicado por el negocio como contacto
    otro          otro dominio (grupo, agencia que lleva la web...): menos fiable
"""
from __future__ import annotations

import html as htmllib
import re
from functools import lru_cache
from urllib.parse import unquote, urlsplit

EMAIL_RX = re.compile(r"(?<![\w.+-])[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}(?![\w-])")
MAILTO_RX = re.compile(r"""href\s*=\s*["']\s*mailto:([^"'?#\s]+)""", re.I)
CFEMAIL_RX = re.compile(r"""data-cfemail\s*=\s*["']([0-9a-fA-F]{6,})["']""")
CFLINK_RX = re.compile(r"/cdn-cgi/l/email-protection#([0-9a-fA-F]{6,})")
# Patrones típicos de «email (at) dominio (punto) com» para despistar a bots.
OBFUSCATED_RX = re.compile(r"([A-Za-z0-9._%+-]{1,64})\s*[\[(]\s*(?:at|arroba)\s*[\])]\s*([A-Za-z0-9-]{1,63})"
                           r"\s*[\[(]\s*(?:dot|punto)\s*[\])]\s*([A-Za-z]{2,24})", re.I)

FREE_DOMAINS = {
    "gmail.com", "googlemail.com", "hotmail.com", "hotmail.es", "outlook.com", "outlook.es", "live.com",
    "live.es", "msn.com", "yahoo.com", "yahoo.es", "icloud.com", "me.com", "mac.com", "protonmail.com",
    "proton.me", "gmx.com", "gmx.es", "gmx.de", "aol.com", "telefonica.net", "terra.es", "ya.com",
    "mail.com", "zoho.com", "yandex.com", "web.de", "t-online.de", "orange.fr", "libero.it",
}
# Direcciones de ejemplo de plantillas, servicios técnicos y falsos positivos habituales.
JUNK_DOMAINS = {
    "example.com", "example.org", "example.net", "domain.com", "email.com", "yourdomain.com", "tudominio.com",
    "dominio.com", "company.com", "mysite.com", "yoursite.com", "website.com", "site.com", "test.com",
    "sentry.io", "sentry-next.wixpress.com", "wixpress.com", "wix.com", "godaddy.com", "squarespace.com",
    "tyler.com", "mail.ru", "localhost", "placeholder.com", "correo.com", "empresa.com", "ejemplo.com",
    "ingest.sentry.io", "sentry.wixpress.com", "w3.org", "schema.org", "jquery.com", "wordpress.org",
}
JUNK_LOCAL = re.compile(r"^(?:name|nombre|user|usuario|your|tu|email|correo|test|demo|someone|something|john|jane|"
                        r"johndoe|info@info|noreply|no-reply|donotreply|privacy|abuse|postmaster|webmaster|"
                        r"hostmaster|mailer-daemon)$", re.I)
ASSET_SUFFIX = re.compile(r"\.(?:png|jpe?g|gif|webp|svg|avif|css|js|ico|woff2?)$", re.I)
ROLE_LOCAL = re.compile(r"^(?:info|hola|hello|contact[oe]?|contact|reservas?|bookings?|booking|reception|recepcion|"
                        r"oficina|office|admin|administracion|ventas|sales|comercial|clinica|citas|eventos|events|"
                        r"enquiries|inquiries|ibiza|mail|correo|atencion|studio|estudio)$", re.I)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.").rstrip(".")


def decode_cfemail(hexstr: str) -> str:
    """Desofusca el email que Cloudflare guarda en data-cfemail."""
    try:
        data = bytes.fromhex(hexstr)
        key = data[0]
        return "".join(chr(b ^ key) for b in data[1:])
    except (ValueError, IndexError):
        return ""


def clean(email: str) -> str:
    email = unquote(htmllib.unescape(email)).strip().strip(".,;:()[]<>\"'").lower()
    email = email.removeprefix("mailto:")
    return email if EMAIL_RX.fullmatch(email) else ""


def is_junk(email: str) -> bool:
    local, _, domain = email.partition("@")
    if not local or not domain or ASSET_SUFFIX.search(email) or "@2x" in email or "@3x" in email:
        return True
    if domain in JUNK_DOMAINS or any(domain.endswith("." + junk) for junk in JUNK_DOMAINS):
        return True
    if JUNK_LOCAL.match(local) or re.fullmatch(r"[0-9a-f]{16,}", local):
        return True
    return False


def kind(email: str, site_url: str) -> str:
    domain = email.partition("@")[2]
    site = _host(site_url)
    if site and (domain == site or domain.endswith("." + site) or site.endswith("." + domain)):
        return "corporativo"
    if domain in FREE_DOMAINS:
        return "gratuito"
    return "otro"


def extract(html: str, page_url: str, site_url: str = "") -> list[dict]:
    """Emails de una página. Devuelve [{email, kind, source_url, how}] sin duplicados."""
    site_url = site_url or page_url
    found: dict[str, str] = {}
    for match in MAILTO_RX.finditer(html):
        for part in match.group(1).split(","):
            if email := clean(part):
                found.setdefault(email, "mailto")
    for regex in (CFEMAIL_RX, CFLINK_RX):
        for match in regex.finditer(html):
            if email := clean(decode_cfemail(match.group(1))):
                found.setdefault(email, "cloudflare")
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", text))
    for match in EMAIL_RX.finditer(text):
        if email := clean(match.group(0)):
            found.setdefault(email, "texto")
    for match in OBFUSCATED_RX.finditer(text):
        if email := clean(f"{match.group(1)}@{match.group(2)}.{match.group(3)}"):
            found.setdefault(email, "ofuscado")
    return [{"email": email, "kind": kind(email, site_url), "source_url": page_url, "how": how}
            for email, how in found.items() if not is_junk(email)]


def rank(contacts: list[dict]) -> list[dict]:
    """Mejor primero: corporativo de rol (info@, hola@...), corporativo, gratuito, otro."""
    order = {"corporativo": 0, "gratuito": 1, "otro": 2}

    def key(item: dict):
        local = item["email"].partition("@")[0]
        return (order.get(item["kind"], 3), 0 if ROLE_LOCAL.match(local) else 1, item["email"])

    unique = {}
    for item in contacts:
        unique.setdefault(item["email"], item)
    return sorted(unique.values(), key=key)


@lru_cache(maxsize=1024)
def mx_ok(domain: str) -> bool | None:
    """True si el dominio acepta correo (registro MX o A). None si no se pudo comprobar."""
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return None
    resolver = dns.resolver.Resolver()
    resolver.lifetime = 4
    try:
        resolver.resolve(domain, "MX")
        return True
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        try:
            resolver.resolve(domain, "A")
            return True
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            return False
        except dns.exception.DNSException:
            return None
    except dns.exception.DNSException:
        return None
