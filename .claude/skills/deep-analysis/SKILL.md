---
name: deep-analysis
description: Fase 2 del análisis (cuesta API). Úsala solo si el potencial es medio o alto, o si piden --deep. Obtiene datos de SEO con claude-seo/DataForSEO en España y español y calcula la dificultad SEO.
---

# Análisis profundo (fase 2)

Prerrequisito: fase 1 hecha (`derived/triage.json` y `analysis.md` preliminar). Si el potencial
es `bajo` y no hay `--deep`, no ejecutes esta skill.

## Antes de gastar nada

0. **¿Ya hay datos?** Si `raw/seo/fetch_log.json` existe, el bot ya ha pedido los datos de
   DataForSEO antes del análisis (`tools/seo_data.py`, cuando el análisis va con Codex): las
   keywords con su motivo, la dificultad y el volumen, la SERP de cada keyword y los backlinks del
   dominio y de 1-2 competidores, con los topes de `deep_analysis`. Usa esos archivos y no hagas
   llamadas; lo que figure en `errors` va a Limitaciones. Si no tienes claude-seo, sáltate el
   paso 1 de Pasos y anótalo.
1. Lee `deep_analysis` y `dataforseo` en `config/scoring.yaml` y `playbooks/claude-seo-integration.md`.
2. Define como máximo `max_target_keywords` palabras clave objetivo: servicio + ciudad/zona
   (por ejemplo "fisioterapeuta ibiza", "dentista santa eulària") y, si el negocio es
   turístico, su equivalente en inglés. Justifica cada una en una línea.
3. Calcula cuántas llamadas harías y comprueba el coste con el comando de costes de claude-seo
   antes de cada tipo de llamada. Si superas `max_dataforseo_calls_per_prospect` o
   `max_cost_eur_per_prospect`, para y consulta al usuario.

## Pasos

1. **Revisión on-page local de claude-seo** (no gasta API): `/seo page <url>` sobre la home y
   una página clave. Guarda la salida en `raw/seo/page-home.md`. Solo con `--deep`: `/seo audit`.
2. **Datos de DataForSEO** vía claude-seo, **siempre con `location_code` y `language_code` de
   `scoring.yaml`** (nunca los defaults de EE. UU./inglés):
   - dificultad y volumen de las keywords objetivo,
   - SERP real de cada keyword (quién rankea: webs locales, directorios, OTAs),
   - backlinks del dominio y de 1-2 competidores directos.
   Guarda cada salida tal cual en `raw/seo/` (nombres en `playbooks/claude-seo-integration.md`).
3. **SEO local**: si claude-seo ofrece comandos para ficha de Google/maps, úsalos y guarda la
   salida en `raw/seo/local.md`. Si no existen en tu versión, di que no hay datos.
4. **Dificultad SEO**: aplica la rúbrica de `playbooks/seo-difficulty.md` (6 factores, 0-12) y
   escribe la sección 5 de `analysis.md` citando los archivos de `raw/seo/`.
5. **Oportunidades**: reordena la sección 6b con lo aprendido (máximo 5, por impacto/esfuerzo). La sección 6 (¿web nueva?) ya viene de `redesign-audit`: no la rehagas, solo añade si el SEO cambia el veredicto.
6. **Registrar**:
   `uv run python tools/pipeline.py set <slug> status=deep_done seo_difficulty=<baja|media|alta>`

## Reglas

- Cada cifra de SEO debe tener su archivo en `raw/seo/`. Sin archivo, no hay cifra.
- Si una llamada falla o no devuelve datos, apúntalo en Limitaciones. No rellenes.
- Si la dificultad es `alta`, di si compensa o si conviene ofrecer otra cosa.
