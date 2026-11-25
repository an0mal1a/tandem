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
