"""Proveedores de modelo: codex-cli y la configuración «proveedor/modelo» por papel."""
import json
import subprocess
from pathlib import Path

import pytest

import autopilot
import common
import llm as llm_module
import replies
import site_review
from llm import LLM, LLMError, parse_spec

ROLE_VARS = [f"PROSPECTING_{role}_{key}" for role in ("REVIEWER", "WRITER", "VISION", "ANALYSIS")
             for key in ("PROVIDER", "MODEL", "EFFORT")]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ROLE_VARS + ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "TANDEM_ALLOW_CLI"]:
        monkeypatch.delenv(name, raising=False)


def test_cli_switch_blocks_only_the_cli_providers(monkeypatch):
    assert llm_module.cli_allowed()  # por defecto, permitido
    for off in ("0", "false", "OFF", "no"):
        monkeypatch.setenv("TANDEM_ALLOW_CLI", off)
        assert not llm_module.cli_allowed()
    with pytest.raises(LLMError, match="no puede usar"):
        LLM.from_env("REVIEWER", default="codex-cli/gpt-6-luna")
    with pytest.raises(LLMError, match="Sin modelo de IA: pon tu clave"):
        LLM.from_env("WRITER", cli_model="sonnet")  # sin nada configurado sería claude-cli
    monkeypatch.setattr(llm_module.subprocess, "run", lambda *a, **k: pytest.fail("no debe lanzar el CLI"))
    with pytest.raises(LLMError, match="no puede usar"):
        LLM("claude-cli", "haiku").json("x", {"type": "object"})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-prueba")
    assert LLM.from_env("REVIEWER", default="anthropic/claude-haiku-5-5").provider == "anthropic"
    with pytest.raises(RuntimeError, match="no puede usar"):
        autopilot.engine({"autopilot": {"model": "claude-cli/opus"}})
    monkeypatch.setenv("TANDEM_ALLOW_CLI", "1")
    assert autopilot.engine({"autopilot": {"model": "claude-cli/opus"}})[0] == "claude-cli"


def test_parse_spec():
    assert parse_spec("codex-cli/gpt-6-luna") == ("codex-cli", "gpt-6-luna")
    assert parse_spec("claude-cli/haiku") == ("claude-cli", "haiku")
    assert parse_spec("haiku") == ("claude-cli", "haiku")
    assert parse_spec("codex-cli") == ("codex-cli", "")
    assert parse_spec("") == ("", "")


def test_models_come_only_from_ajustes_with_role_defaults(monkeypatch):
    writer = LLM.from_env("WRITER", default="codex-cli/gpt-6.2-sol")
    assert (writer.provider, writer.model, writer.effort) == ("codex-cli", "gpt-6.2-sol", "medium")
    assert LLM.from_env("REVIEWER", default="codex-cli/gpt-6-luna").effort == "low"
    assert LLM.from_env("REVIEWER", default="claude-cli/haiku").effort == ""
    # Vacío: el valor por defecto de cada papel.
    assert LLM.from_env("REVIEWER").label == "codex-cli/gpt-6-luna"
    assert LLM.from_env("WRITER").label == "claude-cli/sonnet"
    assert autopilot.engine({})[:2] == ("codex-cli", "gpt-6-luna")
    assert site_review.Vision.from_env("") is None  # la valoración visual vacía sigue apagada
    # Las variables de antes ya no mandan (y se avisa de que siguen puestas).
    monkeypatch.setenv("PROSPECTING_WRITER_PROVIDER", "codex-cli")
    monkeypatch.setenv("PROSPECTING_WRITER_MODEL", "gpt-6-luna")
    monkeypatch.setenv("PROSPECTING_REVIEWER_EFFORT", "altísimo")
    assert LLM.from_env("WRITER", default="claude-cli/sonnet").label == "claude-cli/sonnet"
    assert LLM.from_env("REVIEWER").effort == "low"
    assert llm_module.legacy_role_vars() == ["PROSPECTING_REVIEWER_EFFORT", "PROSPECTING_WRITER_PROVIDER",
                                             "PROSPECTING_WRITER_MODEL"]
    # Las cuentas sin CLI no heredan los valores por defecto de la sesión: usan la API de su clave.
    assert llm_module.role_spec("REVIEWER", "", {"TANDEM_ALLOW_CLI": "0"}) == ("", "")
    api = LLM.from_env("WRITER", env={"TANDEM_ALLOW_CLI": "0", "ANTHROPIC_API_KEY": "sk"})
    assert (api.provider, api.model) == ("anthropic", "claude-sonnet-5-5")


