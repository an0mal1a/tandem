"""Llamadas a un modelo con salida JSON estructurada (y capturas opcionales).

Proveedores:
    claude-cli   Claude Code en modo no interactivo (`claude -p`). Usa tu sesión: sin clave de API.
                 Para mirar capturas solo puede leer esos archivos.
    codex-cli    Codex en modo no interactivo (`codex exec`). Usa tu sesión de Codex: sin clave de
                 API. Sandbox de solo lectura, sin hooks y con las capturas adjuntas.
    anthropic    API de Anthropic (la clave de la cuenta, en Ajustes › Inteligencia artificial).
    openai       API de OpenAI (ídem).

Se configura por papel, solo desde la plataforma (Ajustes, que escribe en config/): REVIEWER
(revisor IA, reviewer.model), ANALYSIS (análisis completo, autopilot.model), WRITER («Redactar con
IA» y «Sugerir respuesta», writer.model) y VISION (valoración visual, vision.model), cada uno como
«proveedor/modelo». Las variables PROSPECTING_<PAPEL>_* ya no se leen. Con el campo vacío, el valor
por defecto de ROLE_DEFAULTS (salvo VISION: vacío = sin valoración visual). El razonamiento de
codex-cli es el de DEFAULT_EFFORT (el del análisis, autopilot.effort).

claude-cli y codex-cli son de la cuenta principal (su sesión) y de las cuentas a las que ella se los
permite en Cuentas. La bandeja lo dice con TANDEM_ALLOW_CLI (1 o 0) en las variables de cada cuenta
(accounts.env), y con ellas lanza sus procesos. Una cuenta sin ese permiso, sin proveedor configurado,
usa la API cuya clave haya puesto (Anthropic antes que OpenAI).

`env` sustituye a las variables de entorno del proceso: la bandeja lo usa para llamar a la IA con
las claves de la cuenta que ha entrado. En un proceso lanzado por la bandeja, su entorno ya es el de
su cuenta.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import httpx

LOG = logging.getLogger("prospecting")

PROVIDERS = ("claude-cli", "codex-cli", "anthropic", "openai")
CLI_PROVIDERS = ("claude-cli", "codex-cli")
KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
# La sesión que hace lo mismo que cada API sin clave (solo en la cuenta principal).
SESSION_FOR = {"anthropic": "claude-cli", "openai": "codex-cli"}
DEFAULT_MODELS = {"claude-cli": "haiku", "anthropic": "claude-haiku-5-5"}
# Para redactar, sin modelo configurado, uno que escriba mejor que el de clasificar.
WRITER_MODELS = {"anthropic": "claude-sonnet-5-5"}
EFFORTS = ("minimal", "low", "medium", "high", "xhigh")
# Razonamiento por defecto con codex-cli: tareas cortas de clasificar o redactar.
DEFAULT_EFFORT = {"REVIEWER": "low", "VISION": "low", "WRITER": "medium"}
# Modelo de cada papel cuando su campo de Ajustes está vacío (cuenta principal, con las CLI permitidas).
# La valoración visual no tiene: vacío = sin valoración visual.
ROLE_DEFAULTS = {"REVIEWER": "codex-cli/gpt-6-luna", "ANALYSIS": "codex-cli/gpt-6-luna",
                 "WRITER": "claude-cli/sonnet"}
# Variables con las que antes se elegía el modelo. Ya no se leen: se avisa si siguen puestas.
LEGACY_ROLE_VARS = tuple(f"PROSPECTING_{role}_{part}" for role in ("REVIEWER", "WRITER", "VISION", "ANALYSIS")
                         for part in ("PROVIDER", "MODEL", "EFFORT"))
# Lo que nunca se pasa a `claude -p` ni a `codex exec`: con una clave de API facturarían por API en
# vez de usar tu sesión, y el resto (DataForSEO, los buzones, la clave de datos) son credenciales que el
# modelo no necesita.
SECRET_ENV = re.compile(r"(ANTHROPIC_API_KEY|OPENAI_API_KEY|DATAFORSEO_\w+|PROSPECTING_(SMTP|IMAP|MAIL)_\w+"
                        r"|TANDEM_(DATA_KEY|SECRET_KEY))\Z")
# El token de la suscripción de Claude Code (Ajustes de la cuenta principal): solo lo necesita claude-cli.
SESSION_TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"


class LLMError(RuntimeError):
    pass


CLI_OFF_MESSAGE = ("Tu cuenta no puede usar claude-cli ni codex-cli (los permite la cuenta principal, en Cuentas): "
                   "usa anthropic/<modelo> u openai/<modelo>.")


def cli_allowed(env: Mapping[str, str] | None = None) -> bool:
    """Si la cuenta de `env` (por defecto, la del proceso) puede usar claude-cli y codex-cli. Sin la marca
    (la terminal de la cuenta principal), sí."""
    env = os.environ if env is None else env
    return env.get("TANDEM_ALLOW_CLI", "").strip().lower() not in ("0", "false", "no", "off")


def cli_env(provider: str, account: Mapping[str, str] | None = None) -> dict[str, str]:
    """Entorno de `claude -p` o `codex exec`: el del proceso sin credenciales (SECRET_ENV) y, solo para
    claude-cli, el token de Claude Code de la cuenta (`account`, si lo trae) o el del proceso."""
    env = {key: value for key, value in os.environ.items() if not SECRET_ENV.fullmatch(key)}
    token = (account or {}).get(SESSION_TOKEN, "")
    if token:
        env[SESSION_TOKEN] = token
    if provider != "claude-cli":
        env.pop(SESSION_TOKEN, None)
    return env


def allowed_providers(providers: tuple = PROVIDERS, env: Mapping[str, str] | None = None) -> tuple:
    return providers if cli_allowed(env) else tuple(p for p in providers if p not in CLI_PROVIDERS)


def api_provider(env: Mapping[str, str] | None = None) -> str:
    """La API cuya clave hay: anthropic antes que openai. Vacío si no hay ninguna."""
    env = os.environ if env is None else env
    return next((name for name in ("anthropic", "openai") if env.get(KEYS[name], "").strip()), "")


CLAUDE_ALIASES = ("haiku", "sonnet", "opus")  # nombres cortos de Claude Code: solo valen con claude-cli


def role_spec(role: str, configured: str = "", env: Mapping[str, str] | None = None) -> tuple[str, str]:
    """(«proveedor/modelo», de dónde sale) de un papel: lo de Ajustes o, vacío, su valor por defecto
    (solo donde se permiten las CLI: las demás cuentas usan la API de la clave que hayan puesto)."""
    configured = (configured or "").strip()
    if configured:
        return configured, "Ajustes"
    default = ROLE_DEFAULTS.get(role.upper(), "")
    if default and cli_allowed(env):
        return default, "valor por defecto de Tándem"
    return "", ""


def legacy_role_vars(env: Mapping[str, str] | None = None) -> list[str]:
    env = os.environ if env is None else env
    return [name for name in LEGACY_ROLE_VARS if env.get(name, "").strip()]


def infer_provider(model: str, default: str = "", env: Mapping[str, str] | None = None) -> str:
    """Proveedor de un modelo escrito sin él (p. ej. «gpt-6-luna» a secas).

    El nombre dice la familia (Claude o OpenAI/Codex). Dentro de ella manda el proveedor de la
    configuración del papel (`default`, «proveedor/modelo»); si no lo hay, la API si tiene clave y,
    si no, tu sesión (claude-cli o codex-cli) donde se permita. Así la cuenta principal nunca necesita
    una clave de API por haber escrito solo el modelo."""
    env = os.environ if env is None else env
    name = (model or "").strip().lower()
    claude = name.startswith(("claude",) + CLAUDE_ALIASES)
    cli, api = ("claude-cli", "anthropic") if claude else ("codex-cli", "openai")
    configured = parse_spec(default)[0]
    allowed = cli_allowed(env)
    if configured == api or (configured == cli and allowed):
        return configured
    if allowed and (name in CLAUDE_ALIASES or not env.get(KEYS[api], "").strip()):
        return cli
    return api


def keyless_session(provider: str, env: Mapping[str, str] | None = None) -> str:
    """Si `provider` es una API sin su clave y la cuenta puede usar las CLI, la sesión equivalente
    (openai -> codex-cli, anthropic -> claude-cli). Vacío si no aplica: una cuenta sin las CLI siempre
    necesita su clave."""
    env = os.environ if env is None else env
    if provider not in KEYS or env.get(KEYS[provider], "").strip() or not cli_allowed(env):
        return ""
    return SESSION_FOR[provider]


def parse_spec(spec: str) -> tuple[str, str]:
    """«codex-cli/gpt-6-luna» -> (codex-cli, gpt-6-luna). Un nombre suelto («haiku») es claude-cli."""
    spec = (spec or "").strip()
    if not spec:
        return "", ""
    provider, sep, model = spec.partition("/")
    provider = provider.strip().lower()
    if provider in PROVIDERS:
        return provider, model.strip()
    return "claude-cli", spec


@dataclass
class Answer:
    data: dict
    model: str
    cost_usd: float | None = None


@dataclass
class LLM:
    provider: str
    model: str
    key: str = ""
    timeout: int = 120
    effort: str = ""
    # Variables de la cuenta (las que pasa la bandeja): si puede usar las CLI y su token de Claude Code.
    account: Mapping[str, str] | None = field(default=None, repr=False)

    @property
    def label(self) -> str:
        return f"{self.provider}/{self.model or 'predeterminado'}"

    @classmethod
    def from_env(cls, role: str = "REVIEWER", cli_model: str = "", default: str = "",
                 env: Mapping[str, str] | None = None) -> LLM:
        """Proveedor y modelo del papel: `default` («proveedor/modelo» de Ajustes) o, vacío, el valor
        por defecto del papel (ROLE_DEFAULTS). `env` solo aporta las claves de API de la cuenta."""
        env = os.environ if env is None else env
        role = role.upper()
        provider, model = parse_spec(role_spec(role, default, env)[0])
        return cls.build(role, provider, model, cli_model, env)

    @classmethod
    def build(cls, role: str, provider: str, model: str, cli_model: str = "",
              env: Mapping[str, str] | None = None) -> LLM:
        account = env  # None: el proceso ya es el de su cuenta
        env = os.environ if env is None else env
        role = role.upper()
        provider = (provider or "").strip().lower()
        if not provider:
            # Sin proveedor: tu sesión de Claude Code o, sin las CLI, la API que tenga clave.
            provider = "claude-cli" if cli_allowed(env) else api_provider(env)
            if not provider:
                raise LLMError("Sin modelo de IA: pon tu clave de Anthropic u OpenAI en Ajustes › Inteligencia "
                               "artificial.")
        if provider not in PROVIDERS:
            raise LLMError(f"Proveedor «{provider}» desconocido: usa {', '.join(allowed_providers(env=env))}.")
        if provider in CLI_PROVIDERS and not cli_allowed(env):
            raise LLMError(CLI_OFF_MESSAGE)
        if session := keyless_session(provider, env):
            # Con las CLI no hacen falta claves de API: sin la clave, tu sesión de la misma familia.
            LOG.warning("%s: %s sin su clave; uso %s (la sesión, sin clave). Cámbialo en Ajustes para no ver "
                        "este aviso.", role, provider, session)
            provider = session
        fallback = (WRITER_MODELS if role == "WRITER" else {}).get(provider) or DEFAULT_MODELS.get(provider, "")
        model = model or (cli_model if provider == "claude-cli" and cli_model else fallback)
        if not model and provider != "codex-cli":
            raise LLMError(f"Falta el modelo para el proveedor {provider} (escríbelo como {provider}/<modelo>).")
        effort = DEFAULT_EFFORT.get(role, "")
        key = ""
        if provider in KEYS:
            key = env.get(KEYS[provider], "")
            if not key:
                raise LLMError(f"El proveedor {provider} necesita su clave: ponla en Ajustes › Inteligencia "
                               "artificial.")
        return cls(provider, model, key, effort=effort if provider == "codex-cli" else "", account=account)

    def json(self, prompt: str, schema: dict, images: list[Path] | tuple = (), system: str = "") -> Answer:
        images = [Path(p) for p in images if Path(p).is_file()]
        if self.provider in CLI_PROVIDERS and not cli_allowed(self.account):
            raise LLMError(CLI_OFF_MESSAGE)
        if self.provider == "claude-cli":
            return self._cli(prompt, schema, images, system)
        if self.provider == "codex-cli":
            return self._codex(prompt, schema, images, system)
        if self.provider == "anthropic":
            return self._anthropic(prompt, schema, images, system)
        return self._openai(prompt, schema, images, system)

    # --- Claude Code -------------------------------------------------------------------

    def _cli(self, prompt: str, schema: dict, images: list[Path], system: str) -> Answer:
        binary = shutil.which("claude")
        if not binary:
            raise LLMError("No se encuentra el ejecutable claude. Instala Claude Code o configura una API.")
        cmd = [binary, "-p", "--model", self.model, "--output-format", "json", "--no-session-persistence",
               "--strict-mcp-config", "--setting-sources", "", "--json-schema", json.dumps(schema),
               "--permission-mode", "dontAsk"]
        if system:
            cmd += ["--append-system-prompt", system]
        if images:
            cmd += ["--tools", "Read", "--allowedTools", ",".join(f"Read({p.resolve()})" for p in images)]
            prompt += "\n\nCapturas (ábrelas con Read antes de responder):\n" + "\n".join(
                f"- {p.resolve()}" for p in images)
        else:
            cmd += ["--tools", ""]
        env = cli_env("claude-cli", self.account)
        cwd = images[0].parent if images else Path.home()
        try:
            done = subprocess.run(cmd, input=prompt, capture_output=True, text=True, env=env, cwd=cwd,
                                  timeout=self.timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise LLMError(f"Claude Code no respondió en {self.timeout} s.") from exc
        try:
            output = json.loads(done.stdout or "{}")
        except ValueError as exc:
            raise LLMError((done.stderr or done.stdout or "Salida no válida de claude -p")[-400:]) from exc
        data = output.get("structured_output")
        if output.get("is_error") or not isinstance(data, dict):
            raise LLMError(str(output.get("result") or output.get("subtype") or "Sin respuesta estructurada")[:400])
        return Answer(data, self.label, output.get("total_cost_usd"))

    # --- Codex -------------------------------------------------------------------------

    def _codex(self, prompt: str, schema: dict, images: list[Path], system: str) -> Answer:
        binary = shutil.which("codex")
        if not binary:
            raise LLMError("No se encuentra el ejecutable codex. Instala Codex o elige otro proveedor.")
        env = cli_env("codex-cli", self.account)
        text = (system + "\n\n" if system else "") + prompt
        if images:
            text += "\n\nImágenes adjuntas, en este orden: " + ", ".join(p.stem for p in images) + "."
        text += "\n\nNo ejecutes comandos ni leas archivos: responde solo con el JSON del esquema."
        with tempfile.TemporaryDirectory(prefix="prospecting-codex-") as tmp:
            folder = Path(tmp)
            (folder / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
            answer = folder / "answer.json"
            # Sin hooks (los tuyos de usuario no pintan nada aquí), sandbox de solo lectura, sin sesión
            # guardada y en una carpeta vacía. Las imágenes van al final: -i acepta varias seguidas y el
            # prompt entra por stdin.
            cmd = [binary, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
                   "--disable", "hooks", "--color", "never", "-C", str(folder),
                   "--output-schema", str(folder / "schema.json"), "-o", str(answer)]
            if self.model:
                cmd += ["--model", self.model]
            if self.effort:
                cmd += ["-c", f'model_reasoning_effort="{self.effort}"']
            if images:
                cmd += ["--image", *[str(p.resolve()) for p in images]]
            try:
                done = subprocess.run(cmd, input=text, capture_output=True, text=True, env=env, cwd=folder,
                                      timeout=self.timeout, check=False)
            except subprocess.TimeoutExpired as exc:
                raise LLMError(f"Codex no respondió en {self.timeout} s.") from exc
            raw = answer.read_text(encoding="utf-8").strip() if answer.is_file() else ""
            if done.returncode or not raw:
                raise LLMError(("Codex: " + (done.stderr or done.stdout or "sin respuesta").strip())[-400:])
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise LLMError("Codex devolvió un JSON no válido.") from exc
        if not isinstance(data, dict):
            raise LLMError("Codex no devolvió un objeto JSON.")
        return Answer(data, self.label)

    # --- APIs --------------------------------------------------------------------------

    @staticmethod
    def _b64(path: Path) -> str:
        return base64.b64encode(path.read_bytes()).decode("ascii")

    def _anthropic(self, prompt: str, schema: dict, images: list[Path], system: str) -> Answer:
        content = []
        for path in images:
            content.append({"type": "text", "text": path.stem})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                         "data": self._b64(path)}})
        content.append({"type": "text", "text": prompt + "\n\nResponde con la herramienta answer."})
        body = {"model": self.model, "max_tokens": 1500,
                "tools": [{"name": "answer", "description": "Respuesta estructurada", "input_schema": schema}],
                "tool_choice": {"type": "tool", "name": "answer"},
                "messages": [{"role": "user", "content": content}]}
        if system:
            body["system"] = system
        try:
            response = httpx.post("https://api.anthropic.com/v1/messages", timeout=self.timeout, json=body,
                                  headers={"x-api-key": self.key, "anthropic-version": "2023-06-01"})
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Anthropic: {exc}") from exc
        data = next((item.get("input") for item in response.json().get("content", [])
                     if item.get("type") == "tool_use"), None)
        if not isinstance(data, dict):
            raise LLMError("Anthropic no devolvió la respuesta estructurada.")
        return Answer(data, self.label)

    def _openai(self, prompt: str, schema: dict, images: list[Path], system: str) -> Answer:
        content = []
        for path in images:
            content.append({"type": "text", "text": path.stem})
            content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{self._b64(path)}"}})
        content.append({"type": "text", "text": prompt + "\n\nResponde solo con el JSON del esquema."})
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
        try:
            response = httpx.post("https://api.openai.com/v1/chat/completions", timeout=self.timeout,
                                  headers={"Authorization": f"Bearer {self.key}"}, json={
                                      "model": self.model, "max_completion_tokens": 6000, "messages": messages,
                                      "response_format": {"type": "json_schema", "json_schema": {
                                          "name": "answer", "strict": True, "schema": schema}}})
            response.raise_for_status()
            message = response.json()["choices"][0]["message"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"OpenAI: {exc}") from exc
        if message.get("refusal") or not message.get("content"):
            raise LLMError("OpenAI no devolvió una respuesta.")
        try:
            return Answer(json.loads(message["content"]), self.label)
        except ValueError as exc:
            raise LLMError("OpenAI devolvió un JSON no válido.") from exc
