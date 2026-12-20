<div align="center">

<a href="#-tándem">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/banner-dark.png">
    <img alt="Tándem: encuentra clientes, analiza su web con evidencias y te deja el email listo. Envías tú." src="branding/banner-light.png" width="100%">
  </picture>
</a>

<br>

**Tu asistente de prospección: encuentra clientes, analiza sus necesidades y te deja el mensaje listo para enviar, siempre bajo tu control.**

<br>

[![Python](https://img.shields.io/badge/python-3.10+-0277b8?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![uv](https://img.shields.io/badge/uv-gestor-0ea5e9?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![Claude Code](https://img.shields.io/badge/Claude_Code-proyecto-035a8c?style=flat-square&logo=anthropic&logoColor=white)](https://claude.com/claude-code)
[![Flask](https://img.shields.io/badge/bandeja-Flask-334155?style=flat-square&logo=flask&logoColor=white)](tools/prospecting_bot.py)
[![DataForSEO](https://img.shields.io/badge/datos-DataForSEO-0277b8?style=flat-square)](https://dataforseo.com/)
[![Tests](https://img.shields.io/badge/tests-pytest-0ea5e9?style=flat-square&logo=pytest&logoColor=white)](tests)
[![Versión](https://img.shields.io/badge/versión-0.2.0-0f172a?style=flat-square)](pyproject.toml)

**[Puesta en marcha](#puesta-en-marcha)** ·
**[Uso](#uso)** ·
**[Cómo funciona](#cómo-funciona)** ·
**[Piloto automático](#piloto-automático-de-la-ficha-de-google-al-email-enviado)** ·
**[Bandeja](#primer-lote)** ·
**[Correo](#correo-enviar-y-leer-respuestas)** ·
**[Legal](#antes-de-usarlo-en-serio-revisa-esto)**

Documentación técnica:

- [Arquitectura](docs/ARCHITECTURE.md)
- [Cuentas y Claude/Codex CLI](docs/ACCOUNTS_AND_CLI.md)
- [Datos y secretos](docs/DATA_AND_SECRETS.md)
- [Despliegue en Coolify](docs/COOLIFY.md)
- [Seguridad](SECURITY.md)
- [Contribuir](CONTRIBUTING.md)

</div>

---

## ✦ Tándem

Proyecto de Claude Code para prospectar empresas: le das una URL y/o su ficha de Google y
analiza qué es la empresa, si su web necesita renovarse (diseño antiguo, tecnología obsoleta,
si se entiende el negocio al entrar, móvil, conversión), cómo de difícil sería posicionarla en
SEO y, si merece la pena, deja un borrador de email para contactarles.

Se apoya en [claude-seo](https://github.com/AgriciDaniel/claude-seo) (que ya gestiona
DataForSEO) y añade lo que ese proyecto no hace: embudo por potencial, evidencias, pipeline,
flujo de seguridad y emails.

<table>
<tr>
<td width="33%" valign="top">

### 🔎 Descubre y filtra
Fichas de Google en Ibiza por sector, descarte gratis de lo que no encaja y escaneo pasivo de
la web, los emails publicados y capturas.

</td>
<td width="33%" valign="top">

### 🧾 Analiza con evidencias
Puntuación explicada de 0 a 100, revisor IA barato y análisis completo donde cada afirmación
lleva su etiqueta `[V]`, `[D]` o `[N/V]`.

</td>
<td width="33%" valign="top">

### ✉️ Tú decides y envías
Secuencia de 3 emails como borrador, lint contra lo ofensivo y bandeja local con botón
**Enviar**, seguimientos, respuestas, bajas y rebotes.

</td>
</tr>
</table>

```mermaid
flowchart LR
    A[Descubre<br/><sub>DataForSEO</sub>] --> B[Escanea<br/><sub>gratis, pasivo</sub>]
    B --> C[Puntúa<br/><sub>0-100 por reglas</sub>]
    C -->|≥ 85| D[Revisor IA<br/><sub>analizar · dudoso · descartar</sub>]
    D -->|analizar| E[Análisis completo<br/><sub>/analyze</sub>]
    E --> F[Bandeja<br/><sub>revisas y pulsas Enviar</sub>]
    F --> G[(CRM<br/><sub>queue.sqlite3</sub>)]
    classDef step fill:#e9f6fd,stroke:#0277b8,color:#035a8c
    classDef you fill:#0277b8,stroke:#035a8c,color:#ffffff
    class A,B,C,D,E,G step
    class F you
```

> [!IMPORTANT]
> Ningún agente ni el bot envían emails. Solo escriben borradores; envía únicamente la persona,
> con el botón de la bandeja, que comprueba bajas, topes diarios y el lint antes de usar el SMTP.
> «Sin restricciones» salta el lint y los topes en ese envío (queda en el registro); las bajas y
> los rebotes bloquean siempre.

## Puesta en marcha

Para desplegarlo en Coolify con volúmenes y tareas programadas, consulta
[Despliegue en Coolify](docs/COOLIFY.md).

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

La credencial de DataForSEO la gestiona claude-seo. No la metas en este repo. Las claves del bot
y de la bandeja (DataForSEO, Anthropic u OpenAI, correo) no van en ningún archivo: se ponen en la
bandeja, Ajustes › Conexiones, cifradas en la cuenta (ver [Cuentas](#cuentas)).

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
/autopilot                                   # lote del piloto automático y resumen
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

## Piloto automático: de la ficha de Google al email enviado

El bot hace la parte que da pereza y te deja solo lo que necesita tu criterio. Cada lote:

1. **Descubre** fichas de Google en Ibiza con DataForSEO Business Listings, sector por sector.
2. **Filtra sin gastar**: descarta lo que no encaja con el perfil (bares, comercio,
   peluquerías...) y las fichas sin actividad, sin descargar su web.
3. **Escanea la web** de los que encajan, en modo pasivo: si es propia o solo redes, la portada,
   las páginas de contacto y aviso legal (emails publicados, con la página donde aparecen),
   capturas y señales de antigüedad.
4. **Puntúa de 0 a 100**: sector (35) + actividad (25) + hueco digital (30) + contacto (10). Las
   fichas que se anuncian también como diseño web o software pierden 15 (competencia).
5. **Revisor IA**: lo que pasa de 85 lo mira un modelo barato con el dossier y las capturas y
   decide `analizar`, `descartar` (agencias que ya hacen webs, webs correctas, cadenas...) o
   `dudoso`. Criterios en [playbooks/reviewer.md](playbooks/reviewer.md): edítalos cuando veas
   que se equivoca.
6. **Análisis completo** de lo aprobado (`/analyze` con Claude Code en modo no interactivo,
   máximo `reviewer.max_auto_analyses_per_day` al día). Deja `analysis.md` y una secuencia de 3
   emails como borrador. Nunca envía nada. Si el aprobado no tiene web propia, no hay nada que
   analizar a fondo pero tampoco es un fallo: con lo que hay en la ficha prepara su primer mensaje
   por el canal que se haya encontrado (email, WhatsApp o redes, como «Redactar con IA») y la cola
   sigue sin pausa. Si no publica ninguno, lo dice en la cola de análisis.
7. **Bandeja**: tú lo lees, lo retocas si quieres y pulsas **Enviar**. Los seguimientos se
   programan solos (martes a jueves) y se paran en cuanto responden.
   - Desde la ficha puedes **preparar el primer email** aunque no haya análisis completo o el
     revisor IA lo haya descartado: «Redactar con IA» (usa `writer.model` de
     `config/outreach.yaml` con lo que hay en la ficha) o «Escribirlo yo». Pasa por el mismo
     lint, firma, pie y topes. Si sabes lo que haces, **«Sin restricciones»** (al lado de «Enviar
     ahora») lo envía aunque el lint o los topes lo frenen: salta el lint, los topes diarios y
     anual, el bloqueo de emails gratuitos y el descarte, y lo apunta en el registro. Las bajas, los
     rebotes y las conversaciones cerradas no se saltan nunca.
   - **Seguimientos de un email preparado en la bandeja**: al enviarlo se crean los emails 2 y 3
     sin redactar, con su fecha (`sequence.days`, contada desde el envío). Salen en
     «Seguimientos» y se redactan en la ficha: «Redactar con IA» (`tools/followup_email.py`, lee
     lo ya enviado, la ficha y el análisis si lo hay) o a mano. Un seguimiento vacío no se envía
     nunca, ni sin restricciones. Las conversaciones enviadas antes de esto reciben sus huecos una
     vez, al arrancar la bandeja, con la fecha contada desde su email 1. Si un seguimiento sale
     tarde, el siguiente se corre para guardar su separación (nunca salen dos seguidos).
   - **Adjuntos**: cualquier email (el primero, los seguimientos o un mensaje libre) puede llevar
     archivos: PDF, imágenes, documentos de Office o LibreOffice, texto, CSV, ZIP o vídeo, hasta
     10 y 15 MB entre todos. Se guardan con el borrador (`<datos de la cuenta>/adjuntos/`), pasan
     al nuevo email 1 si lo vuelves a redactar y se descargan desde la ficha. En un primer
     contacto el lint avisa de que los adjuntos pueden ir a spam, pero no lo bloquea.
   - En cualquier conversación (ficha o hilo) puedes **escribir un mensaje libre**: eliges Para,
     asunto y firma. Con el asunto del hilo va como respuesta; con otro, como email nuevo. Mientras
     el negocio no haya contestado lleva el pie legal y cuenta para el tope anual
     (`limits.cold_max_per_year`, 3 por defecto por la LSSI).
   - **Ajustes**, con un menú lateral por bloques: **Prospección** (búsqueda y zonas, sectores,
     revisor y análisis), **Mensajes y envío** (objetivos, topes y calendario, firma),
     **Conexiones** (correo, inteligencia artificial y DataForSEO: las claves de la cuenta,
     cifradas; el menú marca lo que falta) y **Tu cuenta** (perfil, acceso). Lo que no son claves
     se guarda en `config/ibiza.yaml` y `config/outreach.yaml` sin perder sus comentarios:
     lote por defecto (`lot.limit`, `lot.max_api_calls`), zonas, revisor, modelos, sectores,
     topes, calendario, firma (texto y, si quieres, HTML: entonces el email sale también en HTML,
     como una carta con la letra de la firma, en una columna de su ancho) y **Mensajes**: los objetivos del primer
     contacto (qué cuenta y qué ofrece la IA; de serie, «Mejoras y boceto gratis») y cuál va por
     defecto, cada cuenta los suyos. En **Lotes** también puedes lanzar un
     lote o un revisor a medida sin tocar la configuración.

### Primer lote

1. `uv sync --extra render` y `uv run --extra render playwright install chromium`.
2. Abre la bandeja (`uv run python tools/prospecting_bot.py serve`), crea la cuenta principal con
   el enlace que escribe en su registro y pon en **Ajustes › DataForSEO** tu usuario y contraseña
   de la API (no las de la web). Desde la terminal y el cron, el bot usa lo que la cuenta
   principal tenga ahí.
3. Comprueba gratis que las categorías del perfil existen y busca otras si hace falta:

   ```bash
   uv run python tools/prospecting_bot.py categories --check
   uv run python tools/prospecting_bot.py categories --search consult
   ```

4. Lanza el lote (o pulsa «Lanzar lote» en la bandeja):

   ```bash
   uv run --extra render python tools/prospecting_bot.py run
   ```

   Entra en <http://127.0.0.1:8765>. A la izquierda, la navegación (con lo enviado hoy frente
   al tope diario y lo pendiente de cada sección); arriba, la ruta y un buscador de negocios:

   | Sección | Qué hay |
   |---------|---------|
   | **Hoy** | Lo que toca hacer, por urgencia: respuestas sin contestar, seguimientos que vencen, borradores listos, dudosos del revisor, recordatorios de «ahora no». Las cifras de los últimos 30 días (respuestas, interesados, rebotes, bajas) y el embudo por fases. |
   | **Prospectos** | Lista y panel lateral: eliges un negocio y a la derecha ves su puntuación desglosada, el veredicto del revisor IA, el contacto, el siguiente paso, tu decisión y las capturas, sin perder la lista. La barra del embudo filtra por fase; además hay filtros por etapa, sector, web y email, búsqueda y orden. |
   | **Para enviar** | Primeros emails listos para revisar y enviar. |
   | **Seguimientos** | El siguiente email (2 o 3) de cada secuencia en marcha: vencidos, de hoy, de los próximos 7 días y más adelante, también los aún sin redactar. Y los recordatorios de «ahora no». |
   | **Conversaciones** | Lista de hilos a la izquierda y la conversación a la derecha: los mensajes, un cuadro para escribir, «Sugerir respuesta con IA» y los estados (interesado, ahora no, ganado, baja...). |
   | **Enviados** | Registro de todo lo enviado. |
   | **Lotes** | Lanzar procesos, el modelo que usa cada papel (y de dónde sale), la cola de análisis, los lotes del bot y los últimos eventos. |

   En la ficha de cada negocio: el revisor IA (a favor y en contra), la secuencia editable con el
   botón **Enviar ahora**, el análisis completo, el historial y, al lado, los datos, los emails
   encontrados (con su fuente), el desglose de puntos y las capturas. **Analizar a fondo** lanza
   el análisis de cualquier ficha a mano.

Para un primer lote pequeño: `run --sector agencias --sector consultoras --limit 10
--max-api-calls 8 --no-analyze`. Desde Claude Code también puedes usar `/autopilot`.

### Análisis completo automático

- Se encola cuando el revisor IA dice `analizar` (hasta `reviewer.max_auto_analyses_per_day`
  al día) o cuando pulsas **Analizar a fondo** en la bandeja, y se procesa hasta
  `autopilot.max_analyses_per_lot` (3; 0 = sin tope, hasta vaciar la cola) por ejecución del `worker`. Usa tu sesión de Codex o de
  Claude Code (`autopilot.model`) y el presupuesto de DataForSEO de `deep_analysis` en
  `config/scoring.yaml`. Al terminar, la secuencia aparece en **Para enviar**.
- En **Lotes → Ver la cola** puedes seguir los pasos guardados. Si un análisis falla, puedes
  saltarlo y continuar con los pendientes o reintentarlo primero aprovechando los resultados
  que ya se guardaron. El reintento cuenta en el máximo de análisis por ejecución.
- Corre con permisos mínimos: solo escribe en `prospects/`, solo ejecuta los scripts del repo,
  puede usar DataForSEO y no tiene acceso libre a la red. Lo demás se deniega y queda anotado
  como limitación. Si quieres darle más (por ejemplo, los scripts de claude-seo), añádelo a
  `autopilot.extra_allowed_tools`.
- La ficha de Google que devuelve DataForSEO se guarda como `raw/gbp.md` del prospecto, así
  que el análisis la usa como evidencia.
- El análisis no necesita ninguna clave de API: usa tu sesión. Las claves de la cuenta (Anthropic,
  OpenAI, DataForSEO, correo) no se le pasan; con Claude Code, DataForSEO lo usa a través de su MCP.
- Ver qué se lanzaría sin ejecutar nada: `prospecting_bot.py analyze --dry-run`. Repetir uno
  fallido: `prospecting_bot.py analyze --retry <id>` (el id sale en la bandeja).
- **Con Codex** (el valor por defecto, `autopilot.model: codex-cli/gpt-6-luna`, y
  `autopilot.effort`): Codex lee `CLAUDE.md`, el comando `/analyze` y las skills y hace el mismo
  trabajo, con estas diferencias:
  - **Fase 2**: no tiene claude-seo ni el MCP de DataForSEO, así que el bot pide los datos antes
    de lanzarlo (`tools/seo_data.py`) y los deja en `raw/seo/`: el modelo del Revisor IA elige
    hasta 6 keywords (servicio + zona y, si es turístico, en inglés), y se piden su volumen y
    dificultad, la SERP de cada una y los backlinks del dominio y de los 2 competidores que más
    se repiten (sin portales ni directorios). Siempre España y español, con los topes de
    `deep_analysis` (12 peticiones y 1 € por prospecto). `raw/seo/fetch_log.json` dice qué se
    pidió, por qué, lo que costó (lo que devuelve la API) y qué falló. Se pide antes de saber el
    potencial, así que también se paga en los que salen bajos; para apagarlo,
    `deep_analysis.prefetch_with_codex: false`. Si tu plan de DataForSEO no incluye un endpoint
    (p. ej. backlinks), el resto sale igual y la falta queda anotada.
  - Corre en el sandbox de Codex con escritura solo en `prospects/` y `pipeline/` y red para la
  descarga pasiva, las reglas de `.codex/rules/passive.rules` le prohíben los escáneres, y el
  mismo hook de observación pasiva de Claude (`.codex/hooks.json`) le bloquea los envíos de
  formularios y la lectura de `.env` y de las sesiones. Antes de cada análisis se comprueba que `.codex/hooks.json`
  solo tiene ese hook; si cambia, no se lanza.

### Modelos por papel

Cada papel se elige en la plataforma (**Ajustes › Inteligencia artificial**, que escribe en
`config/`) como «proveedor/modelo». Manda solo eso: las antiguas variables
`PROSPECTING_<PAPEL>_PROVIDER`, `_MODEL` y `_EFFORT` ya no se leen (si siguen en el entorno, la
bandeja avisa al arrancar). Proveedores: `claude-cli` y `codex-cli` (la sesión del servidor, sin
clave: la cuenta principal siempre y las demás solo si ella se lo permite en «Cuentas») y
`anthropic` u `openai` (API, con su clave en esa misma página). La sección **Lotes** de la bandeja
muestra lo que está en uso y de dónde sale.

| Papel | Configuración | Vacío | Proveedores |
|-------|---------------|-------|-------------|
| Revisor IA | `reviewer.model` en `config/ibiza.yaml` | `codex-cli/gpt-6-luna` | los cuatro |
| Análisis completo | `autopilot.model` y `autopilot.effort` en `config/ibiza.yaml` | `codex-cli/gpt-6-luna` | `claude-cli`, `codex-cli` |
| Redactar y sugerir respuestas | `writer.model` en `config/outreach.yaml` | `claude-cli/sonnet` | los cuatro |
| Valoración visual | `vision.model` en `config/ibiza.yaml` | sin valoración | los cuatro |

Con `codex-cli`, el razonamiento es `low` para Revisor IA y Valoración visual, `medium` para
redactar y `autopilot.effort` para el Análisis completo.

**Claude Code en el contenedor**: la imagen lo trae (para `claude-cli`). Para que use tu
suscripción, monta `/root/.claude` y entra una vez con `claude` desde la terminal del contenedor,
o pega el token que da `claude setup-token` en Ajustes › Inteligencia artificial (solo lo ve y lo
pone la cuenta principal).

Para comparar revisores con tus propias decisiones: `prospecting_bot.py review --calibrar
--modelo codex-cli/gpt-6-luna`.

### Fuentes, límites y evaluación visual

- `--max-api-calls` (45 por defecto) limita las peticiones de pago a DataForSEO: búsquedas de
  fichas y búsquedas de la web de quien no la tiene en la ficha. El listado de categorías es
  gratis. La salida del lote indica las peticiones y el coste que devuelve la API.
- `--limit` (45) limita las webs revisadas por lote; las fichas fuera de perfil no cuentan.
- **Sin web propia** significa que la búsqueda por nombre y localidad no encontró un dominio
  verificable. **Web por confirmar** cubre dominios dudosos y webs que bloquean la lectura.
- Las capturas y las reglas locales detectan problemas medibles de móvil y señales de
  antigüedad. Para puntuar también estética, claridad y llamadas a la acción a partir de las
  capturas, pon en `vision.model` un modelo que acepte imágenes: `claude-cli/haiku` o
  `codex-cli/gpt-6-luna` usan tu sesión; `anthropic/...` u `openai/...` usan la API y su clave.
  El proveedor es uno solo de esos cuatro nombres, no una lista. Envía las capturas públicas
  (dos por web revisada) a ese proveedor. Sin esto, el bot funciona igual con las reglas locales.
- Sin DataForSEO: `run --csv inbox/urls.csv` (columnas `name,url,gbp` y, si las tienes,
  `town,sector,address,reviews,category,phone`). Con `--search-missing` busca las webs que
  falten. `--refresh` vuelve a evaluar lo pendiente.

### Correo: enviar y leer respuestas

1. Usa un **dominio o subdominio secundario** para la prospección (por ejemplo,
   `impablo.es` o `hola.impablo.dev`) con su propio buzón, y configura **SPF, DKIM y DMARC** en
   el DNS (tu proveedor de correo te da los registros). Si algo sale mal, la reputación que
   sufre no es la del dominio principal. Si es nuevo, caliéntalo 3-4 semanas con pocos envíos.
2. En la bandeja, **Ajustes › Correo** → «Tu buzón»: remitente (p. ej.
   `Pablo Diez <hola@impablo.dev>`), servidor SMTP, seguridad (`ssl` o `starttls`), usuario y
   contraseña y, para leer respuestas, el servidor IMAP. Con «Carpeta de enviados» guarda una
   copia en Enviados. Las contraseñas pueden llevar tildes o eñes: el login va en UTF-8.
3. **Prueba primero en modo prueba**: en esa misma página, «Mandar todo a» tu email y todos los
   envíos van a ti, con una nota de a quién iban. Vacíalo cuando el flujo te convenza.

**Varios buzones** (hasta 5): en Ajustes › Correo, «Añadir otro buzón». Cada buzón tiene su
propio servidor, usuario y contraseña. Las conversaciones nuevas salen del buzón activo que menos ha
enviado hoy (o del que elijas en «Desde» antes del primer email) y cada conversación sigue
siempre desde el suyo. En Ajustes › Correo se ve cada buzón (lo enviado hoy, sus
conversaciones abiertas y si lee respuestas) y se **pausa**: un buzón pausado no empieza
conversaciones nuevas, pero sigue enviando y leyendo las que ya tiene. La bandeja lee las
respuestas de todos los buzones con IMAP. Los topes diarios cuentan todos los buzones juntos.

Los emails salen en texto plano, sin seguimiento de aperturas ni de clics (se mide la
respuesta), con cabecera `List-Unsubscribe` y un pie con de dónde sale la dirección y cómo
darse de baja. Topes diarios en [config/outreach.yaml](config/outreach.yaml) (15 primeros
contactos, 30 en total). Una baja o un rebote bloquean esa dirección para siempre. Si los
rebotes pasan del 2 %, «Hoy» avisa en rojo.

La bandeja lee el buzón sola cada 15 minutos mientras está en marcha (`replies.sync_minutes`,
en Ajustes › Envío; 0 = solo con «Leer respuestas» en Lotes, o con `sync`). Guarda solo lo que
responde a tus envíos, también si llega desde otra dirección del mismo dominio del negocio (no
Gmail y parecidos, ni boletines), y clasifica cada mensaje: respuesta (para la secuencia), baja
(bloquea), rebote (bloquea y cierra), ausencia (aplaza los seguimientos 7 días) o cambio de
dirección («info@ ya no se usa, escribid a...»: para los seguimientos, marca la vieja como
obsoleta, guarda la que proponen como contacto y lo avisa en «Hoy»; escribirles lo decides tú,
como primer contacto y con el pie legal).

### Ejecución programada (cron)

En Linux o WSL. Sustituye las rutas. Lote los lunes a las 09:00, cola de análisis cada hora
de 9 a 20 y buzón cada 15 minutos en horario laboral (la línea del buzón sobra si la bandeja
está siempre en marcha: ya lo lee ella):

```cron
0 9 * * 1    cd /ruta/al/proyecto && /ruta/a/uv run --locked --extra render python tools/prospecting_bot.py run >> pipeline/review-lotes.log 2>&1
30 9-20 * * * cd /ruta/al/proyecto && /ruta/a/uv run --locked python tools/prospecting_bot.py worker >> pipeline/review-lotes.log 2>&1
*/15 8-21 * * * cd /ruta/al/proyecto && /ruta/a/uv run --locked python tools/prospecting_bot.py sync >> pipeline/review-sync.log 2>&1
```

Usan las claves y el correo de la cuenta principal (Ajustes › Conexiones); con `--cuenta EMAIL`,
los de esa cuenta.

El bot guarda por dónde va cada búsqueda, así que cada semana trae fichas nuevas, y conserva
tus decisiones aunque vuelva a encontrar el mismo negocio. Mientras queden `lot.discover_below`
fichas o más sin revisar (100 por defecto), el lote no busca nuevas: revisa las que ya hay,
empezando por las que más puntúan sin mirar la web. `run --discover` o `--no-discover` mandan
sobre esa regla. Nada de esto envía emails: solo se
envían desde la bandeja, con el botón.

Otros subcomandos: `review` (pasa el revisor IA a lo ya puntuado; `--lead ID` para una ficha),
`rescore` (recalcula la puntuación sin red), `analyze --lead ID` (análisis completo de una
ficha).

### Cuentas

La bandeja pide entrar con email y contraseña, y cada cuenta solo ve lo suyo: sus prospectos,
conversaciones, capturas, zonas, sectores, lotes, firma, perfil, claves y correo.

- **Todo se configura en la bandeja**, también en la cuenta principal: sus claves de DataForSEO,
  Anthropic u OpenAI, sus buzones y el modo prueba van en Ajustes › Conexiones, cifrados. Las
  variables de entorno ya no se leen. Si venías de un `.env`, arranca la bandeja una última vez
  como antes (`uv run --env-file .env python tools/prospecting_bot.py serve`, o con las variables
  puestas en Coolify): con la cuenta principal creada, lo que tuviera se pasa una sola vez a sus
  Ajustes (sin pisar nada) y lo dice en el registro. Desde entonces puedes borrar el `.env` y
  quitar esas variables.
- **Cuenta principal** (la tuya). Usa `pipeline/review/` y `config/`. Es la única con análisis
  completo, siempre puede usar claude-cli y codex-cli, y administra las demás en «Cuentas». Se
  crea con el enlace de un solo uso que la bandeja escribe en su registro al arrancar
  (`/configurar?clave=...`) o con `uv run python tools/prospecting_bot.py cuentas principal tu@email`.
- **Las demás cuentas** se registran solas en `/registro` (si el registro está abierto: se cierra
  en «Cuentas»). Empiezan con la configuración neutra de [config/cuenta/](config/cuenta/) (sin
  zonas) y ponen en Ajustes › Conexiones su DataForSEO, su clave de Anthropic u OpenAI y sus
  buzones. Lo que gastan lo pagan ellas y nunca ven tus claves. Por ahora tienen lotes, revisor IA
  y «Redactar con IA», pero no el análisis completo. Sus datos van en `pipeline/cuentas/<id>/`.
- **claude-cli y codex-cli para otras cuentas**: en «Cuentas», la cuenta principal (y solo ella)
  marca «Permitir» en las que quiera. Esas cuentas usan entonces tu sesión de Claude Code y Codex
  del servidor (tu suscripción) para el revisor IA y para redactar, sin ver nunca tu token. Ahí
  mismo decides si el registro está abierto y cuántos lotes o revisiones de las demás cuentas van
  a la vez.
- **Claves**: se cifran con `TANDEM_DATA_KEY` o, si no la defines, con
  `pipeline/cuentas/.clave-datos`. Haz copia de esa clave junto con los datos: sin ella las
  claves guardadas no se pueden leer (habría que volver a ponerlas).
- **Desde la terminal**: `cuentas lista`, `cuentas admin EMAIL [--quitar]`,
  `cuentas desactivar|activar EMAIL`, `cuentas contrasena EMAIL` y `cuentas clave`. Para el cron
  de otra cuenta, `--cuenta EMAIL` antes del subcomando (`--cuenta ana@x.es run`): usa sus datos,
  su configuración y sus claves.
- **En producción** (HTTPS detrás de Coolify o Traefik), solo estas variables, que son del
  servidor y no de ninguna cuenta (en Coolify, en sus variables de entorno):
  - `TANDEM_TRUSTED_HOSTS`: tu dominio sin `https://` (varios, separados por comas).
  - `TANDEM_SECURE_COOKIE=1`: la cookie de sesión solo viaja por HTTPS.
  - `TANDEM_PROXY=1`: la IP real de cada visitante detrás del proxy (para el límite de intentos).
  - `TANDEM_HOST` (la imagen ya pone `0.0.0.0`) y, opcional, `TANDEM_DATA_KEY` (ver «Claves»).

  Las sesiones se firman con `pipeline/cuentas/.clave-sesion`, que se crea sola: un reinicio no
  cierra ninguna (`TANDEM_SECRET_KEY` ya no hace falta).
- **Datos en el contenedor**: monta `/app/pipeline`, `/app/prospects` y `/app/config` (Ajustes
  escribe ahí), y `/root/.codex` y `/root/.claude` para las sesiones de Codex y de Claude Code. Sin
  volúmenes, cada despliegue lo borra.
  Con `config/` montado, los archivos nuevos de `config/` del repo (p. ej. `briefing.yaml`) llegan
  solos: la imagen guarda una copia en `/opt/tandem-config` (`TANDEM_CONFIG_BASE`) y, al arrancar,
  copia a `config/` los que falten, sin pisar ninguno. Los cambios en archivos que ya están en el
  volumen sí hay que pasarlos a mano (o desde Ajustes).
  La imagen trae Codex. O entras una vez desde la terminal del contenedor con
  `codex login --device-auth`, o pones en `/root/.codex/config.toml` un `model_provider` que
  apunte a tu proxy (p. ej. OpenCodex, con su clave en la variable de `env_key`). Si el proxy usa
  una CA propia, monta su `.crt` en `/usr/local/share/ca-certificates/`.
  La imagen trae también Claude Code (lo usa «Redactar y sugerir respuestas», `claude-cli/sonnet`
  por defecto). Con `/root/.claude` montado, abre la terminal del contenedor, lanza `claude`, escribe
  `/login`, abre el enlace en tu navegador y pega el código. La imagen pone
  `CLAUDE_CONFIG_DIR=/root/.claude`, así que todo (también `.claude.json`) queda en el volumen. Sin
  volumen: `claude setup-token` en tu máquina y su token en Ajustes › Inteligencia artificial. Ninguno de los
  dos llega al análisis con Codex: el token se quita de su entorno y el hook bloquea leer los
  archivos de sesión. En el contenedor, Codex corre sin su sandbox
  (`TANDEM_CODEX_SANDBOX=container`): bubblewrap no puede crear espacios de nombres ahí y abrírselos
  debilitaría el contenedor. El hook y las reglas siguen bloqueando lo activo, y si un análisis toca
  esos archivos se restauran y el análisis no cuenta.

## Antes de usarlo en serio (revisa esto)

> [!WARNING]
> Lee esta sección antes de enviar emails reales.

- **Subcomandos de claude-seo**: de su README he podido confirmar `/seo audit`, `/seo page`,
  `/seo schema`, `/seo plan` y `/seo dataforseo ...`. Los de SEO local y maps no los he
  verificado. Ejecuta `/seo` para ver la lista real y ajusta
  `playbooks/claude-seo-integration.md`.
- **Código de localización de España** en DataForSEO: `2724`. Compruébalo en su endpoint de
  localizaciones y, si quieres, usa el de las Islas Baleares.
- **Emails en frío y la LSSI (importante)**: en España, el art. 21 de la LSSI exige
  consentimiento previo para enviar comunicaciones comerciales por email, también a empresas.
  Escribir a un email publicado por el negocio sin ese consentimiento es, en la práctica, una
  infracción leve (multa de hasta 30.000 €); mandar **más de 3 en un año** al mismo destinatario
  pasa a grave (art. 38.3.b, de 30.001 a 150.000 €). Por eso la secuencia tiene 3 emails como
  máximo, cada mensaje dice de dónde sale la dirección y cómo darse de baja, las bajas se
  respetan al instante y el volumen es bajo y enviado a mano. Esto reduce el riesgo, no lo
  elimina: no soy abogado, valídalo antes de escalar.
- **Datos personales (RGPD)**: se guardan solo emails publicados por el propio negocio, con la
  página y la fecha en que se encontraron (art. 14). Si alguien pregunta de dónde sacaste su
  email, la ficha lo dice.
- **Registro abierto**: si otras personas usan tu instalación, tú guardas sus datos y los de sus
  prospectos por cuenta de ellas (encargado del tratamiento). Antes de abrirlo a desconocidos,
  publica unas condiciones y una política de privacidad, y valida con alguien de confianza el
  texto que aceptan al registrarse. Hoy no se verifica el email de registro.

## Tests

```bash
uv run pytest
```

## Estructura

```text
branding/     logo, favicon, banners y brandboard
config/       profile.md, scoring.yaml, ibiza.yaml, outreach.yaml
playbooks/    criterios y conocimiento (SEO, Ibiza, seguridad, estilo de email)
templates/    informe, emails y bandeja
tools/        scripts deterministas y el bot
inbox/        entradas (urls.csv, capturas, textos pegados)
pipeline/     estado de los prospectos y CRM local (no se suben)
prospects/    un directorio por empresa con raw/, derived/ y outreach/ (no se sube)
```

---

<div align="center">

<img src="branding/favicon.svg" width="36" alt="">

<sub>Hecho en Ibiza · Solo observación pasiva de lo público · Evidencia o no existe</sub>

</div>
