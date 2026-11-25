---
description: Estado del pipeline y seguimientos pendientes
argument-hint: [estado: new, triaged, contacted...]
---

Muestra el estado del pipeline: $ARGUMENTS

1. Ejecuta `uv run python tools/pipeline.py list` (con `--status <estado>` si te he pasado uno).
2. Ejecuta `uv run python tools/pipeline.py due` para ver los seguimientos vencidos
   (contactados hace 7 días o más sin respuesta).
3. Resume en una tabla por estado y dime las 3 acciones más útiles ahora mismo (por ejemplo:
   seguimientos vencidos, borradores sin enviar, prospectos con potencial alto sin analizar a
   fondo).
