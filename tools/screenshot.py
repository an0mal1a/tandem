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
detectar webs pesadas o no adaptadas, NO son Core Web Vitals de campo. Si hay un banner de
cookies, saldrá en la captura: no se interactúa con él.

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

import common

DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}
MAX_FULL_HEIGHT = 9000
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

    page.on("requestfinished", on_finished)
    page.on("console", lambda m: console_errors.append(m.text[:160]) if m.type == "error" else None)
    result: dict = {"viewport": viewport, "ok": False}
    t0 = time.monotonic()
    try:
        response = page.goto(url, wait_until="load", timeout=15000 if fold_only else 30000)
        if fold_only:
            result["status"] = response.status if response else None
            result["final_url"] = page.url
            if not response or not 200 <= response.status < 300:
                result["error"] = "La navegación no sirvió una página válida."
                return result
        try:
            page.wait_for_load_state("networkidle", timeout=2500 if fold_only else 8000)
        except Exception:  # noqa: BLE001: webs con polling nunca quedan en reposo
            result["networkidle"] = False
        result["fold_ms"] = int((time.monotonic() - t0) * 1000)
        page.screenshot(path=str(out_dir / f"{tag}-fold.png"))
        if fold_only:
            result["rendered_html"] = page.content()[:1_000_000]
        else:
            scroll_through(page)
        result["probe"] = page.evaluate(PROBE_JS)
        if not fold_only:
            result["vitals"] = page.evaluate(VITALS_JS)
            full_h = min(result["probe"]["page_height"], MAX_FULL_HEIGHT)
            page.screenshot(path=str(out_dir / f"{tag}-full.png"), full_page=True,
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
    result["console_errors"] = console_errors[:5]
    return result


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
    with sync_playwright() as pw:
        launch = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        if chrome:
            launch["executable_path"] = chrome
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
                "Sin interacción: un banner de cookies puede tapar parte de la captura.",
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
    }))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
