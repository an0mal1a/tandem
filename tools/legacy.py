#!/usr/bin/env python3
"""Señales de obsolescencia de diseño y tecnología a partir de lo ya descargado.

No hace peticiones de red. Lee raw/home.html, raw/pages/*.html, raw/css/*.css y
derived/stack.json, y escribe derived/legacy.json con:

    design_signals   cosas que delatan un diseño antiguo (tablas de maquetación, <font>,
                     sin viewport, CSS sin media queries...)
    modern_signals   lo contrario (HTML5, flex/grid, srcset, lazy loading...)
    tech_signals     tecnología fuera de soporte o envejecida (WordPress < 6, PHP < 8.1...)
    estimated_era    época aproximada del diseño. Es una DEDUCCIÓN: se cita como [D]
    design_hint / tech_hint   sugerencia 0-3 para tools/assess.py (el agente decide)

    uv run python tools/legacy.py <slug>
"""
from __future__ import annotations

import argparse
import json
import re
import sys

from bs4 import BeautifulSoup

import common

POINTS = {"strong": 3, "medium": 2, "weak": 1}

OLD_DEFAULT_THEMES = re.compile(r"/themes/(twenty(?:ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen))/", re.I)
SPLASH_RX = re.compile(r"\b(entrar|enter(?:\s+site)?|skip\s+intro|saltar\s+intro|pulsa\s+para\s+entrar)\b", re.I)
COUNTER_RX = re.compile(r"contador\s+de\s+visitas|hit\s+counter|visitas\s*:?\s*\d{3,}|visitors?\s*:?\s*\d{3,}", re.I)
BEST_VIEWED_RX = re.compile(r"optimizad[oa]\s+para|mejor\s+visto\s+(?:con|en)|best\s+viewed\s+(?:with|in)|resoluci[oó]n\s+(?:de\s+)?1024", re.I)
LEGACY_GENERATOR_RX = re.compile(r"frontpage|dreamweaver|netobjects|iweb|microsoft\s+word|publisher|namo|coffeecup|sitebuilder", re.I)
FIXED_WIDTH_RX = re.compile(
    r"(?:body|#?wrapper|#?container|#?page|#?main|#?content|\.container)[^{}]{0,40}\{[^}]*?\bwidth\s*:\s*(9[4-9]\d|10[0-2]\d)px",
    re.I,
)


def _read_all(base, pattern: str) -> list[tuple[str, str]]:
    return [(str(p.relative_to(base)), p.read_text(encoding="utf-8", errors="replace"))
            for p in sorted(base.glob(pattern))]


def _major_minor(version: str | None) -> tuple[int, int] | None:
    if not version:
        return None
    m = re.match(r"(\d+)(?:\.(\d+))?", version)
    return (int(m.group(1)), int(m.group(2) or 0)) if m else None


