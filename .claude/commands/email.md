---
description: Redacta o rehace la secuencia de contacto (emails, WhatsApp o redes) de un prospecto ya analizado
argument-hint: <slug> [instrucciones: objetivo venta, otro ángulo, otro lector, más corto, solo WhatsApp, por Instagram...]
---

Redacta la secuencia de contacto para: $ARGUMENTS

1. Comprueba que existe `prospects/<slug>/analysis.md`. Si no existe, dímelo y propón
   `/analyze`.
2. Ejecuta `uv run python tools/check_evidence.py <slug>`. Si falla, corrige el análisis antes
   de escribir nada.
3. Si el potencial es `bajo`, la web es `mantener` sin ángulo de software, o es competencia,
   dime que no recomiendas escribir y para, salvo que insista.
4. Lanza el agente `outreach-writer` con el slug y mis instrucciones. Deja
   `prospects/<slug>/outreach/secuencia-<fecha>.md` (ver `playbooks/email-style.md`).
5. Ejecuta `uv run python tools/lint_email.py <slug>`; si falla, que el agente lo corrija.
6. Muéstrame canal, objetivo, ángulo, lector, los 3 asuntos y el email 1 completo (o el WhatsApp o el mensaje por redes) y,
   resumido, qué prueba cada frase (el detalle está en las notas internas del archivo).
7. Actualiza el pipeline: `uv run python tools/pipeline.py set <slug> status=email_drafted`.

No lo envíes. La secuencia aparece en la bandeja (`prospecting_bot.py serve`), donde la reviso
y la envío yo con el botón.
