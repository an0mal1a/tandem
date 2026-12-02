"""Perfiles de Instagram y Facebook de un negocio: reconocerlos, normalizarlos y abrir el chat.

Sirve para el canal «redes» de la bandeja: un mensaje directo que Pablo envía desde su cuenta. La
bandeja no puede escribir el texto en el chat (Instagram y Messenger no lo permiten por enlace):
abre la conversación con el perfil y Pablo pega el mensaje.

Solo se usan perfiles que el negocio enlaza desde su ficha de Google o su web. Nada de buscar
perfiles ni de leer Instagram o Facebook automáticamente (sus condiciones lo prohíben).

    uv run python tools/social.py "https://www.instagram.com/canxumeu/?hl=es"
"""
from __future__ import annotations

import argparse
import re
from urllib.parse import parse_qs, urlparse

NETWORKS = {
    "instagram": {"label": "Instagram", "profile": "https://www.instagram.com/{handle}/", "chat": "https://ig.me/m/{handle}"},
    "facebook": {"label": "Facebook", "profile": "https://www.facebook.com/{handle}", "chat": "https://m.me/{handle}"},
}
HOSTS = {"instagram.com": "instagram", "instagr.am": "instagram", "facebook.com": "facebook", "fb.com": "facebook",
         "fb.me": "facebook", "m.me": "facebook", "ig.me": "instagram"}
# Rutas que no son un perfil: publicaciones, botones de compartir, plugins, páginas de la propia red...
NOT_PROFILE = {
    "instagram": {"p", "reel", "reels", "tv", "explore", "stories", "accounts", "direct", "about", "legal", "developer",
                  "web", "challenge", "privacy", "emails"},
    "facebook": {"sharer", "sharer.php", "share", "share.php", "dialog", "plugins", "tr", "events", "groups", "watch",
                 "photo", "photo.php", "photos", "story.php", "login", "login.php", "help", "policies", "hashtag",
                 "permalink.php", "marketplace", "gaming", "privacy", "legal", "business", "ads", "home.php",
                 "l.php", "video.php", "reel", "media", "notes", "search", "settings", "messages"},
}
HANDLE = {"instagram": re.compile(r"[A-Za-z0-9._]{1,30}\Z"), "facebook": re.compile(r"[A-Za-z0-9.\-]{1,80}\Z")}
HREF_RX = re.compile(r"""href\s*=\s*["']([^"'#\s]+)""", re.I)


def parse(raw: str) -> tuple[str, str] | None:
    """(red, usuario) de un enlace a un perfil, o None si no es un perfil de Instagram o Facebook.
    Acepta «@usuario» como Instagram."""
    raw = (raw or "").strip()
    if not raw:
        return None
    if raw.startswith("@"):
        handle = raw[1:].strip().rstrip("/")
        return ("instagram", handle.lower()) if HANDLE["instagram"].match(handle) else None
    url = urlparse(raw if "://" in raw else "https://" + raw)
    host = (url.hostname or "").lower()
    host = re.sub(r"^(www|m|web|mobile|business|es-es|es-la|l|lm)\.", "", host)
    network = HOSTS.get(host)
    if not network:
        return None
    parts = [p for p in url.path.split("/") if p]
    if network == "facebook":
        if parts[:1] == ["profile.php"]:
            found = parse_qs(url.query).get("id", [""])[0]
            return ("facebook", found) if found.isdigit() else None
        if parts[:1] in (["pages"], ["people"]):
            # /pages/<nombre>/<id>, /pages/category/<categoría>/<Nombre-id>/ (el id va al final del último tramo)
            found = re.search(r"(?:^|-)(\d{6,})\Z", parts[-1]) if len(parts) >= 3 else None
            return ("facebook", found.group(1)) if found else None
        if parts[:1] == ["pg"] and len(parts) >= 2:
            parts = parts[1:]
    if not parts or parts[0].lower() in NOT_PROFILE[network]:
        return None
    handle = parts[0].lower()
    if not HANDLE[network].match(handle) or handle.endswith(".php"):
        return None
    return network, handle


def normalize(raw: str) -> str:
    """Enlace canónico al perfil («https://www.instagram.com/canxumeu/»), o vacío si no lo es."""
    found = parse(raw)
    return NETWORKS[found[0]]["profile"].format(handle=found[1]) if found else ""


def network(raw: str) -> str:
    found = parse(raw)
    return found[0] if found else ""


def network_label(raw: str) -> str:
    """«Instagram», «Facebook» o «redes» si no se sabe."""
    found = parse(raw)
    return NETWORKS[found[0]]["label"] if found else "redes"


def pretty(raw: str) -> str:
    """«@canxumeu en Instagram» o «canxumeu en Facebook»."""
    found = parse(raw)
    if not found:
        return raw or ""
    net, handle = found
    return f"@{handle} en Instagram" if net == "instagram" else f"{handle} en Facebook"


def chat_link(raw: str) -> str:
    """Abre el chat con ese perfil (ig.me o m.me). Sin texto: esas redes no dejan rellenarlo."""
    found = parse(raw)
    return NETWORKS[found[0]]["chat"].format(handle=found[1]) if found else ""


def extract(html: str, limit: int = 4) -> list[str]:
    """Perfiles de Instagram y Facebook enlazados en una página (sin repetir, en orden)."""
    found: list[str] = []
    for href in HREF_RX.findall(html or ""):
        profile = normalize(href.replace("&amp;", "&"))
        if profile and profile not in found:
            found.append(profile)
        if len(found) >= limit:
            break
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url", help="enlace al perfil o @usuario")
    args = parser.parse_args(argv)
    profile = normalize(args.url)
    if not profile:
        print("No parece un perfil de Instagram ni de Facebook.")
        return 1
    print(f"{pretty(profile)}\nPerfil: {profile}\nChat:   {chat_link(profile)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