def design_signals(htmls: list[str], css: list[str], signals: dict, year: int) -> tuple[list[dict], list[dict]]:
    legacy: list[dict] = []
    modern: list[dict] = []

    def bad(sid: str, weight: str, evidence: str) -> None:
        legacy.append({"id": sid, "weight": weight, "evidence": evidence})

    def good(sid: str, evidence: str) -> None:
        modern.append({"id": sid, "evidence": evidence})

    home = htmls[0] if htmls else ""
    blob = "\n".join(htmls)
    css_blob = "\n".join(css)
    # el CSS inline también cuenta
    for tag in BeautifulSoup(blob, "html.parser").find_all("style"):
        css_blob += "\n" + (tag.string or "")
    soup = BeautifulSoup(home, "html.parser")

    # ---------------------------------------------------------------- señales antiguas
    layout_tables = [
        t for t in soup.find_all("table")
        if not t.find("th") and (t.find("table") or t.get("cellpadding") or t.get("cellspacing") or t.get("bgcolor"))
    ]
    if layout_tables:
        bad("layout_tables", "strong", f"{len(layout_tables)} tabla(s) usadas para maquetar (anidadas o con cellpadding/bgcolor, sin <th>)")
    n_font = len(re.findall(r"<font\b", blob, re.I))
    if n_font:
        bad("font_tags", "strong", f"{n_font} etiquetas <font>")
    if re.search(r"<(marquee|blink)\b", blob, re.I):
        bad("marquee_blink", "strong", "Usa <marquee> o <blink>")
    if re.search(r"<frameset\b|<frame\s", blob, re.I):
        bad("frames", "strong", "Usa frames/frameset")
    if re.search(r"\.swf\b|application/x-shockwave-flash|swfobject", blob, re.I):
        bad("flash", "strong", "Contenido Flash (.swf)")
    if re.search(r"<center\b", blob, re.I):
        bad("center_tag", "medium", "Usa <center>")
    if re.search(r"""\b(?:src|background)=["'][^"']*(?:spacer|blank|pixel|clear)\.gif""", blob, re.I):
        bad("spacer_gif", "medium", "GIFs espaciadores para maquetar")
    if re.search(r"\busemap=", blob, re.I):
        bad("image_map", "medium", "Mapas de imagen (usemap)")
    if re.search(r"MM_swapImage|MM_preloadImages|onmouseover=[\"'][^\"']*(?:swap|MM_)", blob, re.I):
        bad("rollover_js", "medium", "Rollovers de Dreamweaver (MM_swapImage)")
    if re.search(r"<!--\[if\s+(?:lt|lte|IE)\s*(?:IE\s*)?\d", blob, re.I):
        bad("ie_conditionals", "medium", "Comentarios condicionales para Internet Explorer")
    if re.search(r"""\bbgcolor=["']#?\w+""", home, re.I) and not layout_tables:
        bad("bgcolor_attr", "weak", "Atributos bgcolor en el HTML")
    lowered = home.lstrip().lower()[:200]
    if not lowered.startswith("<!doctype"):
        bad("no_doctype", "medium", "Sin declaración doctype")
    elif re.match(r"<!doctype\s+html\s+public", lowered) or "xhtml" in lowered:
        bad("old_doctype", "medium", "Doctype HTML 4 / XHTML (no HTML5)")
    if not signals.get("viewport"):
        bad("no_viewport", "strong", "Sin meta viewport: no está pensada para móvil")
    if re.search(r"""charset=["']?(?:iso-8859-1|windows-1252)""", home, re.I):
        bad("old_charset", "weak", "Codificación ISO-8859-1/Windows-1252")
    if len(re.findall(r"(?:<br\s*/?>\s*){3,}", home, re.I)) >= 3:
        bad("br_spacing", "weak", "Saltos <br> repetidos para espaciar")
    text = soup.get_text(" ", strip=True)
    if signals.get("word_count", 999) < 80 and SPLASH_RX.search(text):
        bad("splash_page", "medium", "Parece una página de entrada ('entrar') con poco contenido")
    if COUNTER_RX.search(text):
        bad("hit_counter", "medium", "Contador de visitas")
    if BEST_VIEWED_RX.search(text):
        bad("best_viewed", "medium", "Texto tipo 'optimizado para...' / 'mejor visto con...'")
    gen = soup.find("meta", attrs={"name": re.compile(r"^generator$", re.I)})
    if gen and LEGACY_GENERATOR_RX.search(gen.get("content", "")):
        bad("legacy_generator", "strong", f"Generador: {gen.get('content')[:60]}")
    if re.search(r"glyphicons?", blob + css_blob, re.I):
        bad("glyphicons", "medium", "Glyphicons (Bootstrap 3, hasta ~2017)")
    if re.search(r"(?:revslider|rev_slider|layerslider|nivo-?slider|flexslider|jquery\.cycle|slick-slider\b)", blob, re.I):
        bad("legacy_slider", "weak", "Slider de portada (tendencia 2012-2019)")
    if year and signals.get("copyright_year") and signals["copyright_year"] <= year - 3:
        bad("stale_copyright", "medium", f"Copyright de {signals['copyright_year']}")

    if css:
        if not re.search(r"@media[^{]*\b(?:max|min)-width", css_blob, re.I):
            weight = "strong" if not signals.get("viewport") else "medium"
            bad("no_media_queries", weight, f"{len(css)} hoja(s) de estilo revisadas sin @media: no se adapta a distintas pantallas")
        has_flex_grid = bool(re.search(r"display\s*:\s*(?:inline-)?(?:flex|grid)", css_blob, re.I))
        if not has_flex_grid:
            bad("no_flex_grid", "medium", "El CSS no usa flexbox ni grid")
        if len(re.findall(r"float\s*:\s*(?:left|right)", css_blob, re.I)) >= 15 and not has_flex_grid:
            bad("float_layout", "weak", "Maquetación basada en floats")
        m = FIXED_WIDTH_RX.search(css_blob)
        if m:
            bad("fixed_width", "medium", f"Contenedor de ancho fijo ({m.group(1)}px)")

    imgs = soup.find_all("img")
    if len(imgs) >= 6:
        modern_img = any(
            i.get("srcset") or i.get("loading") == "lazy" or re.search(r"\.(?:webp|avif)\b", i.get("src", ""), re.I)
            for i in imgs
        ) or soup.find("picture")
        if not modern_img:
            bad("no_modern_images", "weak", f"{len(imgs)} imágenes sin srcset, lazy loading ni WebP/AVIF")

    # ---------------------------------------------------------------- señales modernas
    if lowered.startswith("<!doctype html>") or re.match(r"<!doctype\s+html\s*>", lowered):
        good("html5_doctype", "Doctype HTML5")
    semantic = {t for t in ("header", "nav", "main", "section", "article", "footer") if soup.find(t)}
    if len(semantic) >= 3:
        good("semantic_html", "Etiquetas semánticas: " + ", ".join(sorted(semantic)))
    if signals.get("viewport"):
        good("viewport", "Meta viewport presente")
    if css and re.search(r"@media[^{]*\b(?:max|min)-width", css_blob, re.I):
        good("media_queries", "El CSS usa @media")
    if css and re.search(r"display\s*:\s*(?:inline-)?(?:flex|grid)", css_blob, re.I):
        good("flex_grid", "El CSS usa flexbox o grid")
    if re.search(r"var\(--|clamp\(|aspect-ratio\s*:", css_blob):
        good("modern_css", "Variables CSS, clamp() o aspect-ratio")
    if soup.find("picture") or soup.find("img", srcset=True) or re.search(r"\.(?:webp|avif)\b", blob, re.I):
        good("modern_images", "Imágenes responsive o en WebP/AVIF")
    if soup.find("img", attrs={"loading": "lazy"}):
        good("lazy_loading", "Carga diferida de imágenes")
    if re.search(r"\.woff2\b|font-display", blob + css_blob, re.I):
        good("webfonts", "Tipografías web (woff2 / font-display)")
    if soup.find("meta", attrs={"name": re.compile(r"^theme-color$", re.I)}) or soup.find("link", rel=re.compile("apple-touch-icon", re.I)):
        good("app_meta", "theme-color o apple-touch-icon")
    if signals.get("schema_types"):
        good("structured_data", "Datos estructurados: " + ", ".join(signals["schema_types"][:4]))
    return legacy, modern


