---
description: Redacta o rehace el borrador de email de un prospecto ya analizado
argument-hint: <slug> [instrucciones: más corto, otro enfoque, versión WhatsApp...]
---

Redacta el borrador de contacto para: $ARGUMENTS

1. Comprueba que existe `prospects/<slug>/analysis.md`. Si no existe, dímelo y propón
   `/analyze`.
2. Ejecuta `uv run python tools/check_evidence.py <slug>`. Si falla, corrige el análisis antes
   de escribir nada.
3. Si el potencial es `bajo`, dime que no recomiendas escribir y para, salvo que insista.
4. Lanza el agente `outreach-writer` con el slug y mis instrucciones adicionales.
5. Muéstrame el borrador completo (asuntos y cuerpo) y qué observación respalda cada frase.
6. Actualiza el pipeline: `uv run python tools/pipeline.py set <slug> status=email_drafted`.

No lo envíes. Cuando yo diga que lo he enviado, registra la fecha con
`uv run python tools/pipeline.py set <slug> status=contacted last_contact=<AAAA-MM-DD>`.
