#!/usr/bin/env python3
"""Descarga PASIVA de la web pública de un prospecto.

Solo peticiones GET a: la home, /robots.txt, el sitemap declarado (o /sitemap.xml) y unas
pocas páginas internas enlazadas desde la home. Sin login, sin formularios, sin rutas
adivinadas, respetando robots.txt en las páginas internas y con pausa entre peticiones.
Todo se guarda en prospects/<slug>/raw/.

    uv run python tools/fetch.py <slug> [url] [--max-pages 4] [--delay 1.0]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

import common

USER_AGENT = os.environ.get(
    "PROSPECTING_UA", "ProspectingBot/1.0 (+https://impablo.dev; analisis web pasivo)"
)
MAX_BYTES = 2_000_000
CSS_MAX_BYTES = 600_000
SKIP_EXT = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".avif", ".zip", ".mp4", ".mp3",
    ".doc", ".docx", ".xls", ".xlsx", ".css", ".js", ".xml", ".ico",
)
# Nunca se piden páginas de acceso, carrito o administración
SKIP_PATH_WORDS = (
    "wp-login", "wp-admin", "login", "signin", "sign-in", "account", "cuenta", "mi-cuenta",
    "cart", "carrito", "checkout", "pago", "admin", "logout", "feed", "xmlrpc",
)
PRIORITY_WORDS = (
    "servicio", "service", "sobre", "about", "nosotros", "quienes", "contacto", "contact",
    "reserva", "booking", "precio", "tarifa", "price", "equipo", "team", "tienda", "shop",
    "blog", "galeria", "gallery", "habitaciones", "rooms", "carta", "menu", "proyectos",
)


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def make_client(verify: bool = True) -> httpx.Client:
    return httpx.Client(
        follow_redirects=True,
        timeout=15.0,
        verify=verify,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "es-ES,es;q=0.9,en;q=0.5"},
    )


def fetch_one(client: httpx.Client, url: str, max_bytes: int = MAX_BYTES) -> dict:
    """GET con límite de tamaño. Nunca lanza: devuelve ok/error."""
    t0 = time.monotonic()
    out: dict = {"requested_url": url, "ok": False}
    try:
        with client.stream("GET", url) as resp:
            chunks, size = [], 0
            for chunk in resp.iter_bytes():
                size += len(chunk)
                chunks.append(chunk)
                if size > max_bytes:
                    out["truncated"] = True
                    break
            body = b"".join(chunks)[:max_bytes]
            headers = {k.lower(): v for k, v in resp.headers.items()}
            out.update(
                ok=True,
                status=resp.status_code,
                final_url=str(resp.url),
                headers=headers,
                set_cookie=resp.headers.get_list("set-cookie"),
                redirects=[{"status": h.status_code, "url": str(h.url)} for h in resp.history],
                size=size,
                text=body.decode(resp.encoding or "utf-8", errors="replace"),
            )
    except httpx.HTTPError as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    out["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
    return out


def fetch_home(url: str) -> tuple[dict, bool]:
    """Descarga la home. Si el certificado falla, reintenta sin verificar solo para poder
    analizar el contenido y deja constancia en tls_error. Devuelve (resultado, insecure)."""
    with make_client() as client:
        res = fetch_one(client, url)
    if res.get("error") and re.search(r"CERTIFICATE|SSL", res["error"], re.I):
        with make_client(verify=False) as client:
            res2 = fetch_one(client, url)
        res2["tls_error"] = res["error"]
        return res2, True
    return res, False


def _join(base_url: str, href: str) -> str:
    """urljoin que ignora enlaces rotos (p. ej. href="[url_boton]" de una plantilla sin rellenar)."""
    try:
        url, _ = urldefrag(urljoin(base_url, href))
        urlparse(url)
    except ValueError:
        return ""
    return url


def pick_internal_links(html: str, base_url: str, limit: int) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    base_host = _host(base_url)
    seen: set[tuple[str, str]] = set()
    scored: list[tuple[int, int, str]] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.lower().startswith(("mailto:", "tel:", "javascript:", "#", "sms:", "whatsapp:")):
            continue
        url = _join(base_url, href)
        if not url:
            continue
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or _host(url) != base_host:
            continue
        path = parsed.path.lower()
        if path.endswith(SKIP_EXT) or any(w in path for w in SKIP_PATH_WORDS):
            continue
        key = (path.rstrip("/") or "/", parsed.query)
        if key[0] == "/" or key in seen:
            continue
        seen.add(key)
        text = (a.get_text(" ", strip=True) + " " + path).lower()
        score = sum(1 for w in PRIORITY_WORDS if w in text)
        scored.append((-score, len(path), url))
    scored.sort()
    return [u for _, _, u in scored[:limit]]


def pick_stylesheets(html: str, base_url: str, limit: int) -> list[str]:
    """Hojas de estilo del mismo sitio enlazadas desde la home (las que cargaría un navegador)."""
    soup = BeautifulSoup(html, "html.parser")
    base_host = _host(base_url)
    out: list[str] = []
    for link in soup.find_all("link", href=True):
        if "stylesheet" not in (link.get("rel") or []):
            continue
        url = _join(base_url, link["href"].strip())
        if not url:
            continue
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or _host(url) != base_host:
            continue
        if url not in out:
            out.append(url)
    return out[:limit]


def parse_sitemap_urls(xml: str) -> dict:
    return {
        "locs": len(re.findall(r"<loc>", xml, re.I)),
        "is_index": bool(re.search(r"<sitemapindex", xml, re.I)),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Descarga pasiva de la web de un prospecto.")
    ap.add_argument("slug")
    ap.add_argument("url", nargs="?")
    ap.add_argument("--max-pages", type=int, default=4, help="Páginas internas a descargar")
    ap.add_argument("--max-css", type=int, default=3, help="Hojas de estilo propias a descargar")
    ap.add_argument("--delay", type=float, default=1.0, help="Segundos entre peticiones")
    args = ap.parse_args(argv)

    meta = common.load_meta(args.slug)
    start = args.url or meta.get("url")
    if not start:
        print("No hay URL: pásala como argumento o ponla en meta.json", file=sys.stderr)
        return 2
    start = common.normalize_url(start)
    raw = common.prospect_dir(args.slug) / "raw"
    (raw / "pages").mkdir(parents=True, exist_ok=True)
    (raw / "css").mkdir(parents=True, exist_ok=True)
    log: dict = {"slug": args.slug, "start_url": start, "fetched_at": common.now_iso(),
                 "user_agent": USER_AGENT, "pages": []}

    home, insecure = fetch_home(start)
    if not home.get("ok"):
        log["error"] = home.get("error")
        (raw / "fetch_log.json").write_text(json.dumps(log, indent=4, ensure_ascii=False) + "\n", "utf-8")
        print(f"No se pudo abrir {start}: {home.get('error')}", file=sys.stderr)
        return 3

    html = home.pop("text")
    (raw / "home.html").write_text(html, encoding="utf-8")
    (raw / "home.headers.json").write_text(json.dumps(home, indent=4, ensure_ascii=False) + "\n", "utf-8")
    log["pages"].append({"file": "raw/home.html", "url": home["final_url"], "status": home["status"]})

    final = home["final_url"]
    origin = f"{urlparse(final).scheme}://{urlparse(final).netloc}"

    with make_client(verify=not insecure) as client:
        # robots.txt
        time.sleep(args.delay)
        robots = fetch_one(client, origin + "/robots.txt")
        rp = RobotFileParser()
        robots_text = ""
        if robots.get("ok") and robots.get("status") == 200:
            robots_text = robots["text"]
            (raw / "robots.txt").write_text(robots_text, encoding="utf-8")
            rp.parse(robots_text.splitlines())
        else:
            rp.parse([])
        log["robots"] = {"status": robots.get("status"), "error": robots.get("error")}

        # sitemap
        sm = re.search(r"(?im)^\s*sitemap:\s*(\S+)", robots_text)
        sitemap_url = sm.group(1) if sm else origin + "/sitemap.xml"
        time.sleep(args.delay)
        sitemap = fetch_one(client, sitemap_url)
        log["sitemap"] = {"url": sitemap_url, "status": sitemap.get("status"), "error": sitemap.get("error")}
        if sitemap.get("ok") and sitemap.get("status") == 200:
            (raw / "sitemap.xml").write_text(sitemap["text"], encoding="utf-8")
            log["sitemap"].update(parse_sitemap_urls(sitemap["text"]))

        # páginas internas: se piden candidatas de sobra para poder saltar las que robots.txt
        # prohíbe sin perder huecos
        saved = 0
        for link in pick_internal_links(html, final, args.max_pages * 3):
            if saved >= args.max_pages:
                break
            if not rp.can_fetch(USER_AGENT, link):
                log["pages"].append({"url": link, "skipped": "robots.txt"})
                continue
            time.sleep(args.delay)
            res = fetch_one(client, link)
            if not res.get("ok"):
                log["pages"].append({"url": link, "error": res.get("error")})
                continue
            saved += 1
            path = urlparse(link).path
            name = f"{saved:02d}-{common.slugify(path) if path.strip('/') else 'page'}.html"
            (raw / "pages" / name).write_text(res["text"], encoding="utf-8")
            log["pages"].append({"file": f"raw/pages/{name}", "url": res["final_url"], "status": res["status"]})

        # hojas de estilo propias de la home: sirven para saber si el CSS es moderno
        # (media queries, flex/grid). Mismo sitio, con tope de tamaño y respetando robots.txt
        log["css"] = []
        saved_css = 0
        for css_url in pick_stylesheets(html, final, args.max_css * 2):
            if saved_css >= args.max_css:
                break
            if not rp.can_fetch(USER_AGENT, css_url):
                log["css"].append({"url": css_url, "skipped": "robots.txt"})
                continue
            time.sleep(args.delay)
            res = fetch_one(client, css_url, max_bytes=CSS_MAX_BYTES)
            if not res.get("ok") or res.get("status") != 200:
                log["css"].append({"url": css_url, "error": res.get("error") or res.get("status")})
                continue
            saved_css += 1
            name = f"{saved_css:02d}-{common.slugify(urlparse(css_url).path.rsplit('/', 1)[-1] or 'style')}.css"
            (raw / "css" / name).write_text(res["text"], encoding="utf-8")
            log["css"].append({"file": f"raw/css/{name}", "url": res["final_url"], "bytes": res["size"]})

    if home.get("tls_error") or insecure:
        log["tls_error"] = home.get("tls_error")
    (raw / "fetch_log.json").write_text(json.dumps(log, indent=4, ensure_ascii=False) + "\n", "utf-8")
    print(json.dumps({"slug": args.slug, "pages": len(log["pages"]), "final_url": final,
                      "status": home["status"], "tls_error": bool(home.get("tls_error"))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
