# Integración con claude-seo

claude-seo es una skill de Claude Code (instalada en `~/.claude/skills/`) con subagentes y
una extensión de DataForSEO. Este repo no la duplica: la llama desde la fase 2
(`deep-analysis`) y guarda los resultados como evidencia.

Repositorio: https://github.com/AgriciDaniel/claude-seo

## Estado de verificación

- Confirmados en su documentación: `/seo audit <url>`, `/seo page <url>`, `/seo schema <url>`,
  `/seo plan`, `/seo sitemap generate` y la familia `/seo dataforseo <subcomando>` (palabras
  clave, volumen, dificultad, SERP, backlinks, tendencias).
- No verificados: nombres exactos de los comandos de SEO local, maps y GEO. Ejecuta `/seo`
  para ver la lista real en tu versión y actualiza la tabla de abajo.
- Los defaults de las llamadas DataForSEO son EE. UU. e inglés: hay que pasar siempre
  `location_code` y `language_code` de `config/scoring.yaml`.

## Mapa de la fase 2

| Necesito | Comando (ajusta a tu versión) | Guardar en |
|----------|-------------------------------|------------|
| Revisión on-page de la home y una página clave | `/seo page <url>` | `raw/seo/page-home.md` |
| Auditoría completa (solo con `--deep`) | `/seo audit <url>` | `raw/seo/audit.md` |
| Dificultad de keywords objetivo | `/seo dataforseo difficulty ...` | `raw/seo/keyword-difficulty.json` |
| SERP real de cada keyword | `/seo dataforseo serp ...` | `raw/seo/serp-<keyword>.json` |
| Backlinks del dominio y de competidores | `/seo dataforseo backlinks ...` | `raw/seo/backlinks-<dominio>.json` |
| SEO local / ficha de Google | [comando de claude-seo, si existe] | `raw/seo/local.md` |

## Con Codex: datos pedidos por el bot

Codex no tiene claude-seo ni el MCP de DataForSEO. Cuando el análisis completo va con Codex, el
bot pide antes las mismas llamadas de la tabla (salvo `/seo page`, `/seo audit` y el SEO local)
con `tools/seo_data.py` y las deja en `raw/seo/` con estos nombres, más `fetch_log.json`: qué
keywords y por qué (las elige el modelo del Revisor IA; si falla, categoría + zona), qué se pidió,
lo que costó y lo que falló. Siempre con `location_code` y `language_code` de `scoring.yaml`, y
con los topes de `deep_analysis`. Para apagarlo: `deep_analysis.prefetch_with_codex: false`.

## Reglas de uso

1. Antes de cada llamada de pago, comprueba el coste con el comando de costes de claude-seo
   (según su documentación, `claude-seo run dataforseo_costs.py check <endpoint> [--count N]`)
   y respeta el presupuesto de `deep_analysis`.
2. Guarda cada salida tal cual en `raw/seo/`, sin reinterpretarla. Las conclusiones van en
   `analysis.md` citando esos archivos con `[V: raw/seo/... "cita"]`.
3. Si una llamada falla o no hay datos, apúntalo en el apartado de limitaciones. No rellenes.
4. Máximo `max_target_keywords` palabras clave por prospecto: servicio + ciudad (y su variante
   en inglés si el negocio es turístico).
