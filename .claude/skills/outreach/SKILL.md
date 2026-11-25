---
name: outreach
description: Fase 3: decide si procede contactar a un prospecto y cómo (email, WhatsApp o aviso de seguridad). Úsala antes de redactar cualquier mensaje de contacto.
---

# Outreach (fase 3)

## ¿Procede escribir?

| Situación | Qué hacer |
|-----------|-----------|
| Potencial `bajo` o veredicto de web `mantener` | No escribir. Explicar por qué. |
| Potencial `medio`/`alto`, sin hallazgos de seguridad | Email comercial (`outreach-writer`). |
| Hay hallazgo de seguridad alto/medio | Aviso aparte con `/disclose`. El email comercial, si procede, espera a que lo resuelvan y no lo menciona. |
| Ya contactado hace menos de 7 días | No insistir. |
| Ya contactado hace 7 días o más, sin respuesta | Un único seguimiento (`max_followups` en `scoring.yaml`). |
| Pidieron la baja | No volver a escribir. Anotarlo en `notes.md`. |

## Qué debe tener el mensaje

- Observaciones verificables del análisis ([V]), 1 o 2.
- Consecuencia para el negocio, en una frase.
- Una sola petición (llamada corta o mini-informe gratis).
- Firma y línea de baja de `config/profile.md`.
- Todo lo demás: `playbooks/email-style.md`.

## Canal

- Email corporativo si existe (el de la web o la ficha de Google). Para pymes de la zona,
  WhatsApp también funciona; versión de 40-60 palabras.
- No uses emails personales ni datos que no sean de la empresa.

## Después

- Cuando el usuario confirme el envío:
  `uv run python tools/pipeline.py set <slug> status=contacted last_contact=<AAAA-MM-DD>`
- Anota respuestas, bajas y llamadas en `prospects/<slug>/notes.md`.
