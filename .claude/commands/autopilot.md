---
description: Lanza un lote del piloto automático (descubrir, escanear, puntuar, revisor IA y análisis de lo aprobado) y resume lo que merece la pena
argument-hint: [--sector <clave>] [--limit N] [--max-api-calls N] [--no-review] [--no-analyze]
---

Lanza un lote del piloto automático con estos argumentos: $ARGUMENTS

1. Las claves (DataForSEO, IA) y el correo son los de la cuenta principal en la bandeja
   (Ajustes › Conexiones): el bot los coge de ahí solo. Si avisa de que falta algo (no hay cuenta
   principal, o faltan el usuario y la contraseña de DataForSEO), para y dime qué poner y dónde.
   No leas `.env` ni las sesiones de Claude Code o Codex.
2. Comprueba las categorías (es gratis):
   `uv run python tools/prospecting_bot.py categories --check`.
   Si alguna no existe, enséñame las parecidas que sugiere y pregunta antes de seguir.
3. Lanza el lote:
   `uv run --extra render python tools/prospecting_bot.py run $ARGUMENTS`.
   Respeta los topes de peticiones; no los subas sin preguntar.
4. Resume en pocas líneas: peticiones y coste de DataForSEO, webs escaneadas, fichas fuera de
   perfil, cuántas pasaron al revisor IA y qué decidió (analizar, descartar, dudoso), y los
   análisis completos (listos o fallidos).
5. Para los analizados, una línea por negocio: puntuación, gancho del revisor, potencial y si
   hay secuencia lista en «Para enviar». Para los dudosos, una línea con el motivo.
6. Recuerda que nada se ha enviado: se envía desde la bandeja con
   `uv run python tools/prospecting_bot.py serve` (http://127.0.0.1:8765).
