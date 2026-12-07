# Tándem: analista de prospección web

Repo de Pablo (autónomo, Ibiza) para analizar empresas a partir de una URL y/o su ficha de
Google, valorar si merece la pena venderles una web nueva (o mejoras) y redactar el borrador
del email. El criterio principal es la renovación: diseño antiguo, tecnología obsoleta, si se
entiende el negocio al entrar, móvil, conversión y confianza.
Perfil, servicios y firma: `config/profile.md`. Umbrales y presupuesto: `config/scoring.yaml`.

## Piloto automático (antes de las 3 fases)

`tools/prospecting_bot.py run` (o el cron) encadena:

1. **Descubre** fichas en Ibiza (DataForSEO Business Listings), solo si quedan menos de
   `lot.discover_below` sin revisar; si no, el lote revisa las pendientes, las mejores primero.
2. **Escanea gratis**: descarta lo que no encaja con `config/ibiza.yaml` (sectores A/B/C,
   categorías excluidas), mira si tiene web propia o solo redes, lee la portada y las páginas de
   contacto y aviso legal (emails publicados, con su fuente) y hace capturas.
3. **Puntúa por reglas** de 0 a 100 (sector 35, actividad 25, hueco digital 30, contacto 10;
   competencia -15).
4. **Revisor IA** (`tools/reviewer.py`, modelo barato, criterios en `playbooks/reviewer.md`) para
   lo que pasa de `reviewer.min_score` (85): `analizar`, `descartar` (competencia, web correcta,
   cadenas...) o `dudoso`.
5. **Análisis completo** (`/analyze` en modo no interactivo) de lo aprobado, con tope diario.
   Deja `analysis.md` y la secuencia de emails como borrador. **Sin web propia no es un fallo**:
   no hay análisis, se prepara el primer mensaje por el canal descubierto
   (`autopilot.contact_without_website`, con `tools/first_email.py`) y la cola sigue sin pausa.
6. **Bandeja** (`prospecting_bot.py serve`, navegación lateral y lista con panel): Pablo revisa y pulsa
   «Enviar» (SMTP). Con varios buzones (Ajustes › Correo), una
   conversación nueva sale del buzón activo que menos ha enviado hoy (o del elegido en «Desde») y cada
   conversación sigue siempre desde el suyo (`threads.sender`); uno pausado (`mailboxes.paused`) solo
   sigue las suyas. Envíos, respuestas (IMAP: la bandeja lee el buzón sola cada `replies.sync_minutes`, o `sync`;
   «esta dirección ya no se usa» para la secuencia y propone la nueva), seguimientos, bajas y rebotes quedan
   registrados en `pipeline/review/queue.sqlite3` (`tools/crm.py`). Un email 1 que sale sin
   seguimientos (el preparado en la bandeja) deja al enviarse los huecos de los emails 2 y 3, con
   fecha (`sequence.days`) y sin texto: salen en «Seguimientos» y se redactan en la ficha, con IA
   (`tools/followup_email.py`) o a mano; vacíos no se envían nunca. Desde la ficha se puede
   preparar el primer mensaje sin análisis (`tools/first_email.py`), por email o por WhatsApp,
   con un objetivo (mejoras y boceto gratis por defecto, contacto inicial, venta directa... en
   `config/outreach.yaml`, editables en Ajustes › Mensajes) e indicaciones
   para la IA (mandan sobre el ángulo; lo que Pablo dice haber visto cuenta como comprobado y lo que
   no puede ir, p. ej. seguridad, se le dice en vez de ignorarlo), y escribir mensajes libres en
   cualquier conversación (tope de 3 emails al año sin respuesta, LSSI). Su «Redactar con IA»
   (`tools/replies.py`) escribe lo que toca según el punto de la venta (responder, seguimiento tras
   un silencio, retomar un «ahora no», en frío) y «Hoy» avisa cuando una conversación que contestó
   se ha quedado callada (`replies.nudge_after_days`). Todas las IAs que redactan, y el panel «Lo que
   sabes de…» junto al cuadro de escribir, usan `tools/prospect_context.py`: ficha, primer mensaje
   enviado, puntos débiles comprobados, lo que está bien, revisor IA, análisis y briefing. **Sin email publicado y con móvil** (`tools/phones.py`),
   el primer contacto es un solo WhatsApp (`playbooks/whatsapp-style.md`): la bandeja abre el
   chat con el texto («Abrir en WhatsApp»), Pablo lo envía desde su móvil y lo marca como
   enviado. **Sin email ni móvil y con su Instagram o Facebook enlazado** (`tools/social.py`,
   solo perfiles que publica el negocio), un solo mensaje por redes
   (`playbooks/social-style.md`): la bandeja abre el chat y da el texto para pegar. El orden de
   canales es `writer.channels`. Una baja por un canal bloquea todos los del negocio.
   **Ajustes** edita `config/ibiza.yaml` y `config/outreach.yaml` conservando
   comentarios (`tools/settings_store.py`). **Tareas en segundo plano** (lote, revisor IA,
   análisis: `tools/tasks.py`): su progreso se ve en la barra superior, donde se lanzaron y en
   `/tareas`. **Cuentas** (`tools/accounts.py`): hay que entrar; cada cuenta ve solo lo suyo.
   **Todo se configura en la bandeja, nada en el entorno**: cada cuenta, también la principal, pone
   sus claves (DataForSEO, Anthropic/OpenAI) y sus buzones, cifrados, en Ajustes › Conexiones
   (Correo, Inteligencia artificial, DataForSEO); el bot, desde la terminal o el cron, usa los de la
   principal (o los de `--cuenta EMAIL`). Lo que hubiera en un `.env` antiguo se importa una sola
   vez (`Accounts.import_env`). La principal (Pablo) usa `pipeline/review/` y `config/`, es la única
   con análisis completo y siempre puede usar claude-cli/codex-cli; las demás, solo si ella lo marca
   en «Cuentas» (usan su sesión sin ver su token). Ahí decide también el registro y las tareas a la
   vez. Las demás se registran, viven en `pipeline/cuentas/<id>/` (configuración inicial en
   `config/cuenta/`) y nunca ven las claves de la principal. Ajustes va por bloques: Prospección,
   Mensajes y envío, Conexiones y Tu cuenta.

