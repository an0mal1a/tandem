#!/usr/bin/env python3
"""Hook PreToolUse (Bash): bloquea herramientas de escaneo/ataque y peticiones que
envían datos a servidores ajenos. Este repo solo hace observación pasiva.

Recibe por stdin el JSON del hook. Sale con código 2 (y mensaje en stderr) para bloquear.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys

BLOCKED_PROGRAMS = {
    # escáneres de red y de vulnerabilidades
    "nmap", "masscan", "zmap", "rustscan", "nikto", "nuclei", "sslscan", "sslyze",
    "testssl.sh", "wpscan",
    # fuzzing y fuerza bruta
    "sqlmap", "ffuf", "gobuster", "dirb", "dirbuster", "feroxbuster", "wfuzz", "hydra",
    "medusa", "john", "hashcat",
    # proxys de ataque y frameworks de explotación
    "burpsuite", "zaproxy", "zap.sh", "zap-cli", "msfconsole", "msfvenom", "metasploit",
    # conexiones en bruto
    "nc", "ncat", "netcat", "telnet", "socat",
}

HTTP_CLIENTS = {"curl", "wget", "http", "https", "xh"}
# Banderas que envían datos o cambian el método HTTP
DATA_FLAGS = re.compile(
    r"^(-d|-F|-T|--data\S*|--form\S*|--json|--upload-file|--post-data\S*|--post-file\S*)(=.*)?$"
)
METHOD_FLAGS = re.compile(r"^(-X|--request)(=.*)?$", re.I)
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
WRAPPERS = {"sudo", "time", "nohup", "env", "xargs", "command", "exec", "nice", "timeout"}


def segments(command: str) -> list[str]:
    """Trocea el comando por ;, &&, ||, |, saltos de línea, $( ) y backticks."""
    return [s for s in re.split(r"[;&|\n`]+|\$\(|\)", command) if s.strip()]


def program_and_args(segment: str) -> tuple[str, list[str]]:
    try:
        tokens = shlex.split(segment)
    except ValueError:
        tokens = segment.split()
    # saltar asignaciones de entorno (VAR=valor) y envoltorios (sudo, time...)
    while tokens and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]) or tokens[0] in WRAPPERS):
        tokens = tokens[1:]
    if not tokens:
        return "", []
    return os.path.basename(tokens[0]), tokens[1:]


# .env puede guardar credenciales (DataForSEO, SMTP, IMAP, APIs) de antes de que todo se configurase en
# la bandeja. Ningún agente lo lee. Claude Code ya lo niega con Read(./.env), pero un `cat` desde la shell
# (o Codex, que lee archivos con la shell) se lo saltaría.
ENV_FILE = re.compile(r"(?<![\w.-])\.env(?:\.[\w-]+)?(?![\w.-])")
ENV_FILE_FLAG = re.compile(r"--env-file(?:=|\s+)\S+")
ENV_ALLOWED = {".env.example"}
# Las sesiones de Claude Code y de Codex (en el contenedor, volúmenes en /root/.claude y /root/.codex): con
# ellas se usa tu suscripción. El análisis lee webs ajenas y en el contenedor Codex corre sin sandbox: que
# ninguna orden las toque.
SESSION_FILE = re.compile(r"\.credentials\.json|\.claude\.json|(?<![\w.-])auth\.json|CLAUDE_CODE_OAUTH_TOKEN")


def touches_env(command: str) -> bool:
    cleaned = ENV_FILE_FLAG.sub(" ", command)
    return any(match.group(0) not in ENV_ALLOWED for match in ENV_FILE.finditer(cleaned))


def violation(command: str) -> str | None:
    if touches_env(command):
        return (".env tiene credenciales y ningún agente lo lee ni lo copia. Las claves y el correo se "
                "configuran en la bandeja (Ajustes › Conexiones); si falta un valor, pídeselo al usuario.")
    if SESSION_FILE.search(command):
        return "Las sesiones de Claude Code y de Codex son credenciales: ningún agente las lee ni las copia."
    for seg in segments(command):
        prog, args = program_and_args(seg)
        if not prog:
            continue
        if prog in BLOCKED_PROGRAMS:
            return f"'{prog}' es una herramienta de escaneo/ataque. Este repo solo hace observación pasiva."
        if prog in HTTP_CLIENTS:
            for i, arg in enumerate(args):
                if DATA_FLAGS.match(arg):
                    return f"Petición con envío de datos ({arg}) bloqueada: nunca se envían formularios ni datos a webs de prospectos."
                if METHOD_FLAGS.match(arg):
                    value = arg.split("=", 1)[1] if "=" in arg else (args[i + 1] if i + 1 < len(args) else "")
                    if value.upper() in UNSAFE_METHODS:
                        return f"Método HTTP {value.upper()} bloqueado: solo se permite GET/HEAD."
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    if payload.get("tool_name") != "Bash":
        return 0
    command = (payload.get("tool_input") or {}).get("command", "")
    reason = violation(command)
    if reason:
        print(
            f"BLOQUEADO por política del repo: {reason}\n"
            "Usa tools/fetch.py (solo GET pasivos). Si crees que es un falso positivo, "
            "díselo al usuario en vez de esquivar el bloqueo.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
