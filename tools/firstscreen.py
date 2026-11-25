#!/usr/bin/env python3
"""Datos para el 'test de los 5 segundos': qué ve un visitante al entrar y si se entiende el
negocio. Lee raw/home.html y raw/pages/*.html (sin red) y escribe derived/first_screen.json.

Aquí NO se juzga nada: se extrae lo que el agente necesita para puntuar claridad,
conversión y confianza con la rúbrica de playbooks/web-renewal.md.

    uv run python tools/firstscreen.py <slug>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from urllib.parse import urlparse

from bs4 import BeautifulSoup

import common

GENERIC_H1_RX = re.compile(
    r"^(?:bienvenid[oa]s?|welcome|home|inicio|p[aá]gina\s+(?:principal|de\s+inicio)|index|sin\s+t[ií]tulo|untitled|hola)\b",
    re.I,
)
CTA_VERBS_RX = re.compile(
    r"\b(reserv\w*|contact\w*|llam\w*|pide\w*|pedir|solicit\w*|compra\w*|comprar|cita|presupuesto|"
    r"empieza\w*|descubre|ver\s+\w+|conoce\w*|book\w*|call|contact|get\s+\w+|request|buy|shop|order|"
    r"discover|learn\s+more|enquire|whatsapp)\b",
    re.I,
)
PLACE_RX = re.compile(
    r"\b(ibiza|eivissa|formentera|santa\s+eulalia|santa\s+eul[aà]ria|sant\s+antoni|san\s+antonio|"
    r"sant\s+josep|san\s+jos[eé]|sant\s+joan|san\s+juan|talamanca|jes[uú]s|baleares|balears|pitiusas)\b",
    re.I,
)
PERSONAL_MAIL_RX = re.compile(r"@(?:gmail|hotmail|outlook|yahoo|icloud|live|msn|proton(?:mail)?)\.", re.I)
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RX = re.compile(r"(?:\+34\s?)?\b(?:[6-9]\d{2}[\s.-]?\d{3}[\s.-]?\d{3}|[6-9]\d{2}[\s.-]?\d{2}[\s.-]?\d{2}[\s.-]?\d{2})\b")
PLACEHOLDER_RX = re.compile(
    r"lorem\s+ipsum|texto\s+de\s+ejemplo|your\s+text\s+here|coming\s+soon|pr[oó]ximamente|"
    r"en\s+construcci[oó]n|under\s+construction|just\s+another\s+wordpress|sitio\s+web\s+nuevo",
    re.I,
)
REVIEWS_RX = re.compile(r"rese[ñn]as?|opiniones|reviews?|valoraciones|tripadvisor|testimonios?|testimonials?|lo\s+que\s+dicen", re.I)
ABOUT_RX = re.compile(r"sobre\s+nosotros|qui[eé]nes\s+somos|nuestra\s+historia|about(?:\s+us)?|equipo|team|nosotros", re.I)
ADDRESS_RX = re.compile(r"\b(?:calle|c/|carrer|avda\.?|avenida|av\.|paseo|pg\.|camí|camino|carretera|ctra\.?)\s+[\wÀ-ÿ.' -]{3,}|\b07\d{3}\b", re.I)
HOURS_RX = re.compile(r"horario|opening\s+hours|abierto\s+de|lunes|monday|\d{1,2}[:.]\d{2}\s*(?:-|a|–|to)\s*\d{1,2}[:.]\d{2}", re.I)
PRICE_RX = re.compile(r"\d+\s?€|€\s?\d+|\bdesde\s+\d+|\bprecios?\b|\btarifas?\b|\bprices?\b", re.I)
SOCIAL_HOSTS = ("instagram.com", "facebook.com", "linkedin.com", "tiktok.com", "youtube.com", "x.com", "twitter.com", "tripadvisor", "pinterest.com")
LANG_LABEL_RX = re.compile(r"^(?:es|en|de|fr|ca|it|nl|ru|espa[nñ]ol|english|deutsch|fran[cç]ais|catal[aà]|italiano)$", re.I)
SENTENCE_RX = re.compile(r"(?<=[.!?])\s+")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _first_words(soup: BeautifulSoup, n: int) -> str:
    body = BeautifulSoup(str(soup), "html.parser")
    for tag in body(["script", "style", "noscript", "template", "nav", "header", "footer", "svg", "form"]):
        tag.decompose()
    root = body.find("main") or body.body or body
    return " ".join(_clean(root.get_text(" ", strip=True)).split()[:n])


def _nav_labels(soup: BeautifulSoup) -> list[str]:
    scope = soup.find("nav") or soup.find("header") or soup
    labels: list[str] = []
    for a in scope.find_all("a"):
        text = _clean(a.get_text(" ", strip=True))
        if 1 <= len(text) <= 40 and text.lower() not in (x.lower() for x in labels):
            labels.append(text)
        if len(labels) >= 12:
            break
    return labels


def _ctas(soup: BeautifulSoup) -> list[dict]:
    out: list[dict] = []
    for el in soup.find_all(["a", "button"]):
        text = _clean(el.get_text(" ", strip=True))
        classes = " ".join(el.get("class") or [])
        looks_button = el.name == "button" or re.search(r"\b(?:btn|button|cta|boton)\b", classes, re.I)
        if not text or len(text) > 50:
            continue
        if looks_button or CTA_VERBS_RX.search(text):
            href = el.get("href", "") if el.name == "a" else ""
            if href.startswith("#") and not looks_button:
                continue
            item = {"text": text, "href": href[:120], "button_styled": bool(looks_button)}
            if item not in out:
                out.append(item)
        if len(out) >= 8:
            break
    return out


def analyze(home_html: str, other_html: list[str], current_year: int) -> dict:
    soup = BeautifulSoup(home_html, "html.parser")
    all_html = "\n".join([home_html, *other_html])
    all_soup = BeautifulSoup(all_html, "html.parser")
    text_all = _clean(BeautifulSoup(re.sub(r"<(script|style)\b.*?</\1>", " ", all_html, flags=re.S | re.I), "html.parser").get_text(" ", strip=True))

    title = _clean(soup.title.get_text()) if soup.title else ""
    h1s = [_clean(h.get_text(" ", strip=True)) for h in soup.find_all("h1")]
    h2s = [_clean(h.get_text(" ", strip=True)) for h in soup.find_all("h2")][:6]
    hero = _first_words(soup, 120)
    desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    desc = _clean(desc_tag.get("content", "")) if desc_tag else ""

    header = soup.find("header") or soup.find("nav")
    header_html = str(header) if header else ""
    contact_in_header = bool(re.search(r"href=[\"'](?:tel:|mailto:|https?://wa\.me|https?://api\.whatsapp)", header_html, re.I)) \
        or bool(PHONE_RX.search(_clean(header.get_text(" ", strip=True)))) if header else False

    emails = sorted({e for e in EMAIL_RX.findall(text_all + " " + " ".join(re.findall(r"mailto:([^\"'?]+)", all_html)))
                     if not e.lower().endswith((".png", ".jpg", ".webp", ".svg"))})
    corporate = [e for e in emails if not PERSONAL_MAIL_RX.search(e)]
    phones = sorted({re.sub(r"\D", "", p) for p in PHONE_RX.findall(text_all)})[:3]

    hrefs = [a["href"] for a in all_soup.find_all("a", href=True)]
    social = sorted({h for s in SOCIAL_HOSTS for h in [s] if any(s in x for x in hrefs)})
    lang_links = []
    for a in soup.find_all("a", href=True):
        label = _clean(a.get_text(" ", strip=True))
        path = urlparse(a["href"]).path.lower()
        if LANG_LABEL_RX.match(label) or re.match(r"^/(?:en|de|fr|ca|es|it|nl)/?$", path) or a.get("hreflang"):
            lang_links.append(label or path)
    hreflangs = [l.get("hreflang") for l in soup.find_all("link", rel="alternate") if l.get("hreflang")]

    nav_text = " ".join(_nav_labels(soup))
    dates = [int(y) for y in re.findall(r"\b(20[0-3]\d)\b", " ".join(
        [t.get("datetime", "") + " " + t.get_text() for t in all_soup.find_all("time")]
        + re.findall(r"(?:publicad[oa]|posted|actualizad[oa]|updated)[^<]{0,30}(20[0-3]\d)", text_all, re.I)))
        if int(y) <= current_year]

    sentences = [s for s in SENTENCE_RX.split(text_all) if len(s.split()) >= 3]
    avg = round(sum(len(s.split()) for s in sentences) / len(sentences), 1) if sentences else 0
    main_h1 = h1s[0] if h1s else ""
    first_block = " ".join([title, main_h1, hero])

    return {
        "generated": common.now_iso(),
        "title": title,
        "meta_description": desc,
        "h1_texts": h1s[:4],
        "h2_texts": h2s,
        "no_h1": not h1s,
        "generic_h1": bool(main_h1 and GENERIC_H1_RX.search(main_h1)),
        "hero_text": hero,
        "hero_words": len(hero.split()),
        "nav_labels": _nav_labels(soup),
        "ctas": _ctas(soup),
        "contact_in_header": contact_in_header,
        "place_in_title_h1_hero": sorted({m.group(0).lower() for m in PLACE_RX.finditer(first_block)}),
        "contact": {"phones": phones, "corporate_emails": corporate[:3], "personal_domain_emails_found": len(emails) - len(corporate)},
        "trust": {
            "reviews_or_testimonials": bool(REVIEWS_RX.search(text_all)),
            "about_or_team": bool(ABOUT_RX.search(nav_text)) or bool(ABOUT_RX.search(" ".join(_clean(a.get_text()) for a in all_soup.find_all("a")))),
            "address": bool(ADDRESS_RX.search(text_all)),
            "opening_hours": bool(HOURS_RX.search(text_all)),
            "prices_visible": bool(PRICE_RX.search(text_all)),
            "social_networks": social,
        },
        "languages": {"html_lang": (soup.html.get("lang") if soup.html else "") or "", "hreflang": hreflangs, "switcher_links": lang_links[:6]},
        "freshness": {"latest_dated_year": max(dates) if dates else None, "has_blog_link": bool(re.search(r"\bblog|noticias|news\b", nav_text, re.I))},
        "content_flags": {
            "placeholder_text": bool(PLACEHOLDER_RX.search(text_all)),
            "words_in_home": len(_clean(BeautifulSoup(re.sub(r"<(script|style)\b.*?</\1>", " ", home_html, flags=re.S | re.I), "html.parser").get_text(" ", strip=True)).split()),
            "avg_sentence_words": avg,
        },
        "note": "Extracción mecánica. La claridad y la confianza las puntúa el agente con playbooks/web-renewal.md.",
    }


def run(slug: str) -> dict:
    base = common.prospect_dir(slug)
    home = base / "raw" / "home.html"
    if not home.exists():
        raise FileNotFoundError(f"Falta {home}: ejecuta antes tools/fetch.py {slug}")
    pages = sorted((base / "raw" / "pages").glob("*.html")) if (base / "raw" / "pages").exists() else []
    stack_path = base / "derived" / "stack.json"
    year = json.loads(stack_path.read_text(encoding="utf-8")).get("current_year") if stack_path.exists() else None
    from datetime import date
    result = analyze(
        home.read_text(encoding="utf-8", errors="replace"),
        [p.read_text(encoding="utf-8", errors="replace") for p in pages],
        year or date.today().year,
    )
    (base / "derived").mkdir(parents=True, exist_ok=True)
    (base / "derived" / "first_screen.json").write_text(json.dumps(result, indent=4, ensure_ascii=False) + "\n", "utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Datos para el test de los 5 segundos.")
    ap.add_argument("slug")
    args = ap.parse_args(argv)
    try:
        r = run(args.slug)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps({
        "h1": r["h1_texts"][:1], "generic_h1": r["generic_h1"], "hero_words": r["hero_words"],
        "ctas": len(r["ctas"]), "place_mentioned": r["place_in_title_h1_hero"],
        "trust_flags": [k for k, v in r["trust"].items() if v],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