Lo que vendo no es solo web: también software a medida (ángulos S en `playbooks/sales-angles.md`).

## Flujo (3 fases, de más barata a más cara)

1. **Triaje (gratis)**: skill `triage`. Descarga pasiva, detección de stack, señales on-page,
   puntuación de oportunidad y borrador de `analysis.md`. Incluye la skill `redesign-audit`:
   obsolescencia de diseño y tecnología, test de los 5 segundos, capturas y veredicto de web
   nueva (`nueva|mejorar|mantener`).
2. **Análisis profundo (cuesta API)**: skill `deep-analysis`. Solo si el potencial es `medio` o
   `alto` (o si el usuario pasa `--deep`). Usa claude-seo (`/seo ...`) y DataForSEO. Con Codex
   (sin MCP de DataForSEO), los datos los pide antes el bot (`tools/seo_data.py`) y los deja en
   `raw/seo/`: se usan esos, sin llamadas.
3. **Outreach**: skill `outreach` + agente `outreach-writer`. Deja una secuencia de 3 emails
   (`outreach/secuencia-<fecha>.md`) que se envía desde la bandeja, nunca desde un agente.

Comandos: `/autopilot`, `/analyze`, `/batch`, `/redesign`, `/email`, `/disclose`, `/status`.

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
6. **Ningún agente ni el bot envían ni programan emails o mensajes.** Solo escriben borradores en
   `outreach/`. Envía únicamente Pablo, con el botón «Enviar» de la bandeja, que comprueba
   bajas, topes diarios y el lint antes de usar el SMTP y lo registra todo. Pablo puede marcar
   «Sin restricciones» para saltarse el lint, los topes y el descarte en ese envío (queda en el
   registro); las bajas, los rebotes y las conversaciones cerradas bloquean siempre. Los emails
   pueden llevar adjuntos (`<datos de la cuenta>/adjuntos/`, tabla `attachments`). Los WhatsApp y los
   mensajes por Instagram o Facebook no salen nunca de la bandeja ni de una API: Pablo los envía
   desde su móvil o su cuenta. Nada de leer Instagram o Facebook con programas.
7. **Hallazgos de seguridad no son un gancho comercial.** Van a la sección 8 del análisis y se
   gestionan con `/disclose` (ver `playbooks/security-disclosure.md`), en un mensaje aparte y
   sin oferta de servicios.
8. **Datos.** `prospects/`, `pipeline/` (con `pipeline/cuentas/`, sus claves cifradas y
   `.clave-datos`) y `.env` (si queda uno antiguo) no se commitean ni se pegan en ningún sitio. Guarda solo datos de empresa y emails corporativos.
