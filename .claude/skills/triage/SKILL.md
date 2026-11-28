---
name: triage
description: Fase 1 del análisis de un prospecto (gratis). Úsala al analizar una URL, un dominio o una ficha de Google: descarga pasiva, detección de stack, señales on-page, puntuación y borrador de analysis.md.
---

# Triaje (fase 1)

Objetivo: entender qué es la empresa, en qué estado está su web y decidir si merece la pena
seguir, gastando lo mínimo. Todo es observación pasiva de páginas públicas.

## Pasos

1. **Crear el prospecto** (idempotente):
   `uv run python tools/new_prospect.py "<url o nombre>" [--name "..."] [--gbp "<enlace o archivo>"]`
   Devuelve JSON con el `slug`. Úsalo en todos los pasos siguientes.

2. **Descargar la web** (solo GET, con robots.txt y pausa entre peticiones):
   `uv run python tools/fetch.py <slug>`
   Guarda home, robots, sitemap, hasta 4 páginas internas y hasta 3 hojas de estilo propias
   en `raw/` (el CSS sirve para saber si el diseño es moderno). Si falla, mira
   `raw/fetch_log.json`. Una web que no carga o con certificado inválido es un dato, no un
   error: anótalo.

3. **Detectar stack y señales**:
   `uv run python tools/stack.py <slug>`
   Escribe `derived/stack.json` (tecnologías, señales on-page, hallazgos de seguridad
   pasivos) y el texto visible de cada página en `derived/text/`.

4. **Puntuar**:
   `uv run python tools/score.py <slug>`
   Escribe `derived/triage.json` con la puntuación de oportunidad técnica y su desglose.

5. **Ficha de Google (antes de la auditoría).** Si hay enlace, intenta leerla con WebFetch. Si no se puede (lo normal
   con Google Maps), pide al usuario que pegue el texto y guárdalo tal cual en `raw/gbp.md`.
   Extrae: categoría, valoración, nº de reseñas, recencia, idiomas de las reseñas, si el
   negocio responde, fotos, horarios, web enlazada y coherencia de nombre/dirección/teléfono
   con la web. Contexto de la zona en `playbooks/local-seo-ibiza.md`.
   Guárdala siempre en `raw/gbp.md`: la auditoría la compara con lo que cuenta la web
   (`identity_check`) y con las líneas de negocio visibles (`business_lines`).

6. **Valorar si necesitan web nueva.** Sigue la skill `redesign-audit` (diseño y tecnología
   antiguos, test de los 5 segundos, móvil, conversión, confianza). Deja
   `derived/renewal.json` con el veredicto `nueva|mejorar|mantener`. Es el criterio principal
   para decidir el potencial.

7. **Entender el negocio.** Lee `derived/text/home.txt` y las páginas internas. Resume:
   a qué se dedica, a quién vende, dónde, tamaño aparente, cómo gana dinero y qué quiere que
   haga el visitante. Cita con `[V: derived/text/home.txt "cita corta"]`.

8. **Decidir el potencial** (`bajo|medio|alto`) combinando:
   - veredicto de `renewal.json`: `nueva` empuja a alto, `mejorar` a medio y `mantener` a bajo
     (salvo que haya otro servicio claro: SEO local, reservas, software a medida),
   - puntuación de oportunidad de `triage.json` (margen de mejora técnico),
   - encaje de negocio con `config/profile.md` (tipo de cliente, sector, capacidad de pago
     aparente, actividad, señales de que les importa la web).
   Un negocio muerto o ya bien servido es `bajo` aunque la web puntúe alto. Explica la
   decisión en dos líneas.

9. **Registrar**:
   `uv run python tools/pipeline.py set <slug> status=triaged potential=<bajo|medio|alto>`

10. **Escribir `analysis.md`** con `templates/report.md` (secciones 1-4, 6, 7, 8, 9 y limitaciones;
   la 5 queda pendiente de la fase 2 salvo que potencial sea `bajo`, en cuyo caso se estima
   la dificultad con la rúbrica y se marca "sin datos de herramienta"). Toda afirmación con
   etiqueta `[V: ruta "cita"]`, `[D]` o `[N/V]`.

## Reglas

- Cero interacción activa: nada de rutas adivinadas, logins, formularios ni escaneos.
- Los hallazgos de `security_findings` van solo a la sección 8. Nunca como oportunidad
  comercial.
- No afirmes tecnologías o versiones que no estén en `derived/stack.json`.
- Una tecnología "no detectada" no es "no existe": dilo como limitación.
