# Prospecting

Proyecto de Claude Code para prospectar empresas: le das una URL y/o su ficha de Google y
analiza qué es la empresa, si su web necesita renovarse (diseño antiguo, tecnología obsoleta,
si se entiende el negocio al entrar, móvil, conversión), cómo de difícil sería posicionarla en
SEO y, si merece la pena, deja un borrador de email para contactarles.

Se apoya en [claude-seo](https://github.com/AgriciDaniel/claude-seo) (que ya gestiona
DataForSEO) y añade lo que ese proyecto no hace: embudo por potencial, evidencias, pipeline,
flujo de seguridad y emails.

## Puesta en marcha

```bash
# 1. Dependencias (uv)
uv sync
uv sync --extra render      # opcional: capturas de pantalla (necesita Chrome o Chromium)

# 2. claude-seo instalado a nivel de usuario (~/.claude). Revisa el script antes de ejecutarlo.
git clone --depth 1 https://github.com/AgriciDaniel/claude-seo.git
less claude-seo/install.sh && bash claude-seo/install.sh

# 3. Edita tu perfil y servicios
$EDITOR config/profile.md

# 4. Abre Claude Code en esta carpeta
claude
```

La credencial de DataForSEO la gestiona claude-seo. No la metas en este repo. Si necesitas
variables de entorno, usa un `.env` local (ignorado por git, ver `.env.example`).

## Uso

```text
/analyze physiumibz.com
/analyze "Clínica Dental Sol" --gbp inbox/sol-gbp.txt
/analyze https://ejemplo.com --deep          # fuerza el análisis profundo
/redesign ejemplo.com                        # solo: ¿necesitan web nueva?
/batch inbox/urls.csv                        # columnas: name,url,gbp,notes
/email ejemplo-com                           # rehace el borrador
/disclose ejemplo-com                        # aviso de seguridad (sin venta)
/status                                      # pipeline y seguimientos pendientes
```

Google Maps casi nunca se deja leer de forma automática. Si falla, pega el texto de la
ficha (nombre, categoría, valoración, nº de reseñas, horarios, web, reseñas recientes) en un
archivo de `inbox/` y pásalo con `--gbp`.

## Cómo funciona

1. **Triaje (gratis)**: `fetch.py` descarga home, robots, sitemap y unas pocas páginas
   internas (solo GET). `stack.py` detecta tecnologías, señales on-page y hallazgos de
   seguridad pasivos. `score.py` calcula una puntuación de oportunidad con las reglas de
   `config/scoring.yaml`. Además, la skill `redesign-audit` mide si el diseño y la tecnología
   están anticuados (`legacy.py`), extrae lo que se ve al entrar (`firstscreen.py`), hace
   capturas de escritorio y móvil (`screenshot.py`) y Claude puntúa 10 dimensiones con la rúbrica
   de `playbooks/web-renewal.md` (test de los 5 segundos incluido). `assess.py` valida que cada
   puntuación tenga evidencia y da el veredicto: web `nueva`, `mejorar` o `mantener`. Claude
   combina todo con el encaje de negocio y decide el potencial.
2. **Profundo**: solo si el potencial es medio/alto. Dificultad SEO con la rúbrica de
   `playbooks/seo-difficulty.md` y datos de DataForSEO vía claude-seo (España/es).
3. **Outreach**: un email de venta corto y en lenguaje de cliente (nada de jerga técnica):
   qué ve su cliente en la web, qué les cuesta y una sola pregunta, por defecto un boceto
   gratis de su página de inicio. `tools/lint_email.py` rechaza jerga, cifras, marcadores sin
   rellenar y más de una petición. Estilo en `playbooks/email-style.md`, ángulos de venta
   (línea de negocio que no se reconoce, web distinta de Google, poco intuitiva, anticuada...)
   en `playbooks/sales-angles.md`.

Todo lo que se afirma en `analysis.md` lleva etiqueta de evidencia y se comprueba con
`tools/check_evidence.py` y el agente `evidence-reviewer`.

## Bot de prospección para Ibiza

El bot busca negocios en cinco municipios, comprueba si tienen una web propia y prepara una
bandeja local de revisión. El piloto cubre clínicas privadas, chárter y excursiones, y gestión de
villas. Las zonas, categorías y motivos comerciales se editan en [config/ibiza.yaml](config/ibiza.yaml).

