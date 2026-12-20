# Codex CLI: la cuenta principal hace el revisor IA, la valoración visual, «Redactar con IA» y el
# análisis completo con codex-cli, sin clave de API: o con tu sesión de ChatGPT o, con un
# config.toml en CODEX_HOME, a través de un proxy como OpenCodex. Node solo hace falta para lanzarlo.
# Versión fija: para actualizar Codex, cambia CODEX_VERSION y solo se rehacen sus capas.
FROM node:22-bookworm-slim AS codex
ARG CODEX_VERSION=0.172.0
RUN --mount=type=cache,target=/root/.npm npm install -g @openai/codex@${CODEX_VERSION}

# Claude Code para claude-cli («Redactar y sugerir respuestas» por defecto es claude-cli/sonnet). Usa tu
# suscripción: monta /root/.claude y entra una vez con `claude`, o pega el token de `claude setup-token`
# en la bandeja (Ajustes › Inteligencia artificial, cuenta principal). Versión fija y etapa aparte: a la imagen solo pasa el binario nativo, que va
# solo (npm lo deja duplicado). El postinstall que lo pone en bin/claude.exe no siempre se ejecuta con
# npm install: se lanza a mano y se comprueba que arranca.
FROM node:22-bookworm-slim AS claude
ARG CLAUDE_CODE_VERSION=2.1.336
RUN --mount=type=cache,target=/root/.npm npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} \
    && node /usr/local/lib/node_modules/@anthropic-ai/claude-code/install.cjs \
    && /usr/local/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe --version

FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    TANDEM_HOST=0.0.0.0 \
    CODEX_HOME=/root/.codex \
    GIT_DISCOVERY_ACROSS_FILESYSTEM=1

# libatomic1: el Node que trae Playwright la necesita para arrancar (antes de instalar --with-deps).
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    git curl ca-certificates libatomic1 tzdata \
    && rm -rf /var/lib/apt/lists/*
# uv con versión fija: con «latest», cada versión nueva de uv rehacía Chromium y todo lo de debajo.
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv

# Lo pesado (paquetes y Chromium, ~1,5 GB) solo se rehace si cambian pyproject.toml o uv.lock, y aun
# así los paquetes salen de la caché de uv.
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --extra render \
    && uv run --no-dev playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

# procps (ps): el `codex` interactivo de la terminal arranca un servidor en segundo plano y lo registra con
# ps; sin él falla al abrirse («failed to invoke ps»). `codex exec` (el del bot) no lo usa. Va aquí y no en
# el apt-get de arriba para no rehacer Chromium.
RUN apt-get update && apt-get install -y --no-install-recommends procps && rm -rf /var/lib/apt/lists/*

# Codex después de lo pesado: actualizarlo no obliga a volver a bajar Chromium.
COPY --from=codex /usr/local/bin/node /usr/local/bin/node
COPY --from=codex /usr/local/lib/node_modules /usr/local/lib/node_modules
COPY --from=claude /usr/local/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe /usr/local/bin/claude
RUN ln -s ../lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex \
    && ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm

# El sandbox de Codex (bubblewrap) no puede crear espacios de nombres en un contenedor normal, y abrírselos
# debilitaría el contenedor entero. Codex corre sin sandbox propio: el contenedor hace de sandbox, el hook
# y las reglas siguen bloqueando lo activo, y si un análisis toca esos archivos se restauran al terminar.
# (Aquí y no arriba: cambiar un ENV de arriba obliga a rehacer todas las capas pesadas.)
# CLAUDE_CONFIG_DIR: Claude Code guarda ahí también .claude.json (que si no va a /root, fuera de la carpeta),
# así que con montar /root/.claude como volumen la sesión sobrevive a los despliegues.
ENV TANDEM_CODEX_SANDBOX=container CLAUDE_CONFIG_DIR=/root/.claude

COPY . .
# config/ suele ser un volumen (Ajustes escribe ahí) y tapa el de la imagen: los archivos nuevos del repo
# no llegarían. Se guarda una copia fuera y, al arrancar, se pasan a config/ los que falten (sin pisar nada).
RUN cp -a /app/config /opt/tandem-config
ENV TANDEM_CONFIG_BASE=/opt/tandem-config
# El hook de observación pasiva (.codex/hooks.json) busca la raíz con git rev-parse, y .git no entra
# en la imagen: un repo vacío basta para que la encuentre. prospects/ y pipeline/ son volúmenes (otro
# sistema de archivos), así que git tiene que poder cruzar ese límite (GIT_DISCOVERY_ACROSS_FILESYSTEM).
RUN git init -q /app

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD curl -fs http://127.0.0.1:8765/healthz || exit 1
# Certificados propios (p. ej. la CA local de Caddy del proxy de OpenCodex): los .crt montados en
# /usr/local/share/ca-certificates se añaden al almacén del sistema al arrancar, y Codex se fía de él.
ENTRYPOINT ["sh", "-c", "update-ca-certificates >/dev/null 2>&1 || true; exec \"$@\"", "--"]
CMD ["uv", "run", "--no-dev", "python", "tools/prospecting_bot.py", "serve"]
