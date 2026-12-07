---
name: outreach
description: Fase 3: decide si procede contactar a un prospecto y cómo (secuencia de email, WhatsApp, mensaje por Instagram o Facebook, o aviso de seguridad). Úsala antes de redactar cualquier mensaje de contacto.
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

Con objetivo `boceto` (el de serie) o `venta`, hasta 3 problemas probados de esa web y una solución
espejo (`sales-angles.md`). El objetivo lo elige cada cuenta en Ajustes › Mensajes.

Ver `playbooks/email-style.md` (estructura y tono), `playbooks/sales-angles.md` (de hecho
probado a frase) y `playbooks/reader-profiles.md` (quién lo lee):

- Hechos probados (`[V: ...]` en las notas), contados como circunstancia, nunca como culpa.
- Algo bueno y verdadero si lo hay. Ningún juicio sobre la web ni sobre quien la hizo.
- Con el objetivo de serie (`boceto`), Pablo se presenta por su sector, cuenta el problema como lo
  vive su cliente, la solución que ya ha pensado y ofrece el boceto con plazo y sin ningún
  compromiso. Una sola pregunta corta de sí («¿Os lo envío?»). Nada de «he apuntado unas cosas».
- 3 emails como máximo (email 1, uno con otra palanca y una petición más fácil, cierre con una
  última cosa útil o con «contestad con un número»). Sin firma ni baja en el cuerpo: las pone la
  bandeja.
- `uv run python tools/lint_email.py <slug>` en OK antes de darlo por bueno.

## Canal

- Email publicado por el negocio en su web o su ficha (lo guarda el piloto con la fuente).
  Nunca direcciones adivinadas ni personales que no publique el negocio.
- **Sin email y con móvil** en su ficha o su web (`uv run python tools/phones.py "<número>"`):
  un solo WhatsApp (`Canal: whatsapp`), corto, cercano y con una pregunta cerrada. Reglas en
  `playbooks/whatsapp-style.md`. Nunca a un fijo ni a un número que el negocio no publique.
- **Sin email ni móvil y con su Instagram o Facebook enlazado** (en su ficha o su web): un solo
  mensaje por redes (`Canal: instagram`, `Para:` con el perfil). La primera línea habla de ellos;
  sin enlaces ni hashtags. Reglas en `playbooks/social-style.md`. Solo perfiles que publica el
  negocio: nunca buscarlos ni leer las redes con programas (condiciones de Meta).
- El orden de preferencia entre canales es `writer.channels` en `config/outreach.yaml`.
- WhatsApp y redes no los envía nadie más que Pablo, desde su móvil o su cuenta: la bandeja abre
  el chat («Abrir en WhatsApp» con el texto puesto; «Abrir en Instagram» y el texto para pegar)
  y él lo marca como enviado.
- En la ficha de la bandeja, Pablo puede preparar en cualquier momento otro mensaje por email,
  WhatsApp o redes, con un objetivo e indicaciones para la IA.
- **Una baja por cualquier canal bloquea todos los del negocio** (emails, móvil y perfiles).

## Después

Todo queda registrado en la bandeja: envíos, respuestas (leídas por IMAP), bajas, rebotes,
seguimientos y estado de cada conversación. Cómo contestar: `playbooks/reply-handling.md`.
