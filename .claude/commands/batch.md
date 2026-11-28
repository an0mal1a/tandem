---
description: Procesa varias empresas desde un CSV (name,url,gbp,notes) y devuelve una tabla resumen
argument-hint: <ruta al csv, p. ej. inbox/urls.csv>
---

Procesa en lote el archivo: $ARGUMENTS

1. Lee el CSV (columnas `name,url,gbp,notes`; basta con `name` o `url`). Cuenta las filas.
2. Si hay más de 15 filas, pregúntame antes de seguir (coste y tiempo).
3. Crea cada prospecto con `uv run python tools/new_prospect.py`.
4. Lanza el agente `prospect-analyst` para cada prospecto, **como máximo 3 en paralelo**. Cada
   uno hace fase 1 y, si procede, fase 2, y devuelve slug, potencial, dificultad y ruta del
   análisis. Respetan el presupuesto por prospecto de `config/scoring.yaml`.
5. Cuando terminen, lanza `evidence-reviewer` sobre los que hayan llegado a `medio` o `alto`.
6. Para los de potencial `medio` o `alto` sin hallazgos de seguridad pendientes, lanza
   `outreach-writer` (email de venta en lenguaje de cliente; que pase `tools/lint_email.py`).
7. Termina con `uv run python tools/pipeline.py list` y una tabla: empresa, potencial,
   web nueva (nueva/mejorar/mantener y puntuación), dificultad SEO, oportunidad principal, hallazgos de seguridad (sí/no) y siguiente paso.

Si una fila falla, anótalo en la tabla y sigue con las demás. Nunca envíes nada.