9. **Si no estás seguro de que algo sea legal o ético, dilo antes de hacerlo.**

10. **Valoración de web nueva con evidencia.** Cada puntuación de `assessment.json` de 2 o 3
    se apoya en algo visto (captura abierta, dato de `derived/` o `raw/`). No describas capturas
    que no has abierto. Anota siempre las razones para NO vender (`counter_signals`): si la web
    está bien, el veredicto es `mantener`. Tecnología vieja no es un fallo de seguridad.

11. **El email busca una respuesta y no puede ofender.** Se pueden señalar errores, pero solo
    los probados (`[V: ...]` en las notas internas) y contados como hechos que ve su cliente y
    como circunstancia, nunca como culpa: nada de «anticuada», «fea», «deberíais», «perdéis
    clientes», comparaciones con la competencia, jerga, seguridad ni cifras (sí una consecuencia
    prudente: «eso puede costaros consultas»). Por defecto (objetivo `boceto`) Pablo se presenta
    por su sector, cuenta hasta 3 problemas probados como los vive su cliente, la solución que ya
    ha pensado y ofrece un boceto con plazo y sin ningún compromiso (modelo en `email-style.md`). Lo que se ofrece lo decide el objetivo, que cada
    cuenta edita en Ajustes › Mensajes. Una sola pregunta de sí o no. Máximo 3 emails por secuencia (LSSI); por WhatsApp o
    por redes, un solo mensaje, más corto y cerrado. Reglas en `playbooks/email-style.md`,
    `playbooks/whatsapp-style.md`, `playbooks/social-style.md`, `playbooks/sales-angles.md` y
    `playbooks/reader-profiles.md`.
    Antes de entregar: `uv run python tools/lint_email.py <slug>` (la bandeja no deja enviar lo
    que el lint marca como ofensivo salvo que Pablo marque «Sin restricciones»).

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
    outreach/  secuencias de email (secuencia-AAAA-MM-DD.md; las antiguas email-*.md se leen igual)
```

## Herramientas (siempre con `uv run python tools/...`)

`new_prospect.py`, `fetch.py <slug>`, `stack.py <slug>`, `legacy.py <slug>`,
`firstscreen.py <slug>`, `score.py <slug>`, `assess.py <slug> [--hints]`,
`check_evidence.py <slug>`, `lint_email.py <slug>`, `phones.py <número>` (móvil o fijo),
`social.py <enlace>` (perfil de Instagram o Facebook), `tasks.py` (tareas en segundo plano),
`pipeline.py list|set|show|due`,
`prospecting_bot.py run|review|scan|rescore|worker|analyze|sync|categories|serve` (piloto
automático: `lead_score.py` puntúa, `reviewer.py` filtra con IA, `autopilot.py` lanza los
análisis, `crm.py` lleva hilos y seguimientos, `mailer.py` envía y lee el correo,
`contacts.py` saca los emails publicados, `sequence.py` lee las secuencias y monta el email
en HTML como carta, `replies.py` sugiere respuestas, `seo_data.py` pide los datos de la fase 2
cuando el análisis va con Codex). Los buzones y las claves se configuran en la bandeja
(Ajustes › Conexiones); el resto del envío, en `config/outreach.yaml`.
Capturas (necesita Chrome y `uv sync --extra render`):
`uv run --extra render python tools/screenshot.py <slug>`. Esperan a que carguen estilos, fuentes y
carruseles, ocultan el aviso de cookies sin aceptarlo y marcan `stylesheets_failed` si la página salió
sin estilos. El navegador sale por `tools/egress.py`, que solo deja conectar con direcciones públicas.
Si el escaneo no encontró su web (p. ej. la ficha enlaza a Facebook), en la ficha de la bandeja se pone
la buena («¿No es su web?»): se guarda aparte (`manual_url`) y `prospecting_bot.py scan --lead ID` la
vuelve a escanear. Descartar en la bandeja saca su borrador de «Para enviar» (se guarda).
**Briefing**: si la conversación está en «Interesado», «Boceto» o «Ganado» (o ya hay algo apuntado), la ficha
enseña las preguntas de `config/briefing.yaml` (antes del boceto y antes de presupuestar) para apuntar
respuestas y notas, con avisos, servicios aparte y las pendientes para copiar (`tools/briefing.py`). No envía nada.
