#!/usr/bin/env python3
"""Detecta tecnologías, señales on-page y hallazgos de seguridad PASIVOS a partir de lo que
ya descargó fetch.py. No hace ninguna petición de red.

    uv run python tools/stack.py <slug>

Escribe prospects/<slug>/derived/stack.json y el texto visible de cada página en
derived/text/.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

import common

SIGNATURES = json.loads((Path(__file__).parent / "signatures.json").read_text(encoding="utf-8"))["technologies"]

PRIVACY_RX = re.compile(r"privacidad|privacy|protecci[oó]n de datos|datenschutz", re.I)
LEGAL_RX = re.compile(r"aviso legal|legal notice|impressum|condiciones de uso|terms", re.I)
COOKIES_RX = re.compile(r"cookies?", re.I)
COPYRIGHT_RX = re.compile(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d{2}|19\d{2})", re.I)

WP_INSTALLER_URL_RX = re.compile(r"/wp-admin/(setup-config|install)\.php", re.I)
WP_INSTALLER_HTML_RX = re.compile(
    r"Setup Configuration File|setup-config\.php|Welcome to WordPress\.\s*Before getting started"
    r"|WordPress\s*(?:&rsaquo;|›)\s*Installation|Antes de empezar, necesitamos",
    re.I,
)
DB_ERROR_RX = re.compile(
    r"Error establishing a database connection|Error al establecer una conexi[oó]n con la base de datos", re.I
)
PHP_ERROR_RX = re.compile(
    r"(?:Fatal error|Parse error|Warning|Notice|Deprecated)\s*:\s.{0,200}?\son line\s*(?:<b>)?\d+", re.I | re.S
)


# --------------------------------------------------------------------------- utilidades
def _short(text: str, n: int = 90) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def visible_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


class Ctx:
    """Todo lo que las firmas pueden mirar."""

    def __init__(self, home_html: str, headers: dict, cookies: list[str], other_html: list[str]):
        self.html = "\n".join([home_html, *other_html])
        soup = BeautifulSoup(self.html, "html.parser")
        self.assets = [t["src"] for t in soup.find_all("script", src=True)] + [
            t["href"] for t in soup.find_all("link", href=True)
            if "stylesheet" in (t.get("rel") or [])
        ]
        home_soup = BeautifulSoup(home_html, "html.parser")
        self.meta = {}
        for tag in home_soup.find_all("meta"):
            key = (tag.get("name") or tag.get("property") or "").lower()
            if key and key not in self.meta:
                self.meta[key] = tag.get("content", "")
        self.headers = {k.lower(): v for k, v in headers.items()}
        self.cookies = "; ".join(cookies)


def detect(sig: dict, ctx: Ctx) -> str | None:
    """Devuelve la evidencia (texto) si la firma coincide, o None."""
    for rx in sig.get("html", []):
        m = re.search(rx, ctx.html, re.I)
        if m:
            return f"html: {_short(m.group(0))}"
    for rx in sig.get("assets", []):
        for asset in ctx.assets:
            if re.search(rx, asset, re.I):
                return f"asset: {_short(asset)}"
    for name, rx in sig.get("meta", {}).items():
        value = ctx.meta.get(name.lower(), "")
        if value and re.search(rx, value, re.I):
            return f"meta {name}: {_short(value)}"
    for name, rx in sig.get("headers", {}).items():
        value = ctx.headers.get(name.lower())
        if value is not None and re.search(rx, value, re.I):
            return f"header {name}: {_short(value)}"
    for rx in sig.get("cookies", []):
        if re.search(rx, ctx.cookies, re.I):
            return f"cookie: {rx}"
    return None


def find_version(sig: dict, ctx: Ctx) -> str | None:
    for spec in sig.get("version", []):
        source = spec["from"]
        if source.startswith("meta:"):
            haystack = [ctx.meta.get(source[5:], "")]
        elif source.startswith("header:"):
            haystack = [ctx.headers.get(source[7:], "")]
        elif source == "assets":
            haystack = ctx.assets
        else:
            haystack = [ctx.html]
        for text in haystack:
            m = re.search(spec["regex"], text or "", re.I)
            if m and m.groups():
                return m.group(1)
    return None


# --------------------------------------------------------------------------- señales
def page_signals(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    desc = (desc_tag.get("content") or "").strip() if desc_tag else ""
    robots_tag = soup.find("meta", attrs={"name": re.compile(r"^robots$", re.I)})
    robots = (robots_tag.get("content") or "").lower() if robots_tag else ""
    canonical = soup.find("link", rel="canonical")
    h1s = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]
    hreflangs = [
        l.get("hreflang") for l in soup.find_all("link", rel="alternate") if l.get("hreflang")
    ]

    schema_types: list[str] = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        items = data.get("@graph", [data]) if isinstance(data, dict) else data
        for item in items if isinstance(items, list) else [items]:
            kind = item.get("@type") if isinstance(item, dict) else None
            if isinstance(kind, list):
                schema_types.extend(str(k) for k in kind)
            elif kind:
                schema_types.append(str(kind))

    imgs = soup.find_all("img")
    missing_alt = sum(1 for i in imgs if not (i.get("alt") or "").strip())
    anchors = soup.find_all("a", href=True)
    hrefs = [a["href"] for a in anchors]
    link_texts = [(a.get_text(" ", strip=True) + " " + a["href"]) for a in anchors]
    years = [int(y) for y in COPYRIGHT_RX.findall(html)]
    text = visible_text(html)

    return {
        "title": title,
        "title_len": len(title),
        "meta_description": desc,
        "meta_description_len": len(desc),
        "h1_count": len(h1s),
        "h1_texts": h1s[:5],
        "lang": (soup.html.get("lang") if soup.html else None) or "",
        "viewport": bool(soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})),
        "canonical": canonical.get("href") if canonical else "",
        "noindex": "noindex" in robots,
        "hreflang": hreflangs,
        "schema_types": sorted(set(schema_types)),
        "open_graph": bool(soup.find("meta", property=re.compile(r"^og:", re.I))),
        "image_count": len(imgs),
        "images_missing_alt": missing_alt,
        "has_form": bool(soup.find("form")),
        "has_tel": any(h.lower().startswith("tel:") for h in hrefs),
        "has_whatsapp": any("wa.me/" in h or "whatsapp.com/send" in h for h in hrefs),
        "has_mailto": any(h.lower().startswith("mailto:") for h in hrefs),
        "has_privacy_link": any(PRIVACY_RX.search(t) for t in link_texts),
        "has_legal_notice_link": any(LEGAL_RX.search(t) for t in link_texts),
        "has_cookie_policy_link": any(COOKIES_RX.search(t) for t in link_texts),
        "copyright_year": max(years) if years else None,
        "word_count": len(text.split()),
        "visible_text": text,
    }


def security_findings(home_html: str, hinfo: dict, signals: dict, techs: list[dict]) -> list[dict]:
    """Hallazgos PASIVOS: solo lo que ya apareció en las páginas descargadas."""
    findings: list[dict] = []

    def add(fid: str, severity: str, title: str, evidence: str) -> None:
        findings.append({"id": fid, "severity": severity, "title": title, "evidence": evidence})

    final_url = hinfo.get("final_url", "")
    headers = {k.lower(): v for k, v in hinfo.get("headers", {}).items()}
    https = final_url.startswith("https://")

    installer_html = WP_INSTALLER_HTML_RX.search(home_html)
    if WP_INSTALLER_URL_RX.search(final_url) or installer_html:
        marker = _short(installer_html.group(0)) if installer_html else "(solo en la URL)"
        add("wp_installer_exposed", "high",
            "Instalador de WordPress accesible públicamente",
            f"final_url={final_url}; marca en HTML: {marker}")
    if hinfo.get("tls_error"):
        add("tls_invalid", "high", "Certificado TLS inválido, caducado o no confiable", _short(hinfo["tls_error"]))
    if final_url and not https:
        add("no_https", "medium", "El sitio se sirve sin HTTPS", f"final_url={final_url}")
    if re.match(r"\s*Index of /", signals.get("title", ""), re.I) or re.search(r"<h1>\s*Index of /", home_html, re.I):
        add("directory_listing", "medium", "Listado de directorios abierto", f"title={signals.get('title')}")
    if DB_ERROR_RX.search(home_html):
        add("db_error", "medium", "La web muestra un error de conexión con la base de datos",
            _short(DB_ERROR_RX.search(home_html).group(0)))
    m = PHP_ERROR_RX.search(home_html)
    if m:
        add("php_errors_visible", "medium", "Errores de PHP visibles en la página", _short(m.group(0)))
    if https and re.search(r"""\bsrc=["']http://""", home_html, re.I):
        add("mixed_content", "low", "Recursos cargados por HTTP dentro de una página HTTPS", "src=\"http://...\"")

    server = headers.get("server", "")
    if re.search(r"/\d", server):
        add("server_version_exposed", "low", "La cabecera Server revela la versión", f"server: {server}")
    php = re.search(r"PHP/(\d+)\.(\d+)", headers.get("x-powered-by", ""))
    if php and (int(php.group(1)), int(php.group(2))) < (8, 1):
        add("php_eol", "low", "Versión de PHP sin soporte", f"x-powered-by: {headers['x-powered-by']}")

    if https:
        missing = [name for name in ("strict-transport-security", "x-content-type-options",
                                     "referrer-policy") if name not in headers]
        if "content-security-policy" not in headers and "x-frame-options" not in headers:
            missing.append("content-security-policy/x-frame-options")
        if missing:
            add("security_headers_missing", "info", "Faltan cabeceras de seguridad habituales", ", ".join(missing))
    return findings


