---
description: Prepara un aviso de seguridad (divulgación responsable) sin oferta comercial
argument-hint: <slug>
---

Prepara el aviso de seguridad para: $ARGUMENTS

1. Lee `prospects/<slug>/derived/stack.json` (campo `security_findings`) y la sección 8 de
   `analysis.md`. Si no hay hallazgos, dímelo y para.
2. Lee `playbooks/security-disclosure.md` y respétalo íntegro.
3. Verifica cada hallazgo contra el archivo de `raw/` que lo respalda. No añadas nada que no
   esté ahí. **No hagas peticiones nuevas a la web del prospecto** para "confirmar": no se
   prueban rutas ni se interactúa con el sitio.
4. Redacta el aviso con `templates/email-disclosure.md` en
   `prospects/<slug>/outreach/disclosure-<AAAA-MM-DD>.md`: qué, dónde (URL exacta), por qué
   importa, cómo se arregla, y que solo se ha mirado. Sin oferta de servicios, sin plazos
   amenazantes, sin pedir nada a cambio.
5. Sugiere el canal (email corporativo, WhatsApp, proveedor de la web) y cuándo hacer el único
   seguimiento (a los 7 días).
6. Actualiza el pipeline: `uv run python tools/pipeline.py set <slug> status=disclosed`.

No lo envíes. Si el hallazgo implica datos de terceros expuestos, no los copies ni los
guardes: solo di que existen y avisa.
