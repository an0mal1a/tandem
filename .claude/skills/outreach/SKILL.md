---
name: outreach
description: Fase 3: decide si procede contactar a un prospecto y cómo (secuencia de email, WhatsApp o aviso de seguridad). Úsala antes de redactar cualquier mensaje de contacto.
---

# Outreach (fase 3)

La secuencia la redacta `outreach-writer` y la envía Pablo desde la bandeja
(`prospecting_bot.py serve`), con un botón. Ningún agente envía ni programa nada.

## ¿Procede escribir?

| Situación | Qué hacer |
|-----------|-----------|
| Potencial `bajo` | No escribir. Explicar por qué. |
| Agencia de diseño web, desarrollo o marketing digital | Competencia: no escribir. |
| Web `mantener` | No vender web. Solo si hay un proceso de software probado (ángulos S de `playbooks/sales-angles.md`). Si no, no escribir. |
| Potencial `medio`/`alto` con un hecho probado que su cliente nota | Secuencia (`outreach-writer`). |
| Hay hallazgo de seguridad alto/medio | Aviso aparte con `/disclose`. La venta, si procede, espera y nunca lo menciona. |
| Ya hay una conversación en la bandeja | No escribir otra secuencia: se sigue en la conversación. |
| Pidió la baja o rebotó | Nunca más. La bandeja bloquea la dirección. |

## Qué debe tener

Ver `playbooks/email-style.md` (estructura y tono), `playbooks/sales-angles.md` (de hecho
probado a frase) y `playbooks/reader-profiles.md` (quién lo lee):

- Hechos probados (`[V: ...]` en las notas), contados como circunstancia, nunca como culpa.
- Algo bueno y verdadero si lo hay. Ningún juicio sobre la web ni sobre quien la hizo.
- Una sola pregunta de sí o no: notas, boceto o vídeo.
- 3 emails como máximo (email 1, uno con valor nuevo, cierre). Sin firma ni baja en el
  cuerpo: las pone la bandeja.
- `uv run python tools/lint_email.py <slug>` en OK antes de darlo por bueno.

## Canal

- Email publicado por el negocio en su web o su ficha (lo guarda el piloto con la fuente).
  Nunca direcciones adivinadas ni personales que no publique el negocio.
- WhatsApp solo si el negocio publica un número de empresa con WhatsApp.

## Después

Todo queda registrado en la bandeja: envíos, respuestas (leídas por IMAP), bajas, rebotes,
seguimientos y estado de cada conversación. Cómo contestar: `playbooks/reply-handling.md`.
