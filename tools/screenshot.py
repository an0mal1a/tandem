#!/usr/bin/env python3
"""Capturas y medidas de la home, como las vería un visitante (necesita Chrome/Chromium).

Abre la home en un navegador real, sin hacer clic, sin rellenar nada y sin iniciar sesión,
solo cargarla y desplazarse hasta el final (lo que hace cualquier visitante). Guarda:

    raw/screens/desktop-fold.png    primera pantalla en escritorio (1440x900)
    raw/screens/desktop-full.png    página entera en escritorio (altura limitada)
    raw/screens/mobile-fold.png     primera pantalla en móvil (390x844)
    raw/screens/mobile-full.png     página entera en móvil (altura limitada)
    raw/render.json                 medidas: desbordamiento horizontal en móvil, nº de
                                    peticiones, peso total y de imágenes, tiempos, LCP/CLS,
                                    errores de consola

Las medidas son de laboratorio (esta máquina y esta red): sirven para comparar y para
detectar webs pesadas o no adaptadas, NO son Core Web Vitals de campo.

Antes de cada captura espera a que la página termine de cargar (estilos, scripts y fuentes), y si
alguna hoja de estilos no llegó, la recarga una vez. Si aun así falta alguna, queda en
`stylesheets_failed`: esa captura puede verse sin diseño y no sirve para valorar el aspecto. Si hay
un banner de cookies, se oculta en la captura sin aceptarlo ni rechazarlo (no se hace clic en
nada) y queda anotado en `consent_hidden`.

El navegador sale a internet por un proxy local (tools/egress.py) que solo deja abrir conexiones a
direcciones públicas.

    uv run --extra render python tools/screenshot.py <slug> [--chrome /ruta/a/chrome]

Requisitos: `uv sync --extra render` y Chrome o Chromium instalado (o `playwright install
chromium`). Variable CHROME_PATH para indicar el ejecutable.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from contextlib import ExitStack

import common
from egress import EgressProxy

DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}
MAX_FULL_HEIGHT = 9000
# Esperas (ms). La portada se pinta con lo que haya al llegar a DOMContentLoaded; después se da margen
# a «load» (estilos, scripts e imágenes), a que la red quede en reposo y a las fuentes. Las webs con
# peticiones continuas (chats, analítica) nunca quedan en reposo: por eso cada espera tiene tope.
GOTO_TIMEOUT = {True: 20000, False: 30000}
LOAD_WAIT = {True: 10000, False: 15000}
IDLE_WAIT = {True: 4000, False: 8000}
FONTS_WAIT = 3000
# Carruseles y animaciones por JS (Revolution Slider, Elementor, GSAP...) siguen pintando el texto y los botones
# de la portada un par de segundos después de cargar: se espera a que la primera pantalla deje de cambiar.
STABLE_MIN, STABLE_MAX, STABLE_STEP = 800, 4500, 400
SETTLE_MS = 300

# Banners de consentimiento de las plataformas más comunes (Cookiebot, OneTrust, CookieYes, Complianz,
# Borlabs, Iubenda, Usercentrics, Didomi, Wix, Squarespace, Shopify...). Se ocultan con CSS en esta
# captura: no se acepta ni se rechaza nada y la web no recibe ninguna petición por ello.
CONSENT_SELECTORS = (
    "#CybotCookiebotDialog", "#CybotCookiebotDialogBodyUnderlay", "#onetrust-consent-sdk", "#onetrust-banner-sdk",
    ".cky-consent-container", ".cky-overlay", ".cky-btn-revisit-wrapper", "#cookie-law-info-bar",
    "#cookie-law-info-again", ".cli-modal-backdrop", "#cmplz-cookiebanner-container", ".cmplz-cookiebanner",
    ".cmplz-manage-consent", "#BorlabsCookieBox", "#moove_gdpr_cookie_info_bar", "#cookie-notice",
    "#iubenda-cs-banner", "#usercentrics-root", "#usercentrics-cmp-ui", "#didomi-host", ".qc-cmp2-container",
    "#truste-consent-track", ".osano-cm-window", "#termly-code-snippet-support", ".cookiefirst-root", ".klaro",
    "#tarteaucitronRoot", "#cookiescript_injected", "#cookiescript_injected_wrapper", ".cc-window", ".cc-banner",
    "#cc-main", "#cc--main", "#cookie-consent", ".cookie-consent", "#cookieConsent", "#cookie-banner",
    ".cookie-banner", ".cookies-banner", "#gdpr-cookie-message", ".gdpr-cookie-notice", ".sqs-cookie-banner-v2",
    "#shopify-pc__banner", '[data-hook="consent-banner-root"]', ".ch2", "#ez-cookie-dialog-wrapper",
    '[id^="sp_message_container"]', ".fc-consent-root", "#axeptio_overlay", "#hs-eu-cookie-confirmation",
    ".pea_cook_wrapper", "#catapult-cookie-bar", "#wpgdprc-consent-bar", "#gdpr-consent-tool-wrapper",
)
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)

PROBE_JS = r"""
() => {
    const doc = document.documentElement;
    const vw = window.innerWidth;
    const texts = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n, small = 0, total = 0, minSize = 999;
    while ((n = walker.nextNode())) {
        const t = n.textContent.trim();
        if (t.length < 3 || !n.parentElement) continue;
        const cs = getComputedStyle(n.parentElement);
        if (cs.display === 'none' || cs.visibility === 'hidden') continue;
        const size = parseFloat(cs.fontSize);
        total += t.length;
        if (size < 12) small += t.length;
        if (size < minSize) minSize = size;
    }
    const h = document.querySelector('h1');
    const v = document.querySelector('meta[name=viewport]');
    return {
        viewport_width: vw,
        scroll_width: doc.scrollWidth,
        horizontal_overflow: doc.scrollWidth > vw + 2,
        has_viewport_meta: !!v,
        small_text_share: total ? +(small / total).toFixed(2) : 0,
        min_font_px: minSize === 999 ? null : +minSize.toFixed(1),
        h1_font_px: h ? parseFloat(getComputedStyle(h).fontSize) : null,
        page_height: Math.max(doc.scrollHeight, document.body ? document.body.scrollHeight : 0),
        images: document.images.length,
        images_without_size: [...document.images].filter(i => !i.getAttribute('width') && !i.getAttribute('height')).length,
    };
}
"""

VITALS_JS = r"""
() => new Promise(resolve => {
    const out = {lcp_ms: null, cls: 0};
    try {
        new PerformanceObserver(l => { const e = l.getEntries(); if (e.length) out.lcp_ms = Math.round(e[e.length - 1].startTime); })
            .observe({type: 'largest-contentful-paint', buffered: true});
        new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) out.cls += e.value; })
            .observe({type: 'layout-shift', buffered: true});
    } catch (e) {}
    const nav = performance.getEntriesByType('navigation')[0];
    setTimeout(() => {
        out.cls = +out.cls.toFixed(3);
        out.dom_content_loaded_ms = nav ? Math.round(nav.domContentLoadedEventEnd) : null;
        out.load_ms = nav ? Math.round(nav.loadEventEnd) : null;
        resolve(out);
    }, 700);
});
"""

FONTS_JS = """
(ms) => Promise.race([
    document.fonts ? document.fonts.ready.then(() => true) : Promise.resolve(true),
    new Promise(resolve => setTimeout(() => resolve(false), ms)),
])
"""

# Espera a que lo visible en la primera pantalla (posición, tamaño, opacidad y texto) no cambie entre dos
# muestras seguidas. Devuelve los ms esperados, o -1 si llegó al tope sin quedarse quieta.
STABLE_JS = r"""
([minMs, maxMs, step]) => new Promise(resolve => {
    const sig = () => {
        let h = 0;
        for (const el of document.querySelectorAll('body *')) {
            const r = el.getBoundingClientRect();
            if (r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth || !r.width || !r.height) continue;
            const cs = getComputedStyle(el);
            if (cs.display === 'none') continue;
            const text = el.childElementCount ? 0 : (el.textContent || '').length;
            const v = [r.left, r.top, r.width, r.height].map(Math.round).join(',') + cs.opacity + cs.visibility + text;
            for (let i = 0; i < v.length; i++) h = (h * 31 + v.charCodeAt(i)) | 0;
        }
        return h;
    };
    const start = performance.now();
    let last = sig();
    const tick = () => {
        const now = sig();
        const waited = performance.now() - start;
        if (now === last && waited >= minMs) return resolve(Math.round(waited));
        if (waited >= maxMs) return resolve(-1);
        last = now;
        setTimeout(tick, step);
    };
    setTimeout(tick, step);
})
"""

# Oculta el aviso de cookies: primero los selectores conocidos y después, por si es uno hecho a mano, lo
# que flota sobre la página (fixed o sticky), habla de cookies o consentimiento, pide aceptar, rechazar o
# configurar y tiene botones. No se toca la cabecera del sitio (<header>, menú o muchos enlaces). Si se ha
# ocultado algo, también el velo que oscurece la página y el bloqueo del desplazamiento.
HIDE_CONSENT_JS = r"""
(selectors) => {
    const hidden = [];
    const visible = el => {
        const cs = getComputedStyle(el);
        const r = el.getBoundingClientRect();
        return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width * r.height > 0;
    };
    const hide = (el, label) => {
        if (visible(el)) hidden.push(label);
        el.style.setProperty('display', 'none', 'important');
    };
    for (const sel of selectors) {
        let found = [];
        try { found = document.querySelectorAll(sel); } catch (e) { continue; }
        for (const el of found) hide(el, sel);
    }
    const words = /cookie|consentimiento|consent|rgpd|gdpr|galetes/i;
    const asks = /acept|rechaz|configur|personaliz|preferenc|permitir|de acuerdo|entendido|accept|reject|allow|agree|got it|settings|accepte|refuse/i;
    const body = document.body;
    if (body) {
        for (const el of body.querySelectorAll('*')) {
            const cs = getComputedStyle(el);
            if ((cs.position !== 'fixed' && cs.position !== 'sticky') || !visible(el)) continue;
            const r = el.getBoundingClientRect();
            if (r.width * r.height < 2000) continue;
            const text = (el.innerText || '').trim();
            if (!text || text.length > 3000 || !words.test(text) || !asks.test(text)) continue;
            if (el.tagName === 'HEADER' || el.querySelector('header, nav') || el.querySelectorAll('a').length > 12) continue;
            if (!el.querySelector('button, a, input, [role="button"]')) continue;
            hide(el, 'aviso: ' + text.replace(/\s+/g, ' ').slice(0, 60));
        }
    }
    if (hidden.length) {
        const area = innerWidth * innerHeight;
        for (const el of (body ? body.querySelectorAll('*') : [])) {
            const cs = getComputedStyle(el);
            if (cs.position !== 'fixed' || !visible(el) || (parseInt(cs.zIndex, 10) || 0) < 100) continue;
            const r = el.getBoundingClientRect();
            if (r.width * r.height >= area * 0.9 && (el.innerText || '').trim().length < 20) hide(el, 'velo');
        }
        for (const el of [document.documentElement, body]) {
            if (el && getComputedStyle(el).overflowY === 'hidden') el.style.setProperty('overflow-y', 'auto', 'important');
        }
    }
    return hidden;
}
"""


def find_chrome(explicit: str | None) -> str | None:
    candidates = [explicit, os.environ.get("CHROME_PATH")]
    candidates += [shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome")]
    candidates += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                   "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    return next((c for c in candidates if c and os.path.exists(c)), None)


def scroll_through(page) -> None:
    """Desplazamiento suave hasta el final para que carguen las imágenes diferidas."""
    height = page.evaluate("document.documentElement.scrollHeight")
    y = 0
    while y < min(height, MAX_FULL_HEIGHT):
        y += 700
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(120)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)


def settle(page, fold_only: bool) -> dict:
    """Espera a que la página termine de pintarse. Devuelve lo que no llegó a pasar."""
    info: dict = {}
    try:
        page.wait_for_load_state("load", timeout=LOAD_WAIT[fold_only])
    except Exception:  # noqa: BLE001: un recurso lento no debe dejar la página sin captura
        info["load_timeout"] = True
    try:
        page.wait_for_load_state("networkidle", timeout=IDLE_WAIT[fold_only])
    except Exception:  # noqa: BLE001: webs con polling nunca quedan en reposo
        info["networkidle"] = False
    try:
        if not page.evaluate(FONTS_JS, FONTS_WAIT):
            info["fonts_timeout"] = True
    except Exception:  # noqa: BLE001
        pass
    return info


def wait_still(page) -> int | None:
    """Espera a que la primera pantalla deje de moverse. ms esperados, -1 si no se quedó quieta."""
    try:
        return page.evaluate(STABLE_JS, [STABLE_MIN, STABLE_MAX, STABLE_STEP])
    except Exception:  # noqa: BLE001
        return None


def failed_styles(requests: list[dict], failed: list[dict]) -> list[str]:
    """Hojas de estilos que no llegaron (error de red o respuesta 4xx/5xx): sin ellas la página sale sin diseño.
    Se mira la red porque Chrome deja una hoja vacía en el DOM aunque la descarga falle."""
    found = [f["url"] for f in failed if f["type"] == "stylesheet"]
    found += [r["url"] for r in requests if r["type"] == "stylesheet" and (r["status"] or 0) >= 400]
    return list(dict.fromkeys(found))


def hide_consent(page) -> list[str]:
    try:
        return list(page.evaluate(HIDE_CONSENT_JS, list(CONSENT_SELECTORS)) or [])
    except Exception:  # noqa: BLE001: si falla, la captura sale con el banner
        return []


def capture(browser, url: str, viewport: dict, tag: str, out_dir, mobile: bool, *,
            context_setup=None, fold_only: bool = False) -> dict:
    ctx_args = {"viewport": viewport, "locale": "es-ES", "ignore_https_errors": True}
    if context_setup:
        ctx_args.update(service_workers="block", ignore_https_errors=False)
    if mobile:
        ctx_args.update(user_agent=MOBILE_UA, is_mobile=True, has_touch=True, device_scale_factor=2)
    context = browser.new_context(**ctx_args)
    try:
        if context_setup:
            context_setup(context)
        page = context.new_page()
    except Exception:
        context.close()
        raise
    requests: list[dict] = []
    failed: list[dict] = []
    console_errors: list[str] = []

    def on_finished(req) -> None:
        try:
            sizes = req.sizes()
            resp = req.response()
            requests.append({
                "url": req.url[:200], "type": req.resource_type,
                "bytes": (sizes.get("responseBodySize") or 0) + (sizes.get("responseHeadersSize") or 0),
                "status": resp.status if resp else None,
            })
        except Exception:  # noqa: BLE001: una medida que falla no debe tirar la captura
            pass

    def on_failed(req) -> None:
        if req.resource_type in ("stylesheet", "script", "font", "document") and len(failed) < 40:
            failed.append({"url": req.url[:160], "type": req.resource_type, "error": (req.failure or "")[:80]})

    page.on("requestfinished", on_finished)
    page.on("requestfailed", on_failed)
    page.on("console", lambda m: console_errors.append(m.text[:160]) if m.type == "error" else None)
    result: dict = {"viewport": viewport, "ok": False}
    t0 = time.monotonic()
    try:
        response = page.goto(url, wait_until="domcontentloaded", timeout=GOTO_TIMEOUT[fold_only])
        if fold_only:
            result["status"] = response.status if response else None
            result["final_url"] = page.url
            if not response or not 200 <= response.status < 300:
                result["error"] = "La navegación no sirvió una página válida."
                return result
        result.update(settle(page, fold_only))
        missing = failed_styles(requests, failed)
        if missing:  # un fallo puntual de red: una recarga suele bastar
            result["reloaded"] = True
            requests.clear()
            failed.clear()
            page.reload(wait_until="domcontentloaded", timeout=GOTO_TIMEOUT[fold_only])
            result.update(settle(page, fold_only))
            missing = failed_styles(requests, failed)
        result["stylesheets_failed"] = [url[:160] for url in missing[:8]]
        result["still_ms"] = wait_still(page)
        result["consent_hidden"] = hide_consent(page)[:6]
        page.wait_for_timeout(SETTLE_MS)
        result["fold_ms"] = int((time.monotonic() - t0) * 1000)
        page.screenshot(path=str(out_dir / f"{tag}-fold.png"), animations="disabled", caret="hide")
        if fold_only:
            result["rendered_html"] = page.content()[:1_000_000]
        else:
            scroll_through(page)
        result["probe"] = page.evaluate(PROBE_JS)
        if not fold_only:
            result["vitals"] = page.evaluate(VITALS_JS)
            full_h = min(result["probe"]["page_height"], MAX_FULL_HEIGHT)
            page.screenshot(path=str(out_dir / f"{tag}-full.png"), full_page=True, animations="disabled", caret="hide",
                            clip={"x": 0, "y": 0, "width": result["probe"]["viewport_width"], "height": full_h})
            result["screenshot_truncated"] = result["probe"]["page_height"] > MAX_FULL_HEIGHT
        # sin meta viewport, el móvil pinta la web a ~980 px y la reduce: no está adaptada
        result["scaled_down_desktop_layout"] = bool(mobile and result["probe"]["viewport_width"] > viewport["width"] * 1.15)
        result["ok"] = True
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    finally:
        try:
            context.close()
        except Exception:  # noqa: BLE001: si Chromium se cerró solo, no tumbes el lote
            pass

    imgs = sorted((r for r in requests if r["type"] == "image"), key=lambda r: -r["bytes"])
    result["requests"] = {
        "count": len(requests),
        "total_bytes": sum(r["bytes"] for r in requests),
        "image_bytes": sum(r["bytes"] for r in imgs),
        "script_bytes": sum(r["bytes"] for r in requests if r["type"] == "script"),
        "failed_or_4xx_5xx": sum(1 for r in requests if (r["status"] or 0) >= 400),
        "heaviest_images": [{"url": r["url"], "kb": round(r["bytes"] / 1024)} for r in imgs[:5]],
        "images_over_300kb": sum(1 for r in imgs if r["bytes"] > 300 * 1024),
    }
    result["failed_requests"] = failed[:8]
    result["console_errors"] = console_errors[:5]
    return result


def unreliable(result: dict) -> bool:
    """Si la captura no sirve para valorar el aspecto: faltan hojas de estilos (sale sin diseño)."""
    return bool(result.get("stylesheets_failed"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Capturas y medidas de la home.")
    ap.add_argument("slug")
    ap.add_argument("--chrome", help="Ruta al ejecutable de Chrome/Chromium")
    ap.add_argument("--url", help="Sustituye la URL final de la home (pruebas)")
    args = ap.parse_args(argv)

    base = common.prospect_dir(args.slug)
    url = args.url
    if not url:
        headers = base / "raw" / "home.headers.json"
        meta = common.load_meta(args.slug)
        url = (json.loads(headers.read_text(encoding="utf-8")).get("final_url") if headers.exists() else None) or meta.get("url")
    if not url:
        print("No hay URL: ejecuta antes tools/fetch.py o pásala con --url", file=sys.stderr)
        return 2
    url = common.normalize_url(url)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Falta playwright: ejecuta `uv sync --extra render` y usa `uv run --extra render python tools/screenshot.py`.",
              file=sys.stderr)
        return 3

    out_dir = base / "raw" / "screens"
    out_dir.mkdir(parents=True, exist_ok=True)
    chrome = find_chrome(args.chrome)
    with ExitStack() as resources, sync_playwright() as pw:
        launch = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-background-networking"]}
        if chrome:
            launch["executable_path"] = chrome
        try:
            launch["proxy"] = resources.enter_context(EgressProxy()).playwright()
        except OSError as exc:  # sin poder abrir el puerto local, la captura sale igual (sin filtro de red)
            print(f"Aviso: sin proxy de salida ({exc}).", file=sys.stderr)
        try:
            browser = pw.chromium.launch(**launch)
        except Exception as exc:  # noqa: BLE001
            print(f"No se pudo abrir el navegador ({type(exc).__name__}). Instala Chrome o ejecuta "
                  f"`uv run --extra render playwright install chromium`. Detalle: {str(exc)[:160]}", file=sys.stderr)
            return 3
        desktop = capture(browser, url, DESKTOP, "desktop", out_dir, mobile=False)
        mobile = capture(browser, url, MOBILE, "mobile", out_dir, mobile=True)
        version = browser.version
        browser.close()

    render = {
        "slug": args.slug, "url": url, "captured": common.now_iso(), "browser": version,
        "note": "Medidas de laboratorio en esta máquina: orientativas, no Core Web Vitals de campo. "
                "Sin interacción: el banner de cookies se oculta en la captura sin aceptarlo (consent_hidden). "
                "Si stylesheets_failed no está vacío, esa captura puede verse sin diseño.",
        "desktop": desktop, "mobile": mobile,
    }
    (base / "raw" / "render.json").write_text(json.dumps(render, indent=4, ensure_ascii=False) + "\n", "utf-8")
    ok = desktop.get("ok") and mobile.get("ok")
    print(json.dumps({
        "ok": bool(ok),
        "screens": sorted(p.name for p in out_dir.glob("*.png")),
        "mobile_horizontal_overflow": (mobile.get("probe") or {}).get("horizontal_overflow"),
        "mobile_scaled_down_desktop_layout": mobile.get("scaled_down_desktop_layout"),
        "desktop_total_kb": round(desktop["requests"]["total_bytes"] / 1024),
        "desktop_lcp_ms": (desktop.get("vitals") or {}).get("lcp_ms"),
        "consent_hidden": bool(desktop.get("consent_hidden") or mobile.get("consent_hidden")),
        "unstyled": unreliable(desktop) or unreliable(mobile),
    }))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
