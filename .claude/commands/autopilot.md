---
description: Lanza un lote del piloto automático (descubrir, escanear, puntuar, revisor IA y análisis de lo aprobado) y resume lo que merece la pena
argument-hint: [--sector <clave>] [--limit N] [--max-api-calls N] [--no-review] [--no-analyze]
---

Lanza un lote del piloto automático con estos argumentos: $ARGUMENTS

1. Si no existe `.env`, para y dime que copie `.env.example` y rellene las credenciales de
   DataForSEO. No leas `.env`.
2. Comprueba las categorías (es gratis):
   `uv run --env-file .env python tools/prospecting_bot.py categories --check`.
   Si alguna no existe, enséñame las parecidas que sugiere y pregunta antes de seguir.
3. Lanza el lote:
   `uv run --env-file .env --extra render python tools/prospecting_bot.py run $ARGUMENTS`.
   Respeta los topes de peticiones; no los subas sin preguntar.
4. Resume en pocas líneas: peticiones y coste de DataForSEO, webs escaneadas, fichas fuera de
   perfil, cuántas pasaron al revisor IA y qué decidió (analizar, descartar, dudoso), y los
   análisis completos (listos o fallidos).
5. Para los analizados, una línea por negocio: puntuación, gancho del revisor, potencial y si
   hay secuencia lista en «Para enviar». Para los dudosos, una línea con el motivo.
6. Recuerda que nada se ha enviado: se envía desde la bandeja con
   `uv run --env-file .env python tools/prospecting_bot.py serve` (http://127.0.0.1:8765).