### Primer lote

1. Ejecuta `uv sync --extra render` y `uv run --extra render playwright install chromium`.
2. Si todavía no tienes `.env`, copia `.env.example`. Rellena `DATAFORSEO_USERNAME` con
   el usuario de la API y `DATAFORSEO_PASSWORD` con su contraseña API.
3. Ejecuta el lote y abre la bandeja.

```bash
uv run --env-file .env --extra render python tools/prospecting_bot.py run
uv run python tools/prospecting_bot.py serve
```

Entra en <http://127.0.0.1:8765>. **Por revisar** muestra hasta diez casos, ordenados
por prioridad. **Todos** permite comprobar también los casos con poca evidencia y los
que conviene mantener. Usa **Me interesa**, **Revisar después** o **Descartar** para
guardar tu decisión. La bandeja y las capturas están en `pipeline/review/`. El panel responde
solo en tu equipo y se puede abrir mientras corre un lote.

### Fuentes, límites y evaluación visual

- El descubrimiento utiliza [DataForSEO Business Listings](https://docs.dataforseo.com/v3/business_data/business_listings/search/live/).
  El lote evalúa hasta 45 negocios y realiza como máximo 45 peticiones a DataForSEO,
  contando tanto la búsqueda de fichas como la búsqueda orgánica de las webs que faltan.
  La salida indica las peticiones y el coste que devuelve el proveedor. Puedes reducir el
  alcance con `--zone Eivissa --sector salud --limit 12 --max-api-calls 10`.
- **Web propia no localizada** significa que la búsqueda por nombre y localidad no produjo
  un dominio verificable. **Por verificar** cubre, entre otros, dominios dudosos y páginas
  que bloquean la lectura. Si una ficha está cerrada temporalmente, la bandeja lo indica.
- Las capturas y las reglas locales detectan problemas medibles de móvil y señales
  de antigüedad. Para puntuar también estética, claridad y llamadas a la acción a partir
  de las capturas, añade a `.env` una `ANTHROPIC_API_KEY` y configura
  `PROSPECTING_VISION_MODEL` con un [modelo de Claude compatible con imágenes](https://platform.claude.com/docs/en/build-with-claude/vision).
  Esa opción envía las capturas públicas a Anthropic y se factura aparte.
- Puedes probar sin DataForSEO con
  `uv run --extra render python tools/prospecting_bot.py run --csv inbox/urls.csv`.
  Admite `name,url,gbp` y, si los tienes, `town,sector,address,reviews`.
  `gbp` debe ser un enlace si quieres abrirlo desde la bandeja.
  Añade `--search-missing` y carga `.env` si quieres usar la API con ese CSV.
  Para volver a evaluar casos pendientes, añade `--refresh`.

### Ejecución semanal

Después de revisar el piloto, puedes programar el mismo comando en cron o en el programador
del equipo donde se vaya a ejecutar. Ejemplo en cron en Linux o WSL, los lunes a las 09:00
del equipo. Sustituye las dos rutas por las tuyas.

```cron
0 9 * * 1 cd /ruta/al/proyecto && /ruta/a/uv run --locked --env-file .env --extra render python tools/prospecting_bot.py run >> pipeline/review-lotes.log 2>&1
```

El bot guarda el punto de continuación de cada búsqueda y conserva tus decisiones al
volver a encontrar el mismo negocio.

## Antes de usarlo en serio (revisa esto)

- **Subcomandos de claude-seo**: de su README he podido confirmar `/seo audit`, `/seo page`,
  `/seo schema`, `/seo plan` y `/seo dataforseo ...`. Los de SEO local y maps no los he
  verificado. Ejecuta `/seo` para ver la lista real y ajusta
  `playbooks/claude-seo-integration.md`.
- **Código de localización de España** en DataForSEO: `2724`. Compruébalo en su endpoint de
  localizaciones y, si quieres, usa el de las Islas Baleares.
- **Emails en frío**: la LSSI exige identificarte y ofrecer una forma de darse de baja. Las
  plantillas lo incluyen, pero no soy abogado: valídalo si vas a escalar el envío.
- **Datos personales (RGPD)**: guarda solo datos de empresa y emails corporativos, y anota
  las bajas en `prospects/<slug>/notes.md`.

## Tests

```bash
uv run pytest
```
