# Prospecting: analista de prospección web

Repo de Pablo (autónomo, Ibiza) para analizar empresas a partir de una URL y/o su ficha de
Google, valorar si merece la pena venderles una web nueva (o mejoras) y redactar el borrador
del email. El criterio principal es la renovación: diseño antiguo, tecnología obsoleta, si se
entiende el negocio al entrar, móvil, conversión y confianza.
Perfil, servicios y firma: `config/profile.md`. Umbrales y presupuesto: `config/scoring.yaml`.

## Flujo (3 fases, de más barata a más cara)

1. **Triaje (gratis)**: skill `triage`. Descarga pasiva, detección de stack, señales on-page,
   puntuación de oportunidad y borrador de `analysis.md`. Incluye la skill `redesign-audit`:
   obsolescencia de diseño y tecnología, test de los 5 segundos, capturas y veredicto de web
   nueva (`nueva|mejorar|mantener`).
2. **Análisis profundo (cuesta API)**: skill `deep-analysis`. Solo si el potencial es `medio` o
   `alto` (o si el usuario pasa `--deep`). Usa claude-seo (`/seo ...`) y DataForSEO.
3. **Outreach**: skill `outreach` + agente `outreach-writer`. Solo borrador, nunca se envía.

Comandos: `/analyze`, `/batch`, `/redesign`, `/email`, `/disclose`, `/status`.

La valoración mira, entre otras cosas, tres cosas que el dueño nota enseguida: si cada línea de
su negocio se reconoce a primera vista (p. ej. el restaurante), si la web es intuitiva y si se
ve anticuada. También compara lo que dice la web con lo que dice su ficha de Google.

## Reglas duras

1. **Solo observación pasiva** de lo público. Nada de escaneo de puertos, fuzzing, adivinar
   rutas, probar credenciales, completar instalaciones ni enviar formularios. El hook
   `.claude/hooks/block_active_scanning.py` bloquea las herramientas típicas; no lo esquives.
2. **Evidencia o no existe.** Cada afirmación de `analysis.md` lleva una etiqueta:
   `[V: ruta "cita opcional"]` (visto, con archivo de `raw/` o `derived/`), `[D]` (deducido) o
   `[N/V]` (no verificable). Antes de dar un análisis por bueno pasa
   `uv run python tools/check_evidence.py <slug>` y el agente `evidence-reviewer`.
3. **No inventes cifras.** Tráfico, autoridad, posiciones o Core Web Vitals solo si vienen de
   una herramienta y están guardados en `raw/`. Si no hay dato, escribe `[N/V]`.
4. **Coste controlado.** Antes de cada llamada a DataForSEO, comprueba su coste con el comando
   de costes de claude-seo y respeta `deep_analysis` en `config/scoring.yaml`.
5. **Siempre España y español en DataForSEO** (valores en `scoring.yaml`). Los defaults de la
   herramienta son EE. UU./inglés y dan datos que no sirven.
6. **Nunca envíes ni programes emails ni mensajes.** Solo escribe borradores en `outreach/`.
7. **Hallazgos de seguridad no son un gancho comercial.** Van a la sección 8 del análisis y se
   gestionan con `/disclose` (ver `playbooks/security-disclosure.md`), en un mensaje aparte y
   sin oferta de servicios.
8. **Datos.** `prospects/`, `pipeline/index.csv` y `.env` no se commitean ni se pegan en
   ningún sitio. Guarda solo datos de empresa y emails corporativos.
9. **Si no estás seguro de que algo sea legal o ético, dilo antes de hacerlo.**

10. **Valoración de web nueva con evidencia.** Cada puntuación de `assessment.json` de 2 o 3
    se apoya en algo visto (captura abierta, dato de `derived/` o `raw/`). No describas capturas
    que no has abierto. Anota siempre las razones para NO vender (`counter_signals`): si la web
    está bien, el veredicto es `mantener`. Tecnología vieja no es un fallo de seguridad.

11. **El email es una venta en lenguaje de cliente, no un informe.** Habla de lo que ve su
    cliente (la carta no se encuentra, no hay botón para reservar, se ve de hace años), no de
    lo que mide la herramienta. Se adapta al caso: cuenta hasta 3 problemas reales de ESA web
    (p. ej. antigua + difícil de recorrer + el restaurante no se ve) y la solución responde a
    cada uno. Sin jerga, sin seguridad, sin cifras, una sola pregunta (el
    boceto gratis de `config/profile.md`). Reglas en `playbooks/email-style.md` y ángulos en
    `playbooks/sales-angles.md`. Antes de entregar un borrador: `uv run python tools/lint_email.py <slug>`.

## Estilo

Español, directo y con opinión. Si una web está mal, se dice claro y se explica por qué
importa al negocio. Sin relleno ni halagos vacíos.

## Estructura

```text
config/       profile.md, scoring.yaml
playbooks/    criterios y conocimiento (SEO, Ibiza, seguridad, estilo de email)
templates/    informe y emails
tools/        scripts deterministas (fetch, stack, legacy, firstscreen, screenshot, score,
              assess, lint_email, check_evidence, pipeline)
inbox/        entradas (urls.csv, capturas, textos pegados)
pipeline/     index.csv (estado de todos los prospectos)
prospects/<slug>/
    meta.json  input.md  notes.md  analysis.md
    raw/       lo descargado o devuelto por herramientas (evidencia): html, css/, screens/,
               render.json
    derived/   stack.json, triage.json, legacy.json, first_screen.json, assessment.json,
               renewal.json, text/ (lo calculado o puntuado a partir de raw/)
    outreach/  borradores de email
```

## Herramientas (siempre con `uv run python tools/...`)

`new_prospect.py`, `fetch.py <slug>`, `stack.py <slug>`, `legacy.py <slug>`,
`firstscreen.py <slug>`, `score.py <slug>`, `assess.py <slug> [--hints]`,
`check_evidence.py <slug>`, `lint_email.py <slug>`, `pipeline.py list|set|show|due`.
Capturas (necesita Chrome y `uv sync --extra render`):
`uv run --extra render python tools/screenshot.py <slug>`.