# --------------------------------------------------------------------------- análisis
def analyze(home_html: str, hinfo: dict, other_html: list[str] | None = None) -> dict:
    other_html = other_html or []
    ctx = Ctx(home_html, hinfo.get("headers", {}), hinfo.get("set_cookie", []), other_html)
    techs = []
    for sig in SIGNATURES:
        evidence = detect(sig, ctx)
        if evidence:
            techs.append({
                "name": sig["name"], "category": sig["category"],
                "version": find_version(sig, ctx), "evidence": evidence,
            })
    signals = page_signals(home_html)
    signals.pop("visible_text")
    final_url = hinfo.get("final_url", "")
    signals.update(
        https=final_url.startswith("https://"),
        http_status=hinfo.get("status"),
        redirect_hops=len(hinfo.get("redirects", [])),
        final_url=final_url,
        analytics=any(t["category"] == "analytics" for t in techs),
        consent_tool=any(t["category"] == "consent" for t in techs),
        booking_widget=any(t["category"] == "booking" for t in techs),
    )
    return {
        "generated": common.now_iso(),
        "technologies": techs,
        "signals": signals,
        "security_findings": security_findings(home_html, hinfo, signals, techs),
    }


def run(slug: str) -> dict:
    base = common.prospect_dir(slug)
    raw = base / "raw"
    home_path = raw / "home.html"
    if not home_path.exists():
        raise FileNotFoundError(f"Falta {home_path}: ejecuta antes tools/fetch.py {slug}")
    hinfo = json.loads((raw / "home.headers.json").read_text(encoding="utf-8"))
    home_html = home_path.read_text(encoding="utf-8", errors="replace")
    page_files = sorted((raw / "pages").glob("*.html")) if (raw / "pages").exists() else []
    other = [p.read_text(encoding="utf-8", errors="replace") for p in page_files]

    result = analyze(home_html, hinfo, other)
    if hinfo.get("tls_error") is None and (raw / "fetch_log.json").exists():
        log = json.loads((raw / "fetch_log.json").read_text(encoding="utf-8"))
        if log.get("tls_error"):
            hinfo["tls_error"] = log["tls_error"]
            result = analyze(home_html, hinfo, other)

    log_path = raw / "fetch_log.json"
    sitemap = {}
    if log_path.exists():
        sitemap = json.loads(log_path.read_text(encoding="utf-8")).get("sitemap", {})
    result["signals"]["sitemap"] = bool(sitemap.get("status") == 200 and sitemap.get("locs", 0) > 0)
    result["signals"]["robots_txt"] = (raw / "robots.txt").exists()

    summaries = [{"file": "raw/home.html", "title": result["signals"]["title"],
                  "h1_count": result["signals"]["h1_count"], "words": result["signals"]["word_count"]}]
    text_dir = base / "derived" / "text"
    text_dir.mkdir(parents=True, exist_ok=True)
    (text_dir / "home.txt").write_text(visible_text(home_html)[:20000] + "\n", encoding="utf-8")
    for path, html in zip(page_files, other):
        sig = page_signals(html)
        summaries.append({"file": f"raw/pages/{path.name}", "title": sig["title"],
                          "h1_count": sig["h1_count"], "words": sig["word_count"]})
        (text_dir / f"{path.stem}.txt").write_text(sig["visible_text"][:20000] + "\n", encoding="utf-8")
    result["pages"] = summaries
    result["current_year"] = date.today().year

    (base / "derived").mkdir(parents=True, exist_ok=True)
    (base / "derived" / "stack.json").write_text(
        json.dumps(result, indent=4, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Detección pasiva de stack, señales y hallazgos.")
    ap.add_argument("slug")
    args = ap.parse_args(argv)
    try:
        result = run(args.slug)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    summary = {
        "technologies": [t["name"] + (f" {t['version']}" if t["version"] else "") for t in result["technologies"]],
        "security_findings": [(f["severity"], f["id"]) for f in result["security_findings"]],
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
