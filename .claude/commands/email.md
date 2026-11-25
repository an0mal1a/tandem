---
description: Redacta o rehace el borrador de email de un prospecto ya analizado
argument-hint: <slug> [instrucciones: otros problemas a destacar, más corto, versión WhatsApp, seguimiento...]
---

Redacta el borrador de contacto para: $ARGUMENTS

1. Comprueba que existe `prospects/<slug>/analysis.md`. Si no existe, dímelo y propón
   `/analyze`.
2. Ejecuta `uv run python tools/check_evidence.py <slug>`. Si falla, corrige el análisis antes
   de escribir nada.
3. Si el potencial es `bajo` o el veredicto de web es `mantener`, dime que no recomiendas
   escribir y para, salvo que insista.
4. Lanza el agente `outreach-writer` con el slug y mis instrucciones adicionales. Es un email de
   VENTA en lenguaje de cliente, sin jerga técnica (ver `playbooks/email-style.md`).
5. Ejecuta `uv run python tools/lint_email.py <slug>`; si falla, que el agente lo corrija.
6. Muéstrame los 3 asuntos y el cuerpo, la recomendación de cuándo enviarlo y
   qué problemas cuenta y cuáles dejó fuera, qué respalda cada frase (resumido; el detalle está en las notas internas del archivo).
7. Actualiza el pipeline: `uv run python tools/pipeline.py set <slug> status=email_drafted`.

No lo envíes. Cuando yo diga que lo he enviado, registra la fecha con
`uv run python tools/pipeline.py set <slug> status=contacted last_contact=<AAAA-MM-DD>`.
