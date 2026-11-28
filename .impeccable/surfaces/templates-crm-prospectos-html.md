---
version: 1
slug: "templates-crm-prospectos-html"
primary_target: "templates/crm/prospectos.html"
related_targets: ["templates/crm/_base.html","templates/crm/hoy.html","templates/crm/lead.html","templates/crm/hilo.html","templates/review-static/crm.css"]
---

Scope: the whole local inbox (templates/crm/*.html + templates/review-static/crm.css). Mode: Operate.
Audience: Pablo, sole user, daily session: Hoy → reply → send first emails → decide doubtful leads.
Constraints: Flask + Jinja, no JavaScript (CSP default-src 'none'), POST forms with CSRF token, every route/function/content of the current inbox kept. Old Excel look is anti-reference: no letters, row numbers or formula bar.
User answers (2026-11-28): reference is Warmbly (warmbly.com, cold-email SaaS), accent cyan blue, finish/density like Linear, Prospectos as list + side panel (?sel=<lead_id>).

## Direction contract

THESIS: A calm SaaS workspace for one person's outbound: left rail, a readable pipeline, list + side panel so a business opens without losing your place. Refuses the spreadsheet costume and the grey admin table.
OWN-WORLD: White work panel on a cool slate-tinted shell; navy ink, cyan-blue accent for primary action, selection and focus; soft tinted state chips with dot (slate, indigo, violet, teal, amber, emerald, rose, navy; never the accent); Inter self-hosted (templates/review-static/fonts/inter-*.woff2), 13.5px, tabular numerals; 1px slate hairlines, 6-10px control radii and a 14px work panel; lucide-style SVG sprite icons, 1.75 stroke; uppercase tracked group labels only in nav and table headers.
STORY: Pablo sees what is due today, reads the pipeline, opens a business in the side panel, decides, sends or replies; every number explains itself.
FIRST VIEWPORT: Prospectos: rail 236px (mark, sent-today meter, grouped nav with counts: Bandeja = Hoy, Para enviar, Seguimientos, Conversaciones; Prospección = Prospectos, Enviados, Lotes); top bar breadcrumb + search; title + count + actions; pipeline strip; filter row; two-line table; right panel 368px (name + links, next action and the decision, reviewer verdict + hook, score with breakdown on demand, contact, captures).
FORM: seed: none (pinned) — "UI estilo SaaS Suave, compacta, premium", "guiate con warmbly", "azul cyan", "Linear", "Lista + panel lateral". Signature move: the pipeline drawn as a proportional segmented bar with stage counts that doubles as the stage filter (Hoy and Prospectos).
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
