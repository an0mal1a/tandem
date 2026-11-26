"""Ejecuta un lote de prospección o abre la bandeja local."""
from __future__ import annotations

import argparse
import logging
import sqlite3
from contextlib import ExitStack, closing, contextmanager
from dataclasses import asdict
from pathlib import Path

import httpx

import common
import fetch
import screenshot
from discovery import BudgetReached, DataForSEO, ProviderError, csv_businesses, load_settings
from review_queue import ReviewQueue
from site_review import SiteReviewer, Vision

LOG = logging.getLogger("prospecting")


@contextmanager
def worker_lock(root: Path):
    # Una ejecución a la vez. La bandeja puede seguir escribiendo en su propia base de datos.
    with closing(sqlite3.connect(root / "worker.sqlite3", timeout=0)) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc):
                raise
            raise RuntimeError("Ya hay un lote de prospección en marcha.") from exc
        yield


def discover(queue: ReviewQueue, provider: DataForSEO, settings: dict, zones: list[str], sectors: list[str]) -> int:
    queries = successes = 0
    limit = settings["search"]["listings_per_query"]
    for zone in zones:
        coordinates = settings["zones"][zone]
        for sector in sectors:
            categories = settings["sectors"][sector]["categories"]
            query = f'{zone}/{coordinates}/{sector}/{",".join(categories)}/{limit}'
            try:
                businesses, offset = provider.discover(zone, coordinates, sector, categories, limit, queue.offset(query))
            except BudgetReached as exc:
                LOG.warning("%s", exc)
                return queries - successes
            except ProviderError as exc:
                LOG.warning("%s · %s · %s", zone, sector, exc)
            else:
                queue.add(businesses, query, offset)
                LOG.info("%s · %s · %s fichas", zone, sector, len(businesses))
                successes += 1
            queries += 1
    return queries - successes


def browser_for(resources: ExitStack, enabled: bool):
    if not enabled:
        return None
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise RuntimeError("Instala el extra render con uv sync --extra render o usa --no-browser.") from exc
    playwright = resources.enter_context(sync_playwright())
    chrome = screenshot.find_chrome(None)
    try:
        browser = playwright.chromium.launch(executable_path=chrome, headless=True, args=[
            "--disable-dev-shm-usage", "--disable-background-networking",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        ])
    except Error as exc:
        raise RuntimeError("Chromium no está disponible. Ejecuta uv run --extra render playwright install chromium.") from exc
    resources.callback(browser.close)
    return browser


def run_lot(args, queue: ReviewQueue, settings: dict) -> int:
    zones = args.zone or list(settings["zones"])
    sectors = args.sector or list(settings["sectors"])
    if set(zones) - settings["zones"].keys() or set(sectors) - settings["sectors"].keys():
        raise ValueError("Municipio o sector desconocido. Consulta config/ibiza.yaml.")
    vision = Vision.from_env() if not args.no_browser else None
    with worker_lock(queue.root), ExitStack() as resources:
        provider = None
        if not args.csv or args.search_missing:
            provider = DataForSEO.connect(args.max_api_calls)
            resources.callback(provider.client.close)
        browser = browser_for(resources, not args.no_browser)
        client = resources.enter_context(httpx.Client(
            timeout=10, follow_redirects=False, trust_env=False,
            headers={"User-Agent": fetch.USER_AGENT, "Accept-Language": "es-ES,es;q=0.9,en;q=0.7"},
        ))
        reviewer = SiteReviewer(client, queue.assets, browser, vision)
        failures = 0
        source = "csv" if args.csv else "dataforseo"
        if args.csv:
            queue.add(list(csv_businesses(args.csv, settings)))
        else:
            failures = discover(queue, provider, settings, zones, sectors)
        candidates = queue.unassessed(args.limit, args.refresh, source)
        for lead_id, business in candidates:
            review = reviewer.review(lead_id, business, provider, settings)
            queue.assess(lead_id, asdict(review))
            LOG.info("%s · %s · %s", business.name, review.status, review.priority)
        LOG.info("%s negocios evaluados en este lote. %s candidatos en la bandeja.",
                 len(candidates), queue.summary()["pending"])
        if provider:
            LOG.info("DataForSEO: %s peticiones, USD %.4f informados por la API.", provider.calls, provider.cost)
        return 1 if failures else 0


def positive_int(raw: str) -> int:
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("el valor debe ser positivo")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=common.ROOT / "pipeline" / "review",
                        help="Directorio local de la bandeja y las capturas")
    parser.add_argument("--config", type=Path, help="Configuración alternativa a config/ibiza.yaml")
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="Descubre, revisa y guarda un lote")
    run.add_argument("--csv", type=Path, help="Usa un CSV como fuente en lugar de descubrir fichas por API")
    run.add_argument("--search-missing", action="store_true", help="Con CSV, consulta DataForSEO para localizar webs")
    run.add_argument("--limit", type=positive_int, default=45, help="Máximo de negocios a evaluar por lote")
    run.add_argument("--max-api-calls", type=positive_int, default=45, help="Máximo de peticiones a DataForSEO por lote")
    run.add_argument("--zone", action="append", help="Limita el descubrimiento a un municipio. Se puede repetir")
    run.add_argument("--sector", action="append", help="Limita el descubrimiento a un sector. Se puede repetir")
    run.add_argument("--refresh", action="store_true", help="Incluye fichas evaluadas que sigan pendientes")
    run.add_argument("--no-browser", action="store_true", help="Consulta páginas sin capturas ni valoración visual")
    serve = actions.add_parser("serve", help="Abre la bandeja en http://127.0.0.1:8765")
    serve.add_argument("--port", type=positive_int, default=8765, help="Puerto local")
    args = parser.parse_args(argv)
    if args.action == "serve" and args.port > 65535:
        parser.error("el puerto debe estar entre 1 y 65535")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        settings = load_settings(args.config)
        queue = ReviewQueue(args.data_dir)
        if args.action == "run":
            return run_lot(args, queue, settings)
        from review_web import create_app

        create_app(queue, settings).run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        LOG.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
