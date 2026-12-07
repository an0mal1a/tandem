"""Análisis completo automático (/analyze en Claude Code o, si lo eliges, en Codex).

Lo lanzan la cola de trabajos (el revisor IA dice «analizar» o pulsas «Analizar a fondo» en la
bandeja) o, en el modo antiguo, las fichas que superan `autopilot.analyze_min_score`:

1. Escribe lo que DataForSEO devolvió de su ficha de Google en pipeline/review/gbp/<id>.md
   (dato de herramienta, sirve de evidencia en raw/gbp.md).
2. Lanza `claude -p "/analyze <url> --gbp <archivo>"` en modo no interactivo y con permisos
   mínimos: solo escribe en prospects/, solo ejecuta los scripts del repo, puede usar
   DataForSEO y no tiene acceso libre a la red. Cualquier otra herramienta se deniega.
3. Recoge el resultado: potencial, veredicto de web, secuencia de emails y coste, e importa la
   secuencia en la bandeja (tools/crm.py) para revisarla y enviarla con un botón.

Con Codex (`autopilot.model: codex-cli/<modelo>`), `codex exec` sigue los mismos comandos,
skills y agentes leyéndolos, con estos límites:
    - Directorio de trabajo prospects/ y sandbox workspace-write: solo escribe ahí, en pipeline/,
      en .venv y en la caché de uv. Lee el resto del repo y tiene red para los GET pasivos.
    - .codex/rules/passive.rules prohíbe los escáneres y .codex/hooks.json pasa cada comando por
      .claude/hooks/block_active_scanning.py (POST, envío de datos, leer .env). Antes de lanzar
      Codex se comprueba que ese es el único hook del proyecto.
    - No tiene el MCP de DataForSEO ni claude-seo ni las credenciales. Los datos de la fase 2 los pide
      el bot antes de lanzarlo (tools/seo_data.py, con el tope de config/scoring.yaml) y los deja en
      prospects/<slug>/raw/seo/; Codex hace la fase 2 con ellos. La revisión on-page de claude-seo
      no la tiene: lo anota en Limitaciones.

Una ficha sin web propia no tiene nada que analizar a fondo, pero tampoco es un fallo que pare la cola:
con lo que ya hay en la bandeja se prepara su primer mensaje por el canal descubierto (email, WhatsApp o
redes, como «Redactar con IA» en la ficha) y la cola sigue (contact_without_website).

Nunca envía nada: el análisis solo deja borradores en prospects/<slug>/outreach/ (o en la bandeja).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

import common
import first_email
import phones
import seo_data
import sequence
import social
from discovery import Business
from llm import CLI_PROVIDERS, EFFORTS, cli_allowed, parse_spec, role_spec

LOG = logging.getLogger("prospecting")

BASE_TOOLS = [
    "Read(./**)", "Glob", "Grep", "Skill", "Agent", "Task", "TodoWrite",
    "Edit(prospects/**)", "Write(prospects/**)", "Edit(./prospects/**)", "Write(./prospects/**)",
    "Bash(uv run python tools/*)", "Bash(uv run --extra render python tools/*)",
    "Bash(ls:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(wc:*)",
    "mcp__dataforseo",
]
# Variables que el análisis no necesita. Las claves de API, en concreto, harían que Claude Code o
# Codex facturasen por API en vez de usar tu sesión.
STRIPPED_ENV = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DATAFORSEO_USERNAME", "DATAFORSEO_LOGIN",
                "DATAFORSEO_PASSWORD", "PROSPECTING_SMTP_PASSWORD", "PROSPECTING_IMAP_PASSWORD")
# El único hook de proyecto que Codex puede ejecutar sin pedir confianza (se comprueba antes).
CODEX_HOOK = 'python3 "$(git rev-parse --show-toplevel)/.claude/hooks/block_active_scanning.py"'
CODEX_RULES = common.ROOT / ".codex" / "rules" / "passive.rules"
CODEX_HOOKS = common.ROOT / ".codex" / "hooks.json"
# Lo que bloquea las herramientas activas. Sin sandbox de Codex (en el contenedor), si un análisis
# los toca se restauran al terminar y el análisis cuenta como fallido.
POLICY_FILES = (CODEX_RULES, CODEX_HOOKS, common.ROOT / ".claude" / "hooks" / "block_active_scanning.py")
ANALYSIS_OFF_MESSAGE = ("El análisis completo necesita claude-cli o codex-cli, desactivados en esta "
                        "instalación (TANDEM_ALLOW_CLI=0). Hazlo desde una instalación que los permita.")


def saved_steps(slug: str) -> list[tuple[str, tuple[Path, ...]]]:
    """Resultados en disco que pueden usarse para mostrar avance y recuperar un intento."""
    base = common.prospect_dir(slug)
    steps = []

    def add(label: str, *paths: Path) -> None:
        if all(path.is_file() and path.stat().st_size for path in paths):
            steps.append((label, paths))

    def read_json(relative: str) -> dict:
        try:
            data = json.loads((base / relative).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    try:
        if read_json("meta.json"):
            add("Ficha creada", base / "meta.json")
        fetch_log = read_json("raw/fetch_log.json")
        if fetch_log.get("fetched_at") and not fetch_log.get("error"):
            add("Web descargada", base / "raw/fetch_log.json", base / "raw/home.html")
        if read_json("derived/stack.json"):
            add("Tecnología analizada", base / "derived/stack.json", base / "derived/text/home.txt")
        if read_json("derived/triage.json"):
            add("Puntuación técnica calculada", base / "derived/triage.json")
        add("Ficha de Google guardada", base / "raw/gbp.md")
        if read_json("raw/render.json"):
            add("Capturas listas", base / "raw/render.json", base / "raw/screens/mobile-fold.png",
                base / "raw/screens/desktop-fold.png")
        if read_json("derived/renewal.json").get("verdict"):
            add("Web valorada", base / "derived/renewal.json")
        add("Informe escrito", base / "analysis.md")
        if any(path.is_file() and path.stat().st_size for path in (base / "raw/seo").glob("*")):
            steps.append(("Datos de SEO guardados", (base / "raw/seo",)))
        draft = sequence.latest_draft(slug)
        if draft:
            add("Borrador escrito", draft)
    except OSError:
        # Un archivo puede cambiar mientras lo escribe el análisis.
        pass
    return steps


def analysis_progress(slug: str) -> dict:
    steps = saved_steps(slug)
    updated_at = 0.0
    for _, paths in steps:
        for path in paths:
            try:
                updated_at = max(updated_at, path.stat().st_mtime)
            except OSError:
                pass
    return {"steps": [label for label, _ in steps],
            "updated_at": datetime.fromtimestamp(updated_at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if updated_at else None}


def resume_instructions(slug: str) -> str:
    steps = saved_steps(slug)
    if not steps:
        return ""
    base = common.prospect_dir(slug)
    files = "\n".join(f"- {label}: " + ", ".join(path.relative_to(base).as_posix() for path in paths)
                      for label, paths in steps)
    return (
        f"\n\nReintento del análisis de {slug}. En prospects/{slug}/ quedaron estos resultados:\n{files}\n"
        "Lee primero esos archivos. Al seguir analyze.md y sus skills, da por hechos los pasos cuyos resultados "
        "guardados sean válidos y reutiliza las pruebas. No repitas descargas, capturas, cálculos ni peticiones "
        "de SEO cuyos resultados ya sean suficientes. Completa solo los pasos pendientes o con resultados incompletos. "
        "Si hay analysis.md, continúa desde el informe existente, comprueba sus secciones y no lo des por terminado "
        "solo porque existe. Verifica la evidencia antes de finalizar. Si procede una secuencia, valida y aprovecha "
        "el borrador que ya exista o redacta lo que falte."
    )


def gbp_markdown(business: Business, review: dict) -> str:
    lead = review.get("lead") or {}
    rows = [
        ("Nombre", business.name),
        ("Categoría principal", business.category or (business.category_ids[0] if business.category_ids else "")),
        ("Otras categorías", ", ".join(business.category_ids[1:])),
        ("Dirección", business.address or business.town),
        ("Teléfono", business.phone),
        ("Web enlazada en la ficha", business.url),
        ("Valoración", f"{business.rating:.1f} sobre 5" if business.rating else ""),
        ("Número de reseñas", str(business.reviews)),
        ("Ficha verificada por el negocio", "sí" if business.claimed else "no"),
        ("Fotos", str(business.photos) if business.photos else ""),
        ("Horario", business.hours),
        ("Estado", "cerrado temporalmente" if business.seasonal else ""),
        ("Descripción", business.description),
        ("Enlace a la ficha", business.listing_url),
    ]
    lines = [f"# Ficha de Google: {business.name}", "",
             f"Fuente: DataForSEO Business Listings, leída por el piloto automático el {date.today().isoformat()}.",
             "Es lo que devolvió la API, sin reseñas individuales.", ""]
    lines += [f"- {label}: {value}" for label, value in rows if value]
    if lead:
        lines += ["", "## Contexto del piloto automático (no es evidencia de la ficha)", "",
                  f"- Sector del perfil: {lead.get('sector_label') or 'sin sector'} (nivel {lead.get('tier') or '-'})",
                  f"- Puntuación de prospecto: {lead.get('score', 0)}/100",
                  f"- Propuesta inicial: {lead.get('pitch') or '-'}"]
    return "\n".join(lines) + "\n"


def engine(settings: dict) -> tuple[str, str, str]:
    """(proveedor, modelo, razonamiento) del análisis: autopilot.model y autopilot.effort de Ajustes o,
    vacío, el valor por defecto (llm.ROLE_DEFAULTS)."""
    if not cli_allowed():
        raise RuntimeError(ANALYSIS_OFF_MESSAGE)
    options = settings.get("autopilot") or {}
    provider, model = parse_spec(role_spec("ANALYSIS", str(options.get("model") or ""))[0])
    provider = provider or "claude-cli"
    if provider not in CLI_PROVIDERS:
        raise RuntimeError("El análisis completo se hace con claude-cli o codex-cli (autopilot.model).")
    effort = str(options.get("effort") or "").strip().lower()
    if effort and effort not in EFFORTS:
        raise RuntimeError(f"autopilot.effort debe ser uno de: {', '.join(EFFORTS)}.")
    return provider, model, effort if provider == "codex-cli" else ""


def _shown(path: Path) -> str:
    try:
        return path.relative_to(common.ROOT).as_posix()
    except ValueError:
        return str(path)


def vet_codex_policy() -> None:
    """Codex solo corre con los bloqueos del repo y sin otros hooks de proyecto."""
    if not CODEX_RULES.is_file():
        raise RuntimeError(f"Falta {_shown(CODEX_RULES)}: sin él Codex no bloquea los escáneres.")
    try:
        hooks = json.loads(CODEX_HOOKS.read_text(encoding="utf-8")).get("hooks") or {}
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"No se puede leer {_shown(CODEX_HOOKS)}.") from exc
    commands = [hook.get("command") for groups in hooks.values() for group in groups
                for hook in group.get("hooks") or []]
    pre = [hook.get("command") for group in hooks.get("PreToolUse") or [] for hook in group.get("hooks") or []]
    if commands != [CODEX_HOOK] or pre != [CODEX_HOOK]:
        raise RuntimeError(f"{_shown(CODEX_HOOKS)} ha cambiado: el análisis con Codex solo "
                           "admite el hook de observación pasiva del repo. Revísalo antes de seguir.")


def codex_sandbox() -> str:
    """El sandbox de Codex (bubblewrap) necesita crear espacios de nombres, y un contenedor Docker normal
    no lo permite. Con TANDEM_CODEX_SANDBOX=container (lo pone el Dockerfile) Codex corre sin sandbox
    propio: el contenedor hace de sandbox, el hook y las reglas siguen bloqueando lo activo y los archivos
    de esa política se restauran si el análisis los toca (restore_policy)."""
    return "danger-full-access" if os.environ.get("TANDEM_CODEX_SANDBOX", "").strip() == "container" \
        else "workspace-write"


def policy_snapshot() -> dict[Path, bytes | None]:
    return {path: path.read_bytes() if path.is_file() else None for path in POLICY_FILES}


def restore_policy(snapshot: dict[Path, bytes | None]) -> list[str]:
    """Deja los archivos de la política como estaban antes del análisis y dice cuáles cambiaron."""
    changed = []
    for path, data in snapshot.items():
        if (path.read_bytes() if path.is_file() else None) == data:
            continue
        changed.append(_shown(path))
        if data is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return changed


def codex_command(model: str, effort: str, last_message: Path) -> list[str]:
    binary = shutil.which("codex")
    if not binary:
        raise RuntimeError("No se encuentra el ejecutable codex. Instala Codex o usa claude-cli en autopilot.model.")
    vet_codex_policy()
    root = common.ROOT
    (root / "prospects").mkdir(exist_ok=True)
    sandbox = codex_sandbox()
    cmd = [binary, "exec", "-C", str(root / "prospects"), "--sandbox", sandbox]
    if sandbox == "workspace-write":
        cmd += ["-c", "sandbox_workspace_write.network_access=true", "--add-dir", str(root / "pipeline")]
        uv_cache = Path(os.environ.get("UV_CACHE_DIR") or Path.home() / ".cache" / "uv")
        for extra in (root / ".venv", uv_cache):
            if extra.is_dir():
                cmd += ["--add-dir", str(extra)]
    # El hook del repo es de proyecto y Codex pide confianza para ejecutarlo: se concede solo a esta
    # ejecución después de comprobar (vet_codex_policy) que es el único hook del proyecto.
    cmd += ["--ephemeral", "--dangerously-bypass-hook-trust", "--color", "never", "--json", "-o", str(last_message)]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["-c", f'model_reasoning_effort="{effort}"']
    return cmd


def command(settings: dict, last_message: Path | None = None) -> list[str]:
    options = settings.get("autopilot") or {}
    provider, model, effort = engine(settings)
    if provider == "codex-cli":
        return codex_command(model, effort, last_message or common.ROOT / "pipeline" / "review" / "analyses" / "codex.last.md")
    binary = shutil.which("claude")
    if not binary:
        raise RuntimeError("No se encuentra el ejecutable claude. Instala Claude Code o desactiva el análisis automático.")
    cmd = [binary, "-p", "--output-format", "json", "--permission-mode", "dontAsk", "--no-session-persistence"]
    if model:
        cmd += ["--model", model]
    if options.get("max_budget_usd"):
        cmd += ["--max-budget-usd", str(options["max_budget_usd"])]
    tools = BASE_TOOLS + [str(tool) for tool in options.get("extra_allowed_tools") or []]
    return cmd + ["--allowedTools", ",".join(tools)]


def prompt(url: str, gbp: Path | None, review: dict, ai: dict | None = None, contact: dict | None = None,
           provider: str = "claude-cli", phone: str = "", profiles: list[str] | None = None) -> str:
    lead = review.get("lead") or {}
    arguments = url + (f" --gbp {gbp.relative_to(common.ROOT).as_posix()}" if gbp else "")
    target = f"/analyze {arguments}"
    context = ""
    if ai:
        context += (f"El revisor IA dijo «{ai.get('decision')}»: {ai.get('summary', '')} "
                    f"Gancho que vio: {ai.get('angle') or '-'} (compruébalo; no es evidencia).\n")
    if contact:
        context += (f"Email de contacto publicado por el negocio: {contact['email']} (encontrado en "
                    f"{contact.get('source_url') or 'su web'}). Úsalo en «Para:» de la secuencia si lo confirmas.\n")
    elif phones.is_mobile(phone):
        context += (f"El negocio no publica ningún email, pero el teléfono de su ficha es un móvil "
                    f"({phones.pretty(phone)}). Si procede contactar, deja un WhatsApp («Canal: whatsapp», un solo "
                    "mensaje, ver playbooks/whatsapp-style.md) en lugar de los emails, salvo que encuentres un "
                    "email publicado en su web.\n")
    elif profiles:
        context += (f"El negocio no publica ningún email ni un móvil, pero enlaza {social.pretty(profiles[0])} "
                    f"({profiles[0]}). Si procede contactar, deja un mensaje por redes («Canal: "
                    f"{social.network(profiles[0])}», «Para: {profiles[0]}», un solo mensaje en «## Mensaje por redes», "
                    "ver playbooks/social-style.md) en lugar de los emails, salvo que encuentres un email publicado en "
                    "su web.\n")
    try:
        key, goal = sequence.objective(sequence.load_outreach())
        context += (f"Objetivo del primer contacto: «{goal.get('label') or key}». Sigue su «goal» de config/outreach.yaml "
                    f"(objectives) y pon «Objetivo: {key}» en la cabecera de la secuencia.\n")
    except (OSError, ValueError):
        pass
    if provider == "codex-cli":
        return codex_prompt(arguments, lead, context)
    return (
        f"{target}\n\n"
        "Contexto del piloto automático (orientativo, no es evidencia): "
        f"sector «{lead.get('sector_label') or 'sin sector'}», puntuación {lead.get('score', 0)}/100. "
        f"Lo que podría ofrecerle: {lead.get('pitch') or '-'}\n"
        f"{context}"
        "Si el potencial no es bajo y hay un gancho probado, deja la secuencia completa en "
        "prospects/<slug>/outreach/secuencia-<fecha>.md con el agente outreach-writer y pasa el lint.\n"
        "Estás en modo no interactivo: lanza UN comando por llamada de Bash, sin `;`, `&&`, `cd`, variables "
        "ni `sed -i`; el directorio de trabajo ya es la raíz del repo. Lee y escribe archivos con Read, Edit y "
        "Write usando rutas relativas (prospects/<slug>/...). No preguntes nada. Si falta algo, anótalo en Limitaciones y "
        "sigue. Si una herramienta se deniega, sigue sin ella. Nunca envíes ni programes nada."
    )


def codex_prompt(arguments: str, lead: dict, context: str) -> str:
    root = common.ROOT.as_posix()
    return (
        f"Analiza esta empresa: {arguments}\n\n"
        f"Trabajas en el repo {root} haciendo tú el trabajo que haría Claude Code con sus instrucciones:\n"
        f"1. Lee {root}/CLAUDE.md: sus reglas duras son obligatorias. Después sigue {root}/.claude/commands/"
        f"analyze.md tomando como $ARGUMENTS «{arguments}».\n"
        f"2. Donde diga «skill X», lee {root}/.claude/skills/X/SKILL.md y sigue sus pasos. Donde diga «agente Y», "
        f"lee {root}/.claude/agents/Y.md y haz tú ese trabajo: no tienes subagentes.\n"
        f"3. Ejecuta los scripts con {root} como directorio de trabajo: `uv run python tools/<script>.py ...` "
        "(las capturas, `uv run --extra render python tools/screenshot.py <slug>`). Un comando por llamada.\n"
        f"4. Solo puedes escribir en {root}/prospects/ (los scripts actualizan además pipeline/). Crea y edita "
        "los archivos del prospecto con rutas absolutas.\n"
        f"5. Fase 2: no tienes DataForSEO ni claude-seo, pero el bot ya ha pedido los datos y están en "
        f"{root}/prospects/<slug>/raw/seo/ (fetch_log.json dice qué keywords, por qué, qué se pidió y qué falló). "
        "Si toca la fase 2, sigue la skill deep-analysis con esos archivos en vez de hacer llamadas: sáltate la "
        "revisión on-page de claude-seo y las comprobaciones de coste, y anota en Limitaciones lo que falte. "
        "Cada cifra de SEO cita su archivo de raw/seo/; sin archivo, [N/V]. Si no hay datos, haz la "
        "rúbrica como «estimación sin datos de herramienta».\n"
        "6. Si un comando se bloquea (reglas del repo, hook de observación pasiva, sandbox), no lo intentes "
        "por otro camino: sigue sin él y anótalo. Nunca abras el archivo de credenciales del repo.\n"
        "7. No preguntes nada: si falta algo, anótalo en Limitaciones y sigue. Nunca envíes ni programes "
        "emails ni mensajes.\n\n"
        "Contexto del piloto automático (orientativo, no es evidencia): "
        f"sector «{lead.get('sector_label') or 'sin sector'}», puntuación {lead.get('score', 0)}/100. "
        f"Lo que podría ofrecerle: {lead.get('pitch') or '-'}\n"
        f"{context}"
        "Si el potencial no es bajo y hay un gancho probado, deja la secuencia completa en "
        f"{root}/prospects/<slug>/outreach/secuencia-<fecha>.md siguiendo el agente outreach-writer y comprueba "
        "que `uv run python tools/lint_email.py <slug>` da OK.\n"
        "Termina con la respuesta corta del paso 7 de analyze.md."
    )


def codex_output(done: subprocess.CompletedProcess, last_message: Path) -> dict:
    text = last_message.read_text(encoding="utf-8").strip() if last_message.is_file() else ""
    if done.returncode or not text:
        return {"is_error": True, "result": text or (done.stderr or done.stdout or "Codex no respondió")[-1000:]}
    return {"is_error": False, "result": text}


def collect(slug: str, output: dict) -> tuple[str, dict]:
    base = common.prospect_dir(slug)
    row = next((r for r in common.read_pipeline() if r["slug"] == slug), {})
    drafts = sorted(path.name for path in (base / "outreach").glob("*.md")) if (base / "outreach").is_dir() else []
    result = {
        "potential": row.get("potential", ""), "renewal": row.get("renewal", ""),
        "renewal_score": row.get("renewal_score", ""), "seo_difficulty": row.get("seo_difficulty", ""),
        "pipeline_status": row.get("status", ""), "has_analysis": (base / "analysis.md").is_file(),
        "drafts": drafts, "cost_usd": output.get("total_cost_usd"),
        "summary": str(output.get("result") or "")[:4000],
    }
    if output.get("is_error"):
        result["error"] = str(output.get("result") or output.get("subtype") or "Error del análisis")[:1000]
    elif not result["has_analysis"]:
        result["error"] = "El proceso terminó sin guardar el informe de análisis."
    return ("done" if result["has_analysis"] and not output.get("is_error") else "failed"), result


def seo_phase(slug: str, business: Business, review: dict, settings: dict) -> dict | None:
    """Con Codex, los datos de DataForSEO de la fase 2 los pide el bot antes (tools/seo_data.py). No
    repite si ya hay datos de una vuelta anterior; un fallo nunca para el análisis."""
    try:
        config = seo_data.scoring()
        if not (config.get("deep_analysis") or {}).get("prefetch_with_codex", True) or seo_data.already_fetched(slug):
            return None
        log = seo_data.prefetch(slug, business, review, settings, chooser=seo_data.llm_chooser(settings),
                                config=config)
    except Exception as exc:  # noqa: BLE001
        LOG.warning("Fase 2 de %s sin datos de DataForSEO: %s", slug, exc)
        return None
    LOG.info("Fase 2 de %s: %d peticiones a DataForSEO (%.3f $), %d archivos%s", slug, log["calls"],
             log["cost_usd"], len(log["files"]), f", {len(log['errors'])} avisos" if log["errors"] else "")
    return log


def analyze_one(queue, lead_id: str, business: Business, review: dict, settings: dict, dry_run: bool = False,
                ai: dict | None = None, contact: dict | None = None, previous: dict | None = None) -> dict:
    url = review.get("website") or business.url
    slug = common.slugify(url)
    base = common.prospect_dir(slug)
    logs = queue.root / "analyses"
    resume = bool(previous and previous["slug"] == slug and previous["status"] in ("failed", "running"))
    if (base / "analysis.md").is_file() and not resume:
        status, result = collect(slug, {})
        result["summary"] = "Ya existía un análisis de este prospecto; no se ha repetido."
        if not dry_run:
            queue.start_analysis(lead_id, slug)
            queue.finish_analysis(lead_id, status, result)
        return {"slug": slug, "status": status, **result}
    gbp = None
    if not (base / "raw" / "gbp.md").exists():
        gbp = queue.root / "gbp" / f"{lead_id}.md"
    provider = engine(settings)[0]
    last_message = logs / f"{lead_id}.last.md"
    profiles = list(dict.fromkeys(p for p in (social.normalize(u) for u in [business.url or ""]
                                              + list((review.get("scan") or {}).get("social_links") or [])) if p))
    cmd, text = (command(settings, last_message),
                 prompt(url, gbp, review, ai, contact, provider, business.phone, profiles))
    if resume:
        text += resume_instructions(slug)
    if dry_run:
        return {"slug": slug, "status": "dry_run", "command": cmd, "prompt": text}
    if gbp:
        gbp.parent.mkdir(parents=True, exist_ok=True)
        gbp.write_text(gbp_markdown(business, review), encoding="utf-8")
    logs.mkdir(parents=True, exist_ok=True)
    queue.start_analysis(lead_id, slug)
    env = {key: value for key, value in os.environ.items() if key not in STRIPPED_ENV}
    if provider == "codex-cli":  # el token de tu suscripción de Claude solo le hace falta a Claude Code
        env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    timeout = int((settings.get("autopilot") or {}).get("timeout_minutes") or 30) * 60
    LOG.info("Análisis completo de %s (%s) con %s...", business.name, slug, provider)
    if provider == "codex-cli":
        seo_phase(slug, business, review, settings)
    guarded = provider == "codex-cli" and codex_sandbox() != "workspace-write"
    snapshot = policy_snapshot() if guarded else {}
    try:
        if provider == "codex-cli":
            last_message.unlink(missing_ok=True)
        done = subprocess.run(cmd, input=text, capture_output=True, text=True, cwd=common.ROOT, env=env,
                              timeout=timeout, check=False)
        (logs / f"{lead_id}.json").write_text(done.stdout, encoding="utf-8")
        (logs / f"{lead_id}.log").write_text(done.stderr, encoding="utf-8")
        if provider == "codex-cli":
            output = codex_output(done, last_message)
        else:
            try:
                output = json.loads(done.stdout)
                if not isinstance(output, dict):
                    raise ValueError("La salida no es un objeto JSON.")
            except ValueError:
                output = {"is_error": True, "result": (done.stderr or done.stdout or "Salida no válida")[-1000:]}
            if done.returncode and not output.get("is_error"):
                output = {**output, "is_error": True, "result": output.get("result") or done.stderr[-1000:]}
    except subprocess.TimeoutExpired as exc:
        for suffix, data in ((".json", exc.stdout), (".log", exc.stderr)):
            if isinstance(data, bytes):
                data = data.decode("utf-8", errors="replace")
            (logs / f"{lead_id}{suffix}").write_text(data or "", encoding="utf-8")
        output = {"is_error": True, "result": f"El análisis superó {timeout // 60} minutos."}
    except OSError as exc:
        output = {"is_error": True, "result": str(exc)}
    if changed := restore_policy(snapshot):
        LOG.warning("%s: el análisis cambió %s; restaurado. Revisa %s.", slug, ", ".join(changed),
                    _shown(logs / f"{lead_id}.log"))
        output = {"is_error": True, "result": f"El análisis cambió la política de observación pasiva "
                                              f"({', '.join(changed)}). Se ha restaurado y el análisis no cuenta."}
    status, result = collect(slug, output)
    queue.finish_analysis(lead_id, status, result)
    LOG.info("%s · análisis %s · potencial %s · web %s", business.name,
             "listo" if status == "done" else "fallido", result["potential"] or "-", result["renewal"] or "-")
    return {"slug": slug, "status": status, **result}


def analyses_per_lot(settings: dict) -> int:
    """Análisis completos por ejecución (autopilot.max_analyses_per_lot): 3 si no está puesto, 0 = sin tope."""
    value = (settings.get("autopilot") or {}).get("max_analyses_per_lot")
    return 3 if value is None or value == "" else max(int(value), 0)


def analyze_hot(queue, settings: dict, limit: int | None = None, dry_run: bool = False) -> list[dict]:
    options = settings.get("autopilot") or {}
    limit = limit if limit is not None else analyses_per_lot(settings)
    if not dry_run:
        queue.abandon_running()
    minimum = int(options.get("analyze_min_score") or settings.get("scoring", {}).get("hot", 80))
    results = []
    for lead_id, business, review in queue.for_analysis(minimum, limit or -1):  # -1: sin LIMIT en SQLite
        results.append(analyze_one(queue, lead_id, business, review, settings, dry_run))
    return results


def has_website(card: dict) -> bool:
    """Si la ficha tiene una web propia que analizar a fondo (no solo su ficha de Google o sus redes)."""
    review = card.get("review") or {}
    return bool(review.get("website") or (card.get("business") or {}).get("url")) \
        and review.get("status") != "no_website"


def contact_without_website(crm, lead_id: str, card: dict, dry_run: bool = False, drafter=None) -> dict:
    """Ficha sin web propia en la cola de análisis: no hay web que analizar a fondo, pero no es un fallo y la
    cola sigue. Con lo que ya hay en la bandeja (ficha de Google, escaneo y revisor IA) prepara el primer
    mensaje por el canal que se haya descubierto, el primero de writer.channels con dirección publicada
    (email, un móvil para WhatsApp o un perfil de Instagram o Facebook), igual que «Redactar con IA» en la
    ficha (tools/first_email.py). No toca una conversación ni un borrador que ya existan. `drafter` sustituye
    a first_email.draft (pruebas). Nunca envía: deja el borrador en la ficha para revisarlo y enviarlo."""
    name = (card.get("business") or {}).get("name") or lead_id
    base = {"slug": "", "status": "done", "contact": True, "drafted": False, "channel": "", "potential": "",
            "renewal": ""}

    def finish(note: str, **extra) -> dict:
        LOG.info("%s · %s", name, note)
        return {**base, **extra, "note": note[:600], "summary": note[:600]}

    if crm.suppressed_lead(lead_id):
        return finish("Sin web propia y pidió la baja: no se prepara ningún mensaje.")
    if thread := crm.current_thread(lead_id):
        what = "un borrador" if thread["status"] == "draft" else "una conversación"
        return finish(f"Sin web propia que analizar. Ya tenía {what} en la bandeja: no se ha tocado.")
    ready = crm.channel_ready(lead_id)
    channel = next((c for c in crm.channel_order() if ready.get(c)), "")
    if not channel:
        phone = crm.lead_phone(lead_id)
        return finish("Sin web propia ni email, móvil o perfil de Instagram o Facebook publicados: no hay por dónde "
                      "escribirle" + (f". Teléfono de su ficha: {phones.pretty(phone)}." if phone else "."))
    profile = next(iter(crm.lead_profiles(lead_id)), "") if channel == "social" else ""
    label = {"whatsapp": "WhatsApp", "social": f"mensaje por {social.network_label(profile)}"}.get(channel, "email 1")
    ai = crm.review(lead_id)
    if dry_run:
        return {**base, "status": "dry_run", "channel": channel, "command": None,
                "prompt": first_email.build_prompt(card, ai, crm.cfg, channel)}
    try:
        if drafter:
            result = drafter(card, ai, channel=channel)
        else:
            writer = crm.cfg.get("writer") or {}
            result = first_email.draft(card, ai, crm.cfg, default=str(writer.get("model") or ""),
                                       cli_model=str(writer.get("cli_model") or "sonnet"), channel=channel)
        note = "Sin web propia: preparado por la cola de análisis. " + str(result.get("note") or "")
        crm.start_draft(lead_id, "", result.get("subjects") or [], result["body"], note[:900],
                        (ai or {}).get("hook") or "", channel=channel)
    except Exception as exc:  # noqa: BLE001  el modelo puede fallar: la cola sigue y se prepara a mano
        LOG.warning("%s: no se pudo redactar su %s: %s", name, label, exc)
        return finish(f"Sin web propia. No se pudo redactar su {label} con IA ({exc}). Prepáralo desde la ficha.",
                      channel=channel)
    return finish(f"Sin web propia que analizar: {label} preparado con IA en la ficha, para revisar y enviar.",
                  channel=channel, drafted=True)


def analyze_lead(queue, crm, lead_id: str, settings: dict, dry_run: bool = False, drafter=None) -> dict:
    """Análisis completo de una ficha concreta (cola de trabajos) e importación de la secuencia. Sin web
    propia no hay nada que analizar: prepara su primer mensaje por el canal descubierto y no cuenta como
    fallo (contact_without_website)."""
    card = queue.card(lead_id)
    if card is None:
        raise ValueError("Esa ficha no está evaluada.")
    if not has_website(card):
        return contact_without_website(crm, lead_id, card, dry_run, drafter)
    business = Business(**{**card["business"], "category_ids": tuple(card["business"].get("category_ids") or ())})
    review = card["review"]
    result = analyze_one(queue, lead_id, business, review, settings, dry_run, crm.review(lead_id),
                         crm.best_contact(lead_id), previous=card["analysis"])
    if not dry_run and result["status"] == "done":
        crm.sync_draft(lead_id, result["slug"])
    return result
