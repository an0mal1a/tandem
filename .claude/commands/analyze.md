---
description: Analiza una empresa (URL y/o ficha de Google) y deja analysis.md y, si procede, un borrador de email
argument-hint: <url | nombre> [--gbp <enlace|archivo>] [--deep] [--no-email]
---

Analiza esta empresa: $ARGUMENTS

Sigue este flujo sin saltarte pasos:

1. **Interpreta los argumentos.** Entrada principal (URL, dominio o nombre), `--gbp` (enlace de
   Google Maps o ruta a un archivo con el texto de la ficha), `--deep` (fuerza la fase 2),
   `--no-email` (no redactes borrador).
2. **Fase 1.** Sigue la skill `triage` de principio a fin (crear prospecto, descargar, detectar
   stack, puntuar, valorar si necesitan web nueva con `redesign-audit`, leer la ficha de
   Google, decidir potencial y escribir `analysis.md`).
3. **Fase 2.** Si el potencial es `medio` o `alto`, o hay `--deep`, sigue la skill
   `deep-analysis`. Si es `bajo`, no gastes API: dilo y para aquí salvo que haya
   `--deep`.
4. **Verificación.** Ejecuta `uv run python tools/check_evidence.py <slug>` y lanza el agente
   `evidence-reviewer`. Corrige `analysis.md` hasta que no haya problemas.
5. **Fase 3.** Si el potencial es `medio` o `alto`, hay un hecho probado que su cliente nota
   (o un ángulo de software si la web es `mantener`), no es competencia y no hay `--no-email`,
   lanza el agente `outreach-writer` para dejar la secuencia de contacto en
   `prospects/<slug>/outreach/secuencia-<fecha>.md` y comprueba que
   `uv run python tools/lint_email.py <slug>` da OK. Si el contexto trae un email de contacto
   publicado por el negocio, va en `Para:`. Si no hay ningún email publicado y el teléfono de
   la ficha es un móvil, el agente deja un WhatsApp (`Canal: whatsapp`) en lugar de los emails; si
   tampoco hay móvil y el negocio enlaza su Instagram o su Facebook, un mensaje por redes
   (`Canal: instagram`, ver `playbooks/social-style.md`).
6. **Seguridad.** Si hay hallazgos de severidad alta o media, avísame aparte y sugiere
   `/disclose <slug>`. No los mezcles con el email comercial.
7. **Respuesta final**, corta: empresa en una línea, potencial, veredicto de web nueva
   (nueva/mejorar/mantener y x/100), si se entiende el negocio al entrar (test de 5 s),
   dificultad SEO, 3 oportunidades clave, ruta de `analysis.md` y de la secuencia, y qué has dejado sin verificar.

Nunca envíes nada. Si falta información esencial (por ejemplo, no se puede abrir la web),
dímelo y pregunta una sola cosa.