def tech_signals(stack: dict, home_html: str, year: int) -> list[dict]:
    out: list[dict] = []
    techs = {t["name"]: t for t in stack.get("technologies", [])}

    def add(sid: str, weight: str, evidence: str) -> None:
        out.append({"id": sid, "weight": weight, "evidence": evidence})

    wp = techs.get("WordPress")
    mm = _major_minor(wp.get("version") if wp else None)
    if mm and mm[0] < 6:
        add("wordpress_old", "strong" if mm[0] < 5 else "medium", f"WordPress {wp['version']} (anterior a la 6.0, de 2022)")
    php = techs.get("PHP")
    mm = _major_minor(php.get("version") if php else None)
    if mm and mm < (8, 1):
        add("php_old", "strong" if mm < (7, 4) else "medium", f"PHP {php['version']} sin soporte oficial")
    jq = techs.get("jQuery")
    mm = _major_minor(jq.get("version") if jq else None)
    if mm and mm[0] < 3:
        add("jquery_old", "medium", f"jQuery {jq['version']}")
    if "Universal Analytics (obsoleto)" in techs:
        add("universal_analytics", "medium", "Universal Analytics: Google dejó de procesar datos en julio de 2023")

    assets = " ".join(a for a in re.findall(r"""(?:src|href)=["']([^"']+)""", home_html))
    m = re.search(r"bootstrap[./@-]*v?([23])\.\d", assets, re.I)
    if m:
        add("bootstrap_old", "medium", f"Bootstrap {m.group(1)}.x")
    if re.search(r"font-?awesome[^\"']*?(?:/|-)4\.\d", assets, re.I):
        add("fontawesome_4", "weak", "Font Awesome 4")
    if re.search(r"angular(?:\.min)?\.js|\bng-app=", home_html, re.I) and re.search(r"angularjs|/1\.\d", assets, re.I):
        add("angularjs", "medium", "AngularJS 1.x (fin de soporte en 2022)")
    if re.search(r"Drupal\s*7|sites/all/(?:modules|themes)/", home_html, re.I):
        add("drupal_7", "strong", "Drupal 7 (fin de soporte en 2025)")
    if re.search(r"skin/frontend/|/js/mage/", home_html, re.I):
        add("magento_1", "strong", "Magento 1 (fin de soporte en 2020)")
    if re.search(r"""(?:href|src|action)=["'][^"']+\.(?:asp)(?:\?|["'])""", home_html, re.I):
        add("classic_asp", "strong", "Páginas ASP clásico (.asp)")
    server = ""
    for t in stack.get("technologies", []):
        if t["name"] == "Apache" and t.get("evidence", "").startswith("header"):
            server = t["evidence"]
    if re.search(r"Apache/2\.2", server):
        add("apache_22", "medium", "Apache 2.2 (sin soporte desde 2017)")
    theme = OLD_DEFAULT_THEMES.search(home_html)
    if theme:
        add("old_default_theme", "medium", f"Tema por defecto antiguo de WordPress ({theme.group(1)})")
    if stack.get("signals", {}).get("https") is False:
        add("no_https", "strong", "Sin HTTPS")
    return out


