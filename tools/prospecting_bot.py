"""Piloto automático de prospección: descubre, filtra, puntúa, revisa con IA, analiza y sigue.

    run         lote completo: descubre fichas, descarta lo que no encaja, escanea la web del
                resto (web propia o red social, email de contacto, capturas), puntúa de 0 a 100,
                pasa el revisor IA a lo que supera reviewer.min_score y analiza a fondo lo que
                el revisor aprueba (deja la secuencia de emails como borrador)
    review      revisor IA sobre lo ya puntuado (relee la portada si hace falta)
    scan        vuelve a escanear una ficha (--lead ID): su web (o la que pusiste a mano en la
                bandeja), capturas, emails y puntuación, y le pasa el revisor IA
    rescore     recalcula la puntuación por reglas de lo ya evaluado (sin red)
    worker      procesa la cola de análisis completos
    analyze     encola y analiza una ficha (--lead ID) o simula el modo antiguo (--dry-run)
    sync        lee las respuestas del buzón (IMAP) y para las secuencias que corresponda
    categories  comprueba gratis que las categorías de config/ibiza.yaml existen
    serve       abre la bandeja en http://127.0.0.1:8765 (Ajustes edita config/ibiza.yaml y outreach.yaml)

Las claves (DataForSEO, IA) y el correo son los que cada cuenta pone en Ajustes › Conexiones, nunca
las variables de entorno: desde la terminal o el cron se usan los de la cuenta principal (o los de
--cuenta EMAIL). La bandeja lanza sus procesos con los de la cuenta que los pide.

Nada de esto envía emails: solo se envían desde la bandeja, con el botón «Enviar».
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import logging
import sqlite3
from contextlib import ExitStack, closing, contextmanager
from dataclasses import asdict
from pathlib import Path

import httpx

import autopilot
import common
import contacts
import crm as crm_module
import fetch
import lead_score
import reviewer as ai_reviewer
import screenshot
import tasks
from discovery import (BudgetReached, Business, CategoryCache, DataForSEO, ProviderError, csv_businesses,
                       load_settings, unknown_categories, words)
from crm import CRM, pause_message as crm_pause_message
from accounts import ACCOUNT_ENV, CREDENTIAL_ENV, SECRETS, Accounts
from llm import LLM, LLMError, cli_allowed, legacy_role_vars
from mailer import MailError, mailboxes
from review_queue import DISCOVER_BELOW, ReviewQueue
from egress import EgressProxy
from site_review import SiteReviewer, Vision

LOG = logging.getLogger("prospecting")
# Las variables de las claves y el correo de una cuenta: la bandeja no las lee del entorno.
SECRET_VARIABLES = frozenset(SECRETS.values()) | {"DATAFORSEO_LOGIN"}


@contextmanager
def worker_lock(root: Path, timeout: float = 0):
    # Una ejecución a la vez. La bandeja puede seguir escribiendo en su propia base de datos.
    with closing(sqlite3.connect(root / "worker.sqlite3", timeout=timeout)) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc):
                raise
            raise RuntimeError("Ya hay un lote de prospección en marcha.") from exc
        yield


def checked_categories(queue: ReviewQueue, provider: DataForSEO | None, settings: dict) -> dict[str, list[str]]:
    """Categorías por sector que DataForSEO reconoce. Las desconocidas se avisan y no se buscan."""
    cache = CategoryCache(queue.root / "categories.json")
    try:
        known = cache.load(provider)
    except ProviderError as exc:
        LOG.warning("No se pudieron comprobar las categorías (%s). Se buscan todas.", exc)
        known = {}
    missing = unknown_categories(settings, known)
    for sector, bad in missing.items():
        LOG.warning("Sector %s: DataForSEO no reconoce %s. Revisa config/ibiza.yaml con «categories --check».",
                    sector, ", ".join(bad))
    return {key: [c for c in sector["categories"] if c not in missing.get(key, [])]
            for key, sector in settings["sectors"].items()}


def discover(queue: ReviewQueue, provider: DataForSEO, settings: dict, zones: list[str], sectors: list[str],
             categories_by_sector: dict[str, list[str]] | None = None) -> int:
    queries = successes = 0
    limit = settings["search"]["listings_per_query"]
    exclude = tuple(str(place) for place in settings["search"].get("exclude_places") or [])
    total = len(zones) * len(sectors)
    for zone in zones:
        coordinates = settings["zones"][zone]
        for sector in sectors:
            tasks.report(f"Buscando fichas · {zone} · {sector}", queries, total)
            categories = (categories_by_sector or {}).get(sector, settings["sectors"][sector]["categories"])
            if not categories:
                continue
            query = f'{zone}/{coordinates}/{sector}/{",".join(categories)}/{limit}'
            try:
                businesses, offset = provider.discover(zone, coordinates, sector, categories, limit, queue.offset(query),
                                                       exclude)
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
    # Todo lo que pida el navegador sale por el proxy local, que solo conecta con direcciones públicas
    # (también las redirecciones de estilos e imágenes, que el enrutado de Playwright no vuelve a filtrar).
    proxy = resources.enter_context(EgressProxy())
    playwright = resources.enter_context(sync_playwright())
    chrome = screenshot.find_chrome(None)
    try:
        browser = playwright.chromium.launch(executable_path=chrome, headless=True, proxy=proxy.playwright(), args=[
            "--disable-dev-shm-usage", "--disable-background-networking",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        ])
    except Error as exc:
        raise RuntimeError("Chromium no está disponible. Ejecuta uv run --extra render playwright install chromium.") from exc
    resources.callback(browser.close)
    return browser


def save_contacts(crm: CRM | None, lead_id: str, review: dict) -> None:
    found = (review.get("scan") or {}).get("emails") or []
    if crm is None or not found:
        return
    domains = {item["email"].partition("@")[2] for item in found}
    crm.save_contacts(lead_id, found, {domain: contacts.mx_ok(domain) for domain in domains})


def evaluate(queue: ReviewQueue, reviewer: SiteReviewer, provider: DataForSEO | None, settings: dict,
             source: str, limit: int, refresh: bool, crm: CRM | None = None) -> dict:
    """Embudo: descarta sin descargar lo que no encaja, revisa la web del resto y puntúa."""
    counts = {"skipped": 0, "reviewed": 0, "hot": 0, "warm": 0}
    names = queue.name_counts()
    chain_min = settings.get("scoring", {}).get("chain_min_listings", 3)
    candidates = []
    for lead_id, business in queue.unassessed(None, refresh, source):
        chain = names[words(business.name)] >= chain_min
        pre = lead_score.prescreen(business, settings, chain)
        if pre["skip_reason"]:
            queue.assess(lead_id, lead_score.skipped(pre))
            counts["skipped"] += 1
            continue
        candidates.append((pre["score"], lead_id, business, chain))
    # Primero lo que más puntúa sin mirar la web (sector, actividad, contacto): con una cola larga,
    # cada lote revisa lo mejor que queda. A igual puntuación, el orden de la cola (zonas y sectores
    # alternados).
    candidates.sort(key=lambda item: -item[0])
    for position, (_, lead_id, business, chain) in enumerate(candidates):
        if counts["reviewed"] >= limit:
            counts["left"] = len(candidates) - position
            break
        tasks.report(f"Revisando webs · {business.name}", counts["reviewed"], limit)
        try:
            review = asdict(reviewer.review(lead_id, business, provider, settings))
        except Exception as exc:  # noqa: BLE001: una ficha rara no debe tumbar el lote entero
            LOG.warning("%s · no se pudo revisar (%s: %s). Queda pendiente para el próximo lote.",
                        business.name, type(exc).__name__, str(exc)[:120])
            counts["failed"] = counts.get("failed", 0) + 1
            if reviewer.browser is not None and not reviewer.browser.is_connected():
                LOG.error("Chromium se ha cerrado: paro el lote. Relánzalo para seguir con las pendientes.")
                break
            continue
        lead = lead_score.score(business, review, settings, chain)
        review.update(lead=lead, priority=lead["score"], opportunity=lead["pitch"] or review["opportunity"])
        queue.assess(lead_id, review)
        counts["reviewed"] += 1
        counts[lead["band"]] = counts.get(lead["band"], 0) + 1
        LOG.info("%s · %s · %s/100 (%s)", business.name, review["status"], lead["score"], lead["band"])
    return counts


def should_discover(args, queue: ReviewQueue, lot: dict) -> bool:
    """Si este lote busca fichas nuevas. --discover / --no-discover mandan; si no, solo cuando quedan
    menos de lot.discover_below fichas sin revisar (0 = siempre). Así la cola no crece más deprisa de
    lo que se revisa y no se gasta DataForSEO en fichas que tardarías semanas en mirar."""
    if getattr(args, "discover", None) is not None:
        return args.discover
    below = int(lot.get("discover_below", DISCOVER_BELOW) or 0)
    waiting = queue.unscanned()
    if below and waiting >= below:
        LOG.info("No busco fichas nuevas: quedan %s sin revisar (se busca con menos de %s, lot.discover_below). "
                 "Este lote revisa las que más puntúan.", waiting, below)
        return False
    return True


def run_lot(args, queue: ReviewQueue, settings: dict) -> int:
    zones = args.zone or list(settings["zones"])
    sectors = args.sector or list(settings["sectors"])
    lot = settings.get("lot") or {}  # Ajustes › Lotes; los argumentos mandan sobre esto
    args.limit = args.limit or int(lot.get("limit") or 45)
    args.max_api_calls = args.max_api_calls or int(lot.get("max_api_calls") or 45)
    if set(zones) - settings["zones"].keys() or set(sectors) - settings["sectors"].keys():
        raise ValueError("Zona o sector desconocido. Consulta config/ibiza.yaml.")
    vision = Vision.from_env(str((settings.get("vision") or {}).get("model") or "")) if not args.no_browser else None
    if vision:
        LOG.info("Valoración visual de las capturas: %s", vision.label)
    crm = CRM(queue, settings=settings)
    run_id = crm.start_run("lote")
    summary_out: dict = {}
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
        discovered = False
        if args.csv:
            queue.add(list(csv_businesses(args.csv, settings)))
        elif discovered := should_discover(args, queue, lot):
            categories = checked_categories(queue, provider, settings)
            failures = discover(queue, provider, settings, zones, sectors, categories)
        counts = evaluate(queue, reviewer, provider, settings, source, args.limit, args.refresh, crm)
        left = f" Quedan {counts['left']} webs por revisar." if counts.get("left") else ""
        if not discovered and not args.csv:
            left += " Sin buscar fichas nuevas."
        tasks.note(f"{counts['reviewed']} webs revisadas: {counts.get('hot', 0)} calientes y "
                   f"{counts.get('warm', 0)} templadas nuevas.{left}")
        summary = queue.summary(**thresholds(settings))
        LOG.info("Lote: %s webs revisadas, %s fichas fuera de perfil, %s calientes y %s templadas nuevas. "
                 "%s webs quedan por revisar y %s fichas por decidir en la bandeja.", counts["reviewed"],
                 counts["skipped"], counts.get("hot", 0), counts.get("warm", 0), counts.get("left", 0),
                 summary["pending"])
        summary_out.update(counts, discovered=discovered)
        if provider:
            LOG.info("DataForSEO: %s peticiones, USD %.4f informados por la API.", provider.calls, provider.cost)
            summary_out.update(api_calls=provider.calls, api_cost_usd=round(provider.cost, 4))
        if not args.no_review:
            results = review_stage(queue, crm, settings, client, enqueue=not args.no_analyze)
            summary_out["ai"] = {d: sum(1 for r in results if r["decision"] == d)
                                 for d in ("analizar", "descartar", "dudoso", "error")}
            if results:
                tasks.note(f"{counts['reviewed']} webs revisadas, {counts.get('hot', 0)} calientes. Revisor IA: "
                           f"{summary_out['ai']['analizar']} a analizar, {summary_out['ai']['dudoso']} dudosas.{left}")
        resources.close()
        if not args.no_analyze:
            done = work_jobs(queue, crm, settings)
            failures += sum(1 for r in done if r["status"] == "failed")
            summary_out["analyses"] = sum(1 for r in done if not r.get("contact"))
            if drafted := sum(1 for r in done if r.get("drafted")):
                summary_out["no_website_drafts"] = drafted
            if any(r.get("contact") for r in done):
                tasks.note(jobs_summary(done), append=True)
            if not done and (pause := crm.analysis_pause()) and pause["pending"]:
                tasks.note(f"Los {pause['pending']} análisis en cola no han empezado. " + crm_pause_message(pause),
                           append=True)
    crm.finish_run(run_id, summary_out)
    return 1 if failures else 0


def review_stage(queue: ReviewQueue, crm: CRM, settings: dict, client: httpx.Client, ids: list[str] | None = None,
                 limit: int | None = None, min_score: int | None = None, enqueue: bool = True,
                 model: str = "", save: bool = True) -> list[dict]:
    try:
        # --modelo manda sobre Ajustes (solo en esta ejecución).
        llm = LLM.from_env("REVIEWER", default=model or str((settings.get("reviewer") or {}).get("model") or ""))
    except LLMError as exc:
        LOG.warning("Revisor IA desactivado: %s", exc)
        return []
    site = SiteReviewer(client, queue.assets)
    return ai_reviewer.run(queue, crm, settings, llm, ids, limit, min_score, site.rescan, enqueue, save)


def work_jobs(queue: ReviewQueue, crm: CRM, settings: dict, maximum: int | None = None) -> list[dict]:
    """Procesa la cola de análisis completos. Requiere el bloqueo del trabajador.

    Una ficha sin web propia no se analiza a fondo: se prepara su primer mensaje por el canal descubierto
    (autopilot.contact_without_website), no cuenta para el tope de análisis y la cola sigue sin pausa.
    El tope es `maximum` o autopilot.max_analyses_per_lot (3 si no está); 0 es sin tope: toda la cola."""
    crm.reset_running_jobs()
    queue.abandon_running()
    if maximum is None:
        maximum = autopilot.analyses_per_lot(settings)
    results = []
    analyses = 0
    total = min(maximum, crm.pending_jobs()) if maximum else crm.pending_jobs()
    while (not maximum or analyses < maximum) and (job := crm.next_job()):
        card = queue.card(job["lead_id"]) or {}
        name = (card.get("business") or {}).get("name") or job["lead_id"]
        what = "Análisis completo" if not card or autopilot.has_website(card) else "Sin web, primer mensaje"
        tasks.report(f"{what} · {name}", len(results), max(total, len(results) + 1))
        try:
            result = autopilot.analyze_lead(queue, crm, job["lead_id"], settings)
        except (ValueError, RuntimeError, OSError) as exc:
            result = {"status": "failed", "error": str(exc)}
        ok = result["status"] == "done"
        crm.finish_job(job["id"], ok, result.get("error", ""), result.get("note", ""))
        results.append(result)
        if result.get("contact"):
            continue
        analyses += 1
        if not ok:
            LOG.warning("Cola en pausa: falló el análisis de %s. %s", name, result.get("error", ""))
            break
    return results


def jobs_summary(results: list[dict]) -> str:
    """«2 análisis completos. 1 sin web propia: 1 mensaje preparado en su ficha.» para el aviso de la tarea."""
    full = sum(1 for r in results if not r.get("contact"))
    contact = sum(1 for r in results if r.get("contact"))
    drafted = sum(1 for r in results if r.get("drafted"))
    parts = [f"{full} análisis {'completo' if full == 1 else 'completos'}."] if full or not contact else []
    if contact:
        parts.append(f"{contact} sin web propia: " + (
            f"{drafted} {'mensaje preparado' if drafted == 1 else 'mensajes preparados'} en su ficha."
            if drafted else "ningún mensaje preparado (mira la cola de análisis)."))
    return " ".join(parts)


def scan_command(args, queue: ReviewQueue, settings: dict) -> int:
    """Vuelve a escanear una ficha, p. ej. después de poner su web a mano en la bandeja."""
    card = queue.card(args.lead)
    if card is None:
        LOG.error("No hay ninguna ficha evaluada con el id %s.", args.lead)
        return 1
    business = Business(**{**card["business"], "category_ids": tuple(card["business"].get("category_ids") or ())})
    vision = None
    if not args.no_browser:
        try:
            vision = Vision.from_env(str((settings.get("vision") or {}).get("model") or ""))
        except ValueError as exc:
            LOG.warning("Sin valoración visual: %s", exc)
    crm = CRM(queue, settings=settings)
    with ExitStack() as resources:
        browser = browser_for(resources, not args.no_browser)
        client = resources.enter_context(httpx.Client(
            timeout=10, follow_redirects=False, trust_env=False,
            headers={"User-Agent": fetch.USER_AGENT, "Accept-Language": "es-ES,es;q=0.9,en;q=0.7"},
        ))
        tasks.report(f"Escaneando {business.manual_url or business.url or 'su web'}", 0, 2)
        review = asdict(SiteReviewer(client, queue.assets, browser, vision).review(args.lead, business, None, settings))
        chain = queue.name_counts()[words(business.name)] >= settings.get("scoring", {}).get("chain_min_listings", 3)
        lead = lead_score.score(business, review, settings, chain)
        review.update(lead=lead, priority=lead["score"], opportunity=lead["pitch"] or review["opportunity"])
        queue.assess(args.lead, review)
        save_contacts(crm, args.lead, review)
        LOG.info("%s · %s · %s/100 (%s)", business.name, review["status"], lead["score"], lead["band"])
        summary = f"{business.name}: {review_label(review['status'])}, {lead['score']}/100."
        if not args.no_review:
            tasks.report("Revisor IA", 1, 2)
            results = review_stage(queue, crm, settings, client, [args.lead], 1, enqueue=False)
            if results:
                summary += f" Revisor IA: {results[0]['decision']}."
    tasks.note(summary)
    return 0


def review_label(status: str) -> str:
    return {"redesign": "web para renovar", "improve": "web mejorable", "keep": "web correcta",
            "no_website": "sin web propia", "unverified": "web sin verificar"}.get(status, status)


def worker_command(args, queue: ReviewQueue, settings: dict) -> int:
    crm = CRM(queue, settings=settings)
    try:
        with worker_lock(queue.root, timeout=5 if getattr(args, "wait", False) else 0):
            if (settings.get("reviewer") or {}).get("auto_analyze", True) and cli_allowed():
                ai_reviewer.enqueue_approved(crm, settings)  # lo aprobado que ayer no cabía en el tope
            results = work_jobs(queue, crm, settings, args.max)
    except RuntimeError as exc:
        LOG.info("%s Los trabajos en cola los recogerá ese proceso.", exc)
        tasks.note("Ya había un proceso en marcha: él recoge los análisis en cola.")
        return 0
    LOG.info("Cola: %s análisis procesados.", len(results))
    pause = None if results else crm.analysis_pause()
    if pause and pause["pending"]:
        # No es que no hubiera nada: hay análisis esperando detrás de un fallo sin resolver.
        LOG.info("Cola en pausa por el trabajo %s; %s esperando.", pause["job_id"], pause["pending"])
        tasks.note(f"No ha empezado ninguno de los {pause['pending']} en cola. " + crm_pause_message(pause))
        tasks.hold()
    else:
        tasks.note(jobs_summary(results) if results else "No había análisis en cola.")
    return 1 if any(r["status"] == "failed" for r in results) else 0


def review_command(args, queue: ReviewQueue, settings: dict) -> int:
    crm = CRM(queue, settings=settings)
    ids = args.lead
    truth: dict[str, str] = {}
    if args.calibrar:
        from contextlib import closing as closing_
        with closing_(queue.connect()) as conn:
            truth = {r["id"]: r["decision"] for r in conn.execute(
                "SELECT id, decision FROM leads WHERE decision IN ('interested', 'discarded') AND assessment IS NOT NULL")}
        ids = list(truth)
        if not ids:
            LOG.info("No hay decisiones tuyas («Me interesa» o «Descartar») con las que comparar.")
            return 0
    with httpx.Client(timeout=10, follow_redirects=False, trust_env=False,
                      headers={"User-Agent": fetch.USER_AGENT, "Accept-Language": "es-ES,es;q=0.9,en;q=0.7"}) as client:
        if args.rehacer and not ids:
            ids = crm.for_review(int(args.min_score if args.min_score is not None else
                                     (settings.get("reviewer") or {}).get("min_score", 85)),
                                 args.limit or 200, redo=True)
        results = review_stage(queue, crm, settings, client, ids, args.limit or (len(ids) if ids else None),
                               args.min_score, not (args.no_enqueue or args.calibrar), args.modelo, not args.calibrar)
    if not results:
        LOG.info("No hay fichas pendientes del revisor IA.")
    decided = {d: sum(1 for r in results if r["decision"] == d) for d in ("analizar", "descartar", "dudoso", "error")}
    tasks.note(f"{len(results)} fichas: {decided['analizar']} a analizar, {decided['descartar']} descartadas y "
               f"{decided['dudoso']} dudosas." if results else "No había fichas pendientes del revisor IA.")
    for r in results:
        mark = ""
        if truth:
            yours = {"interested": "analizar", "discarded": "descartar"}[truth[r["lead_id"]]]
            mark = "= " if r["decision"] == yours else ("~ " if r["decision"] == "dudoso" else "X ")
            mark += f"(tú: {'interesa' if yours == 'analizar' else 'descartado'}) "
        detail = f"gancho {r.get('hook_strength', '-')} encaje {r.get('fit', '-')} · {r.get('hook') or r.get('summary', '')}"
        print(f"{mark}{r['decision']:10} {r.get('name', r['lead_id'])[:42]:42} {detail[:150]}")
    if truth:
        valid = [r for r in results if r["decision"] != "error"]
        same = sum(1 for r in valid if r["decision"] == {"interested": "analizar", "discarded": "descartar"}[truth[r["lead_id"]]])
        missed = sum(1 for r in valid if truth[r["lead_id"]] == "interested" and r["decision"] == "descartar")
        wasted = sum(1 for r in valid if truth[r["lead_id"]] == "discarded" and r["decision"] == "analizar")
        doubt = sum(1 for r in valid if r["decision"] == "dudoso")
        print(f"\nCoinciden {same}/{len(valid)} · dudosos {doubt} · descartaría algo que te interesó: {missed} · "
              f"analizaría algo que descartaste: {wasted}")
    return 1 if any(r["decision"] == "error" for r in results) else 0


def rescore_command(args, queue: ReviewQueue, settings: dict) -> int:
    """Recalcula la puntuación por reglas sin volver a descargar nada."""
    import json as jsonlib
    from contextlib import closing as closing_
    from discovery import Business, words as words_
    names = queue.name_counts()
    chain_min = settings.get("scoring", {}).get("chain_min_listings", 3)
    changed = 0
    with closing_(queue.connect()) as conn:
        rows = conn.execute("SELECT id, business, assessment FROM leads WHERE assessment IS NOT NULL").fetchall()
    crm = CRM(queue, settings=settings)
    for row in rows:
        business = Business(**{**jsonlib.loads(row["business"]),
                               "category_ids": tuple(jsonlib.loads(row["business"]).get("category_ids") or ())})
        review = jsonlib.loads(row["assessment"])
        chain = names[words_(business.name)] >= chain_min
        if review.get("status") == "skipped":
            lead = lead_score.prescreen(business, settings, chain)
            if not lead["skip_reason"]:
                continue  # Ahora encajaría: se revisará en el próximo lote (se re-evalúa a los 30 días).
            review.update(lead=lead)
        else:
            if "scan" not in review and crm.contacts(row["id"]):
                review["scan"] = {"emails": crm.contacts(row["id"])}
            lead = lead_score.score(business, review, settings, chain)
            if lead["skip_reason"]:
                review = lead_score.skipped(lead)
            else:
                review.update(lead=lead, priority=lead["score"])
        before = jsonlib.loads(row["assessment"]).get("priority")
        queue.assess(row["id"], review)
        changed += before != review["priority"]
    LOG.info("Puntuación recalculada: %s fichas, %s con cambios.", len(rows), changed)
    return 0


def sync_command(args, queue: ReviewQueue, settings: dict) -> int:
    configs, errors = mailboxes()
    for error in errors:
        LOG.warning("Correo: %s", error)
    seen, boxes = set(), []
    for cfg in configs:  # cada buzón de entrada una vez (un alias comparte el suyo)
        if cfg.can_receive and crm_module.mail_key(cfg) not in seen:
            seen.add(crm_module.mail_key(cfg))
            boxes.append(cfg)
    if not boxes:
        LOG.error("Falta configurar el correo: pon el IMAP de tu buzón en Ajustes › Correo.")
        return 1
    crm = CRM(queue, settings=settings)
    failed = 0
    for cfg in boxes:
        try:
            result = crm_module.sync_mail(crm, cfg)
        except MailError as exc:
            LOG.error("Buzón %s: %s", cfg.from_email, exc)
            failed += 1
            continue
        LOG.info("Buzón %s: %s mensajes leídos, %s guardados en conversaciones (%s).", cfg.from_email,
                 result.get("read", 0), result.get("stored", 0),
                 ", ".join(f"{k} {v}" for k, v in result.items()
                           if k in ("respuesta", "baja", "rebote", "ausencia", "cambio") and v) or "nada nuevo")
    return 1 if failed == len(boxes) else 0


def reset_command(args, queue: ReviewQueue, settings: dict) -> int:
    import shutil

    backup = queue.root / f"queue.backup-antes-reset-{common.now_iso()[:10]}.sqlite3"
    shutil.copy2(queue.root / "queue.sqlite3", backup)
    try:
        out = CRM(queue, settings=settings).reset_sent(args.slug)
    except crm_module.CRMError as exc:
        LOG.error("%s", exc)
        return 1
    LOG.info("Conversación %s a borrador: %s enviados y %s recibidos borrados, %s bajas quitadas, secuencia %s. Copia: %s",
             out["thread"], out["sent"], out["received"], out["suppressions"],
             "reimportada" if out["reimported"] else "SIN reimportar (revisa el fichero de outreach)", backup.name)
    return 0


def thresholds(settings: dict) -> dict:
    rules = settings.get("scoring", {})
    return {"warm": int(rules.get("warm", 60)), "hot": int(rules.get("hot", 80))}


def categories_command(args, queue: ReviewQueue, settings: dict) -> int:
    provider = DataForSEO.connect(1)
    try:
        known = CategoryCache(queue.root / "categories.json").load(provider, refresh=args.refresh)
    finally:
        provider.client.close()
    if args.search:
        term = words(args.search).replace(" ", "_")
        found = sorted(((n, c) for n, c in known.items() if term in n), key=lambda item: -item[1])
        for name, count in found[:60]:
            print(f"{name:45} {count:>10}")
        return 0 if found else 1
    missing = unknown_categories(settings, known)
    for sector, bad in missing.items():
        for category in bad:
            close = difflib.get_close_matches(category, known, n=3, cutoff=0.6)
            print(f"{sector}: «{category}» no existe." + (f" Parecidas: {', '.join(close)}" if close else ""))
    if not missing:
        total = sum(len(sector["categories"]) for sector in settings["sectors"].values())
        print(f"Las {total} categorías de config/ibiza.yaml existen en DataForSEO.")
    return 1 if missing else 0


def analyze_command(args, queue: ReviewQueue, settings: dict) -> int:
    crm = CRM(queue, settings=settings)
    if args.retry:
        args.lead = args.retry
        job = crm.latest_analysis_job(args.retry)
        card = queue.card(args.retry)
        if (job or {}).get("status") != "failed" and (not card or (card["analysis"] or {}).get("status") != "failed"):
            raise ValueError("No hay un análisis fallido para esa ficha.")
    if args.lead:
        if args.dry_run:
            result = autopilot.analyze_lead(queue, crm, args.lead, settings, dry_run=True)
            print(json.dumps({key: result.get(key) for key in ("slug", "prompt", "command")}, ensure_ascii=False, indent=2))
            return 0
        if args.retry and job and job["status"] == "failed":
            if not crm.resume_analysis_queue(job["id"], retry=True):
                raise ValueError("No se puede reintentar esa ficha ahora. Consulta la cola en Lotes.")
        else:
            crm.enqueue(args.lead, "manual")
        return worker_command(argparse.Namespace(max=args.limit), queue, settings)
    with worker_lock(queue.root):
        results = autopilot.analyze_hot(queue, settings, args.limit, args.dry_run)
    if not results:
        LOG.info("No hay prospectos calientes con web pendientes de análisis.")
    for result in results:
        if args.dry_run:
            print(json.dumps({key: result[key] for key in ("slug", "prompt", "command")}, ensure_ascii=False, indent=2))
    return 1 if any(result["status"] == "failed" for result in results) else 0


def positive_int(raw: str) -> int:
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("el valor debe ser positivo")
    return value


# Comandos largos que se ven en la bandeja mientras trabajan (tools/tasks.py): tipo de tarea y función.
TASKS = {"run": ("lote", run_lot), "review": ("revisor", review_command), "worker": ("analisis", worker_command),
         "analyze": ("analisis", analyze_command), "scan": ("escaneo", scan_command)}


def tracked(args, queue: ReviewQueue, settings: dict) -> int:
    kind, command = TASKS[args.action]
    lead = (args.lead[0] if isinstance(args.lead, list) and len(args.lead) == 1 else args.lead) \
        if getattr(args, "lead", None) else ""
    label = tasks.KINDS[kind]
    if lead and (card := queue.card(lead)):
        what = {"revisor": "Revisor IA", "escaneo": "Escaneo de su web"}.get(kind, "Análisis completo")
        label = f"{what} · {card['business'].get('name') or lead}"
    tasks.begin(tasks.Tasks(queue.connect), kind, label, lead)
    try:
        code = command(args, queue, settings)
    except BaseException as exc:
        tasks.finish(False, str(exc) or type(exc).__name__)
        raise
    tasks.finish(code == 0)
    return code


def accounts_command(args, accounts) -> int:
    """`cuentas`: listar, crear la principal, dar o quitar administración, activar, desactivar y cambiar
    contraseñas desde la terminal (la contraseña se pide sin eco)."""
    import getpass

    from accounts import AccountError
    from cryptography.fernet import Fernet

    what = args.cuentas_action
    if what == "clave":
        print(Fernet.generate_key().decode())
        return 0
    if what == "lista":
        for account in accounts.all():
            marks = ["principal"] if account.owner else []
            marks += ["administra"] if account.admin and not account.owner else []
            marks += [] if account.active else ["desactivada"]
            print(f"{account.email}\t{account.name}\t{', '.join(marks) or '-'}\t{account.created_at[:10]}")
        return 0

    def ask_password() -> str:
        first = getpass.getpass("Contraseña nueva: ")
        if first != getpass.getpass("Repítela: "):
            raise AccountError("Las dos contraseñas no coinciden.")
        return first

    try:
        if what == "principal":
            account = accounts.create(args.email, args.nombre or args.email.split("@")[0], ask_password(), owner=True,
                                      accepted_terms=True)
            print(f"Cuenta principal creada: {account.email}")
            return 0
        account = accounts.by_email(args.email)
        if account is None:
            raise AccountError(f"No hay ninguna cuenta con el email {args.email}.")
        if what == "contrasena":
            accounts.set_password(account.id, ask_password())
            print("Contraseña cambiada. Sus sesiones abiertas se han cerrado.")
        elif what in ("activar", "desactivar"):
            accounts.set_status(account.id, what == "activar")
            print(f"{account.email}: {'activada' if what == 'activar' else 'desactivada'}.")
        elif what == "admin":
            accounts.set_role(account.id, not args.quitar)
            print(f"{account.email}: {'ya no administra' if args.quitar else 'administra'}.")
    except AccountError as exc:
        LOG.error("%s", exc)
        return 1
    return 0


def use_account(args, accounts) -> None:
    """El proceso trabaja con las claves de una cuenta, las de Ajustes › Conexiones: la de `--cuenta EMAIL` (con
    sus datos y su configuración, para el cron de otras cuentas) o, sin él, la principal. Las de las demás
    cuentas, sin análisis completo; claude-cli y codex-cli, solo si la principal se lo permite. La tarea de la
    bandeja que sigue a este proceso (tasks.ENV), si la hay, se conserva."""
    task = {tasks.ENV: os.environ[tasks.ENV]} if os.environ.get(tasks.ENV) else {}
    if args.cuenta:
        account = accounts.by_email(args.cuenta)
        if account is None or not account.active:
            raise RuntimeError(f"No hay ninguna cuenta activa con el email {args.cuenta}.")
    else:
        account = accounts.owner()
        if account is None:
            LOG.warning("Aún no hay cuenta principal, así que no hay claves ni correo: abre la bandeja (serve), "
                        "créala y pon tus claves en Ajustes › Conexiones.")
            env = {key: value for key, value in os.environ.items() if not CREDENTIAL_ENV.fullmatch(key)}
            os.environ.clear()
            os.environ.update({**env, **task})
            return
        imported = accounts.import_env()
        if imported:
            LOG.info("Pasado a la cuenta principal lo que había en el entorno (%s): desde ahora se cambia en "
                     "Ajustes y ya puedes quitarlo del entorno.", ", ".join(imported))
    if not account.owner:
        if args.action in ("analyze", "worker"):
            raise RuntimeError("El análisis completo todavía solo está en la cuenta principal.")
        place = accounts.workspace(account)
        args.data_dir, args.config = place.root, place.search
        if args.action == "run":
            args.no_analyze = True
        if args.action == "review":
            args.no_enqueue = True
    env = accounts.process_env(account)
    os.environ.clear()
    os.environ.update({**env, **task})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=common.ROOT / "pipeline" / "review",
                        help="Directorio local de la bandeja y las capturas")
    parser.add_argument("--config", type=Path, help="Configuración alternativa a config/ibiza.yaml")
    parser.add_argument("--accounts-dir", type=Path, default=common.ROOT / "pipeline" / "cuentas",
                        help="Cuentas de la bandeja y los datos de cada una")
    parser.add_argument("--cuenta", metavar="EMAIL",
                        help="Trabaja con los datos, la configuración y las claves de esta cuenta (cron de otras cuentas)")
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="Descubre, revisa y guarda un lote")
    run.add_argument("--csv", type=Path, help="Usa un CSV como fuente en lugar de descubrir fichas por API")
    run.add_argument("--search-missing", action="store_true", help="Con CSV, consulta DataForSEO para localizar webs")
    run.add_argument("--limit", type=positive_int,
                     help="Máximo de webs a revisar por lote (las fichas fuera de perfil no cuentan). Por defecto, lot.limit")
    run.add_argument("--max-api-calls", type=positive_int,
                     help="Máximo de peticiones a DataForSEO por lote. Por defecto, lot.max_api_calls")
    run.add_argument("--zone", action="append", help="Limita el descubrimiento a una zona. Se puede repetir")
    run.add_argument("--sector", action="append", help="Limita el descubrimiento a un sector. Se puede repetir")
    run.add_argument("--refresh", action="store_true", help="Incluye fichas evaluadas que sigan pendientes")
    finding = run.add_mutually_exclusive_group()
    finding.add_argument("--discover", dest="discover", action="store_true", default=None,
                         help="Busca fichas nuevas aunque queden muchas por revisar")
    finding.add_argument("--no-discover", dest="discover", action="store_false", default=None,
                         help="No busques fichas nuevas: revisa solo las que ya hay, las mejores primero")
    run.add_argument("--no-browser", action="store_true", help="Consulta páginas sin capturas ni valoración visual")
    run.add_argument("--no-review", action="store_true", help="No pases el revisor IA")
    run.add_argument("--no-analyze", action="store_true", help="No encoles ni lances análisis completos")
    cats = actions.add_parser("categories", help="Comprueba las categorías de config/ibiza.yaml (gratis)")
    cats.add_argument("--check", action="store_true", help="Lista las categorías configuradas que no existen (por defecto)")
    cats.add_argument("--search", help="Busca categorías que contengan un texto, p. ej. consult")
    cats.add_argument("--refresh", action="store_true", help="Vuelve a descargar el listado aunque esté guardado")
    analyze = actions.add_parser("analyze", help="Análisis completo de una ficha (--lead) o de las calientes (modo antiguo)")
    analyze.add_argument("--lead", metavar="ID", help="Encola y analiza esta ficha (el id sale en la bandeja)")
    analyze.add_argument("--limit", type=positive_int, help="Máximo de análisis (por defecto, el de config/ibiza.yaml)")
    analyze.add_argument("--dry-run", action="store_true", help="Muestra qué se lanzaría sin ejecutar nada")
    analyze.add_argument("--retry", metavar="ID", help="Repite el análisis de esa ficha")
    review = actions.add_parser("review", help="Revisor IA sobre lo ya puntuado")
    review.add_argument("--lead", action="append", metavar="ID", help="Revisa esta ficha aunque ya esté revisada. Se puede repetir")
    review.add_argument("--limit", type=positive_int, help="Máximo de fichas (por defecto reviewer.max_per_lot)")
    review.add_argument("--min-score", type=int, help="Puntuación mínima (por defecto reviewer.min_score)")
    review.add_argument("--no-enqueue", action="store_true", help="No encoles análisis completos para lo aprobado")
    review.add_argument("--rehacer", action="store_true", help="Vuelve a revisar también lo ya revisado")
    review.add_argument("--calibrar", action="store_true",
                        help="Compara el revisor con tus decisiones a mano (Me interesa / Descartar). No guarda nada")
    review.add_argument("--modelo", default="", metavar="PROVEEDOR/MODELO",
                        help="Otro modelo solo para esta ejecución, p. ej. claude-cli/haiku u openai/gpt-4o-mini")
    scan = actions.add_parser("scan", help="Vuelve a escanear una ficha (su web o la que pusiste a mano) y pasa el revisor IA")
    scan.add_argument("--lead", required=True, metavar="ID", help="Id de la ficha (sale en la bandeja)")
    scan.add_argument("--no-browser", action="store_true", help="Sin capturas ni valoración visual")
    scan.add_argument("--no-review", action="store_true", help="No pases el revisor IA")
    actions.add_parser("rescore", help="Recalcula la puntuación por reglas de lo ya evaluado (sin red)")
    worker = actions.add_parser("worker", help="Procesa la cola de análisis completos")
    worker.add_argument("--max", type=positive_int, help="Máximo de análisis en esta ejecución")
    worker.add_argument("--wait", action="store_true", help="Espera hasta cinco segundos al trabajador anterior")
    actions.add_parser("sync", help="Lee las respuestas del buzón (IMAP)")
    reset = actions.add_parser("reset-envio", help="Deshace un envío de prueba: la conversación vuelve a borrador")
    reset.add_argument("slug", help="Slug del prospecto, p. ej. apartamentosdelrey-com")
    serve = actions.add_parser("serve", help="Abre la bandeja en http://127.0.0.1:8765")
    serve.add_argument("--port", type=positive_int, default=8765, help="Puerto local")
    serve.add_argument("--host", default=os.environ.get("TANDEM_HOST", "127.0.0.1"),
                       help="Interfaz (0.0.0.0 en contenedor)")
    accounts_parser = actions.add_parser("cuentas", help="Cuentas de la bandeja: lista, principal, admin, activar...")
    accounts_actions = accounts_parser.add_subparsers(dest="cuentas_action", required=True)
    accounts_actions.add_parser("lista", help="Lista las cuentas")
    owner_parser = accounts_actions.add_parser("principal", help="Crea la cuenta principal (pide la contraseña)")
    owner_parser.add_argument("email")
    owner_parser.add_argument("--nombre", default="", help="Tu nombre (por defecto, lo de antes de la @)")
    for name, help_text in (("activar", "Vuelve a activar una cuenta"), ("desactivar", "Desactiva una cuenta y cierra su sesión"),
                            ("contrasena", "Cambia la contraseña de una cuenta (pide la nueva)")):
        accounts_actions.add_parser(name, help=help_text).add_argument("email")
    admin_parser = accounts_actions.add_parser("admin", help="Da (o quita, con --quitar) la administración")
    admin_parser.add_argument("email")
    admin_parser.add_argument("--quitar", action="store_true")
    accounts_actions.add_parser("clave", help="Genera un valor para TANDEM_DATA_KEY")
    args = parser.parse_args(argv)
    if args.action == "serve" and args.port > 65535:
        parser.error("el puerto debe estar entre 1 y 65535")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        copied = common.seed_config()
    except OSError as exc:  # config/ de solo lectura: config_file() sigue leyendo los de la imagen
        LOG.warning("No se pudieron copiar a config/ los archivos nuevos de la imagen: %s", exc)
    else:
        if copied:
            LOG.info("Archivos nuevos copiados a config/ desde la imagen: %s", ", ".join(copied))
    try:
        if args.cuenta and args.action in ("serve", "cuentas"):
            raise RuntimeError("La bandeja y «cuentas» son de todas las cuentas: lánzalos sin --cuenta.")
        # Lanzado por la bandeja (ACCOUNT_ENV): ya trae las claves de su cuenta. Si no, se cogen de la cuenta.
        if args.action in ("cuentas", "serve") or args.cuenta or not os.environ.get(ACCOUNT_ENV):
            if args.action == "cuentas" and args.cuentas_action == "clave":
                return accounts_command(args, None)
            accounts = Accounts(args.accounts_dir, owner_data=args.data_dir, owner_search=args.config)
            if args.action == "cuentas":
                return accounts_command(args, accounts)
            if args.action != "serve":
                use_account(args, accounts)
        settings = load_settings(args.config)
        queue = ReviewQueue(args.data_dir)
        if args.action in TASKS and not getattr(args, "dry_run", False) and not getattr(args, "calibrar", False):
            return tracked(args, queue, settings)
        if args.action == "categories":
            return categories_command(args, queue, settings)
        if args.action == "rescore":
            return rescore_command(args, queue, settings)
        if args.action == "sync":
            return sync_command(args, queue, settings)
        if args.action == "reset-envio":
            return reset_command(args, queue, settings)
        from review_web import create_app

        imported = accounts.import_env()
        if imported:
            LOG.info("Pasado a la cuenta principal lo que había en el entorno (%s): desde ahora se cambia en "
                     "Ajustes y ya puedes quitarlo del entorno.", ", ".join(imported))
        # Desde aquí nada de la bandeja lee claves ni correo del entorno: cada cuenta usa las suyas.
        for variable in [key for key in os.environ if key in SECRET_VARIABLES]:
            del os.environ[variable]
        if os.environ.get("TANDEM_SECRET_KEY"):
            LOG.warning("TANDEM_SECRET_KEY ya no se usa: las sesiones se firman con %s.",
                        args.accounts_dir / ".clave-sesion")
        if legacy_role_vars():
            LOG.warning("Ya no se usan (el modelo de cada papel se elige en Ajustes): %s. Puedes quitarlas del "
                        "entorno.", ", ".join(legacy_role_vars()))
        if os.environ.get("TANDEM_AUTH_USER"):
            LOG.warning("TANDEM_AUTH_USER y TANDEM_AUTH_PASSWORD ya no se usan: la bandeja tiene cuentas.")
        app = create_app(queue, settings, config_path=args.config, accounts=accounts, poll_mail=True,
                         import_env=True)
        if app.config["SETUP_TOKEN"]:
            where = f"http://{args.host if args.host not in ('0.0.0.0', '::') else '<tu-dominio>'}:{args.port}"
            LOG.warning("Aún no hay cuenta principal. Créala (enlace de un solo uso, cambia en cada arranque): "
                        "%s/configurar?clave=%s", where, app.config["SETUP_TOKEN"])
        app.run(host=args.host, port=args.port, debug=False, use_reloader=False)
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.Error, MailError, LLMError) as exc:
        LOG.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