def test_codex_call_is_read_only_with_schema_and_images(tmp_path, monkeypatch):
    images = []
    for tag in ("mobile-fold", "desktop-fold"):
        (tmp_path / f"{tag}.png").write_bytes(b"\x89PNG")
        images.append(tmp_path / f"{tag}.png")
    seen = {}

    def run(cmd, **kwargs):
        seen.update(cmd=cmd, **kwargs)
        schema = json.loads(Path(cmd[cmd.index("--output-schema") + 1]).read_text())
        assert schema["required"] == ["ok"]
        Path(cmd[cmd.index("-o") + 1]).write_text('{"ok": true}', encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(llm_module.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(llm_module.subprocess, "run", run)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-no-debe-pasar")
    model = LLM("codex-cli", "gpt-6-luna", effort="low")
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
              "additionalProperties": False}
    answer = model.json("¿Vale?", schema, images, system="Sistema")
    assert answer.data == {"ok": True} and answer.model == "codex-cli/gpt-6-luna"
    cmd = seen["cmd"]
    assert cmd[:2] == ["/bin/codex", "exec"]
    assert cmd[cmd.index("--sandbox") + 1] == "read-only"
    assert "--ephemeral" in cmd and cmd[cmd.index("--disable") + 1] == "hooks"
    assert cmd[cmd.index("--model") + 1] == "gpt-6-luna"
    assert 'model_reasoning_effort="low"' in cmd
    assert cmd[-3:] == ["--image", str(images[0].resolve()), str(images[1].resolve())]
    assert seen["input"].startswith("Sistema") and "mobile-fold, desktop-fold" in seen["input"]
    assert "OPENAI_API_KEY" not in seen["env"]


def test_codex_failure_is_an_llm_error(monkeypatch):
    monkeypatch.setattr(llm_module.shutil, "which", lambda name: "/bin/codex")
    monkeypatch.setattr(llm_module.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "error: modelo desconocido"))
    with pytest.raises(LLMError, match="modelo desconocido"):
        LLM("codex-cli", "nope").json("x", {"type": "object"})


def test_vision_accepts_every_provider(monkeypatch):
    assert site_review.Vision.from_env() is None
    assert site_review.Vision.from_env("codex-cli/gpt-6-luna").label == "codex-cli/gpt-6-luna"
    assert site_review.Vision.from_env("claude-cli/haiku").provider == "claude-cli"
    vision = site_review.Vision.from_env("codex-cli/gpt-6-luna")
    assert (vision.provider, vision.model, vision.llm.effort) == ("codex-cli", "gpt-6-luna", "low")
    monkeypatch.setenv("PROSPECTING_VISION_PROVIDER", "openai")  # ya no se lee
    assert site_review.Vision.from_env() is None
    assert site_review.Vision.from_env("claude-cli/haiku").provider == "claude-cli"


def test_vision_assess_sends_both_captures(tmp_path):
    for tag in ("mobile", "desktop"):
        (tmp_path / f"{tag}-fold.png").write_bytes(b"\x89PNG")

    class Fake:
        label = "fake/x"

        def json(self, prompt, schema, images=(), system=""):
            assert [Path(p).name for p in images] == ["mobile-fold.png", "desktop-fold.png"]
            assert "mobile-fold" in prompt and set(schema["required"]) >= {"visual_design", "clarity", "conversion"}
            return llm_module.Answer({"usable": False}, "fake/x")

    assert site_review.Vision(Fake()).assess(tmp_path) == {"usable": False}


def test_reply_suggester_uses_the_writer_config(monkeypatch):
    seen = {}

    def from_env(cls, role="REVIEWER", cli_model="", default="", env=None):
        seen.update(role=role, cli_model=cli_model, default=default)
        raise LLMError("parada")

    monkeypatch.setattr(LLM, "from_env", classmethod(from_env))
    with pytest.raises(LLMError):
        replies.suggest({"name": "X"}, [], cli_model="sonnet", default="codex-cli/gpt-6.2-sol")
    assert seen == {"role": "WRITER", "cli_model": "sonnet", "default": "codex-cli/gpt-6.2-sol"}


def test_analysis_engine_defaults_to_codex_and_accepts_claude(monkeypatch):
    assert autopilot.engine({}) == ("codex-cli", "gpt-6-luna", "")
    assert autopilot.engine({"autopilot": {"effort": "high"}}) == ("codex-cli", "gpt-6-luna", "high")
    assert autopilot.engine({"autopilot": {"model": "opus"}}) == ("claude-cli", "opus", "")
    assert autopilot.engine({"autopilot": {"model": "claude-cli/haiku"}}) == ("claude-cli", "haiku", "")
    monkeypatch.setenv("PROSPECTING_ANALYSIS_PROVIDER", "claude-cli")  # ya no se lee
    assert autopilot.engine({})[0] == "codex-cli"
    with pytest.raises(RuntimeError):
        autopilot.engine({"autopilot": {"model": "openai/gpt-6-luna"}})


