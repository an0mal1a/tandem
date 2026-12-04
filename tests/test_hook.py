import json
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).parent.parent / ".claude" / "hooks" / "block_active_scanning.py"


def run_hook(command, tool="Bash"):
    payload = json.dumps({"tool_name": tool, "tool_input": {"command": command}})
    return subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True)


def test_blocks_scanners():
    for cmd in ["nmap -sV ejemplo.com", "sudo sqlmap -u http://x", "ls && ffuf -u http://x/FUZZ",
                "echo hi | nc 1.2.3.4 80", "FOO=1 nikto -h x", "/usr/bin/nmap x"]:
        r = run_hook(cmd)
        assert r.returncode == 2, cmd
        assert "BLOQUEADO" in r.stderr


def test_blocks_post_and_data():
    for cmd in ["curl -X POST https://x.com/login", "curl --request=PUT https://x", "curl -d a=b https://x",
                "curl --data-raw '{}' https://x", "wget --post-data=a=b https://x", "curl -F f=@a https://x"]:
        assert run_hook(cmd).returncode == 2, cmd


def test_allows_passive_commands():
    for cmd in ["curl -sI https://example.com", "curl -s https://example.com/robots.txt",
                "uv run python tools/fetch.py ejemplo-com", "ls -la prospects", "grep -r nmap docs/",
                "python3 -c \"print('nmap')\"", "curl -X GET https://example.com"]:
        assert run_hook(cmd).returncode == 0, cmd


def test_ignores_other_tools_and_bad_input():
    assert run_hook("nmap x", tool="Read").returncode == 0
    r = subprocess.run([sys.executable, str(HOOK)], input="no es json", capture_output=True, text=True)
    assert r.returncode == 0


def test_env_file_is_never_read_from_the_shell():
    for command in ("cat .env", "head -5 ../.env", "grep -oE '^[A-Z_]+=' .env", "cp .env /tmp/x",
                    "sed -n 1p /mnt/repo/.env", "cat .env.local"):
        result = run_hook(command)
        assert result.returncode == 2 and "credenciales" in result.stderr, command
    for command in ("uv run --env-file .env python tools/prospecting_bot.py review",
                    "uv run --env-file=.env python tools/x.py", "cat .env.example", "ls .envrc",
                    "uv run python tools/fetch.py slug"):
        assert run_hook(command).returncode == 0, command


def test_claude_and_codex_sessions_are_never_read():
    for command in ("cat /root/.claude/.credentials.json", "cp ~/.claude.json /tmp/x", "cat /root/.codex/auth.json",
                    "cd /root/.codex", "echo $CLAUDE_CODE_OAUTH_TOKEN", "grep -r token /root/.claude/.claude.json"):
        if command == "cd /root/.codex":
            assert run_hook(command).returncode == 0  # entrar no lee nada
            continue
        result = run_hook(command)
        assert result.returncode == 2 and "sesiones" in result.stderr, command
    for command in ("cat /app/.claude/skills/triage/SKILL.md", "ls .codex/rules", "uv run python tools/fetch.py slug"):
        assert run_hook(command).returncode == 0, command
