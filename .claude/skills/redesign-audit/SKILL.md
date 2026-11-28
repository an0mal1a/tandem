---
name: redesign-audit
description: Valora si un negocio necesita web nueva: diseño antiguo, tecnología obsoleta, claridad del negocio (test de los 5 segundos), móvil, conversión y confianza. Úsala tras el triaje, o cuando el usuario pida "revisar si necesitan web nueva", "diseño antiguo" o "se entiende el negocio".
---

# Auditoría de renovación web (fase 1b, gratis)

Objetivo: dejar un veredicto con evidencia (`nueva`, `mejorar` o `mantener`) y los argumentos
para explicarlo en lenguaje de negocio. Criterios y formato: `playbooks/web-renewal.md`.
Requiere haber hecho antes `fetch.py` y `stack.py` del prospecto (skill `triage`).

## Pasos

1. **Medidas mecánicas** (sin tocar la web otra vez salvo las capturas):
   ```
   uv run python tools/legacy.py <slug>
   uv run python tools/firstscreen.py <slug>
   uv run --extra render python tools/screenshot.py <slug>
   ```
   - `legacy.py`: señales de diseño y tecnología antiguos y época estimada.
   - `firstscreen.py`: H1, texto de la primera pantalla, botones, contacto, confianza.
   - `screenshot.py`: capturas de escritorio y móvil y medidas de render. Es opcional: si
     falla (sin Chrome o sin playwright), sigue sin ellas, dilo en limitaciones y no puntúes
     con 2 o 3 lo que solo se puede ver (diseño, móvil) sin evidencia en HTML.
2. **Mira las capturas** con `Read`: `desktop-fold`, `mobile-fold`, luego `desktop-full` y
   `mobile-full`. Haz el test de los 5 segundos antes de leer el texto de la web.
3. **Pistas**: `uv run python tools/assess.py <slug> --hints`.
4. **Puntúa** las 10 dimensiones y escribe `prospects/<slug>/derived/assessment.json` con el
   formato de `playbooks/web-renewal.md`, incluyendo `business_lines` (¿se reconoce a primera vista
   cada línea de negocio?) e `identity_check` (¿la web cuenta lo mismo que la ficha de Google?,
   obligatorio si hay `raw/gbp.md`): puntuación, evidencia etiquetada, `counter_signals`
   (razones para NO vender web nueva) y `top_reasons` (máx. 5, frases de negocio).
5. **Valida y calcula**: `uv run python tools/assess.py <slug>`. Si da errores, corrige el
   JSON (citas que no existen, puntuaciones sin evidencia, diferencias con la pista sin nota).
   Guarda `renewal.json` y actualiza el pipeline (`renewal` y `renewal_score`).
6. **Informe**: vuelca el resultado en la sección 6 ("¿Necesitan web nueva?") de `analysis.md` (plantilla
   `templates/report.md`), con la tabla de dimensiones y las razones a favor y en contra.

## Reglas

- Observación pasiva: las capturas solo cargan la home como un visitante; sin clics, sin
  formularios, sin banners aceptados.
- Un problema de nivel 2 o 3 sin evidencia vista no vale. No describas una captura que no
  hayas abierto.
- Un hueco gris, un icono de archivo roto, una imagen vacía o «loading...» en la captura no
  prueba nada por sí solo: el navegador de las capturas no reproduce vídeos (Vimeo, YouTube,
  `<video>`) ni siempre dispara la carga diferida (`data-src`, `loading="lazy"`). Antes de darlo
  por fallo, búscalo en `raw/` (el recurso no existe, la URL falla o no hay nada que cargar).
  Si es un vídeo o una carga diferida, no es un fallo y no va al email.
- Las medidas de `render.json` son de laboratorio: no las cites como Core Web Vitals reales.
- Tecnología vieja no es un fallo de seguridad. Los hallazgos de seguridad van a la sección 8
  y no se usan como argumento comercial.
- Sé honesto con `counter_signals`: si la web está bien, el veredicto es `mantener` y se dice.