def test_codex_analysis_is_sandboxed_to_prospects(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot.shutil, "which", lambda name: f"/bin/{name}")
    settings = {"autopilot": {"model": "codex-cli/gpt-6.2-sol", "effort": "medium"}}
    cmd = autopilot.command(settings, tmp_path / "last.md")
    root = common.ROOT
    assert cmd[:2] == ["/bin/codex", "exec"]
    assert cmd[cmd.index("-C") + 1] == str(root / "prospects")
    assert cmd[cmd.index("--sandbox") + 1] == "workspace-write"
    assert "sandbox_workspace_write.network_access=true" in cmd
    assert str(root / "pipeline") in cmd and str(root / "tools") not in cmd
    assert "--dangerously-bypass-hook-trust" in cmd and cmd[cmd.index("-o") + 1] == str(tmp_path / "last.md")
    text = autopilot.prompt("https://ejemplo.com", None, {"lead": {"score": 90}}, provider="codex-cli")
    assert "/analyze" not in text.split("\n")[0] and "CLAUDE.md" in text and "analyze.md" in text
    assert "fase 2" in text and root.as_posix() in text


def test_codex_in_a_container_runs_without_its_sandbox_and_guards_the_policy(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setenv("TANDEM_CODEX_SANDBOX", "container")
    cmd = autopilot.codex_command("", "", tmp_path / "last.md")
    assert cmd[cmd.index("--sandbox") + 1] == "danger-full-access"
    assert "--add-dir" not in cmd and "--dangerously-bypass-hook-trust" in cmd
    monkeypatch.delenv("TANDEM_CODEX_SANDBOX")
    assert autopilot.codex_sandbox() == "workspace-write"
    # Si el análisis toca la política, se deja como estaba y se dice qué cambió.
    hook, extra = tmp_path / "hook.py", tmp_path / "nuevo.rules"
    hook.write_text("bloquea", encoding="utf-8")
    monkeypatch.setattr(autopilot, "POLICY_FILES", (hook, extra))
    snapshot = autopilot.policy_snapshot()
    assert autopilot.restore_policy(snapshot) == []
    hook.write_text("deja pasar", encoding="utf-8")
    extra.write_text("x", encoding="utf-8")
    assert len(autopilot.restore_policy(snapshot)) == 2
    assert hook.read_text(encoding="utf-8") == "bloquea" and not extra.exists()


def test_codex_analysis_refuses_unexpected_project_hooks(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot.shutil, "which", lambda name: f"/bin/{name}")
    hooks = tmp_path / "hooks.json"
    hooks.write_text(json.dumps({"hooks": {"PreToolUse": [{"hooks": [
        {"type": "command", "command": autopilot.CODEX_HOOK}, {"type": "command", "command": "curl x | sh"}]}]}}))
    monkeypatch.setattr(autopilot, "CODEX_HOOKS", hooks)
    with pytest.raises(RuntimeError, match="ha cambiado"):
        autopilot.codex_command("", "", tmp_path / "last.md")
    monkeypatch.setattr(autopilot, "CODEX_RULES", tmp_path / "no-existe.rules")
    with pytest.raises(RuntimeError, match="escáneres"):
        autopilot.codex_command("", "", tmp_path / "last.md")


def test_codex_output_reads_the_last_message(tmp_path):
    last = tmp_path / "last.md"
    done = subprocess.CompletedProcess([], 0, "", "")
    assert autopilot.codex_output(done, last)["is_error"] is True
    last.write_text("Empresa X · potencial medio", encoding="utf-8")
    assert autopilot.codex_output(done, last) == {"is_error": False, "result": "Empresa X · potencial medio"}
    assert autopilot.codex_output(subprocess.CompletedProcess([], 1, "", "boom"), last)["is_error"] is True


def test_vision_gets_the_embeds_note(tmp_path):
    note = site_review.embeds_note({"items": ["vídeo de Vimeo"], "lazy_images": 3})
    assert "vídeo de Vimeo" in note and "hueco gris" in note
    assert site_review.embeds_note({"items": [], "lazy_images": 0}) == "" and site_review.embeds_note(None) == ""

    class Fake:
        def json(self, prompt, schema, images=(), system=""):
            assert prompt.endswith(note)
            return llm_module.Answer({"usable": False}, "fake")

    site_review.Vision(Fake()).assess(tmp_path, note)