def platform_notes(stack: dict) -> list[str]:
    """Contexto que NO suma puntos: ayuda a decidir si migrar o mejorar dentro de la plataforma."""
    notes = []
    names = {t["name"] for t in stack.get("technologies", [])}
    for builder in ("Wix", "Squarespace", "Webflow", "Shopify"):
        if builder in names:
            notes.append(f"{builder}: valora si basta con mejorar dentro de la plataforma antes de proponer migrar.")
    heavy = names & {"Elementor", "Divi", "WPBakery"}
    if heavy:
        notes.append(f"Constructor visual de WordPress ({', '.join(sorted(heavy))}): suele pesar mucho; mira render.json.")
    return notes


def estimate_era(legacy: list[dict], modern: list[dict], css_reviewed: bool = True) -> tuple[str, int, int]:
    lp = sum(POINTS[s["weight"]] for s in legacy)
    mp = len(modern)
    ids = {s["id"] for s in legacy}
    if ids & {"layout_tables", "font_tags", "frames", "flash", "marquee_blink", "legacy_generator", "no_doctype"} or lp >= 10:
        era = "anterior a 2013 (maquetación con tablas o Flash)"
    elif lp >= 5:
        era = "2013-2017 (jQuery, Bootstrap 3 o sliders, sin CSS moderno)"
    elif lp >= 2 or mp < (4 if css_reviewed else 3):
        era = "2018-2021 (responsive pero sin señales de diseño actual)"
    else:
        era = "reciente (2022 en adelante)"
    return era, lp, mp


def hint_from_era(era: str) -> int:
    return 3 if era.startswith("anterior") else 2 if era.startswith("2013") else 1 if era.startswith("2018") else 0


def hint_from_tech(points: int) -> int:
    return 3 if points >= 6 else 2 if points >= 3 else 1 if points >= 1 else 0


def analyze(htmls: list[str], css: list[str], stack: dict) -> dict:
    year = stack.get("current_year") or 0
    signals = stack.get("signals", {})
    legacy, modern = design_signals(htmls, css, signals, year)
    tech = tech_signals(stack, htmls[0] if htmls else "", year)
    era, lp, mp = estimate_era(legacy, modern, bool(css))
    tp = sum(POINTS[s["weight"]] for s in tech)
    return {
        "generated": common.now_iso(),
        "css_files_reviewed": len(css),
        "design_signals": legacy,
        "modern_signals": modern,
        "tech_signals": tech,
        "platform_notes": platform_notes(stack),
        "estimated_era": era,
        "design_points": lp,
        "modern_points": mp,
        "tech_points": tp,
        "design_hint": hint_from_era(era),
        "tech_hint": hint_from_tech(tp),
        "note": "Época y pistas son deducciones [D]: la valoración final la hace el agente viendo las capturas.",
    }


def run(slug: str) -> dict:
    base = common.prospect_dir(slug)
    home = base / "raw" / "home.html"
    stack_path = base / "derived" / "stack.json"
    if not home.exists() or not stack_path.exists():
        raise FileNotFoundError(f"Faltan raw/home.html o derived/stack.json: ejecuta fetch.py y stack.py de {slug}")
    htmls = [home.read_text(encoding="utf-8", errors="replace")]
    htmls += [t for _, t in _read_all(base, "raw/pages/*.html")]
    css = [t for _, t in _read_all(base, "raw/css/*.css")]
    stack = json.loads(stack_path.read_text(encoding="utf-8"))
    result = analyze(htmls, css, stack)
    (base / "derived" / "legacy.json").write_text(json.dumps(result, indent=4, ensure_ascii=False) + "\n", "utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Obsolescencia de diseño y tecnología.")
    ap.add_argument("slug")
    args = ap.parse_args(argv)
    try:
        r = run(args.slug)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps({
        "estimated_era": r["estimated_era"],
        "design_hint": r["design_hint"],
        "tech_hint": r["tech_hint"],
        "design_signals": [s["id"] for s in r["design_signals"]],
        "tech_signals": [s["id"] for s in r["tech_signals"]],
        "css_files_reviewed": r["css_files_reviewed"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
