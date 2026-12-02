# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Pablo Diez, autónomo en Ibiza que vende desarrollo de software y webs a medida, es el usuario
principal. Abre la bandeja cada día un rato: mira «Hoy» (respuestas, seguimientos, borradores
listos), contesta a quien ha respondido, revisa y envía los primeros emails y decide los
dudosos del revisor IA.

Otras personas que venden servicios parecidos en otras zonas pueden crearse una cuenta: ven solo
lo suyo, configuran su zona, sus sectores y su firma, y ponen sus propias claves y su correo.
Todavía no tienen el análisis completo.

## Product Purpose

Quitarle a Pablo el trabajo que le da pereza: buscar negocios, decidir cuáles merecen la pena,
analizarlos y escribirles, y no perder ningún seguimiento. El bot descubre fichas, descarta las
que no encajan, escanea la web, puntúa, pasa un revisor IA barato y analiza a fondo lo aprobado.
La bandeja lleva el resto: envío por SMTP con un botón, seguimientos programados, respuestas
leídas por IMAP y el estado de cada conversación. El éxito es una respuesta, y que nadie se
sienta ofendido por un email.

## Positioning

Herramienta interna, no un producto. Su diferencia es el criterio: cada puntuación se explica
(sector, actividad, hueco digital, contacto) y cada afirmación del análisis lleva evidencia.

## Operating Context

- Cron: lote semanal (`run`), cola de análisis (`worker`) y buzón (`sync`).
- Bandeja local en `http://127.0.0.1:8765` (Flask), solo en su equipo: SaaS claro, suave y
  compacto (referencias: Warmbly y Linear), navegación lateral y lista con panel lateral.
- Los emails solo salen cuando Pablo pulsa «Enviar». Ningún proceso automático envía.

## Capabilities and Constraints

- Servidor Flask + Jinja, sin JavaScript y con CSP estricta (`default-src 'none'`,
  `style-src 'self'`, `img-src 'self'`).
- Interfaz en español.
- Datos de terceros: la bandeja y las capturas viven en `pipeline/review/` y no se suben.
- Bandas de puntuación: Caliente ≥ 80, Templado ≥ 60, Frío, Fuera de perfil. El revisor IA
  mira desde 85.
- España: LSSI art. 21 y 38.3.b. Máximo 3 emails por secuencia, baja en cada mensaje, topes
  diarios y supresión permanente de bajas y rebotes.

## Evidence on Hand

- Perfil de cliente y propuesta por sector: `config/ibiza.yaml`.
- Perfil comercial de Pablo: `config/profile.md`.
- No hay casos, testimonios ni cifras de clientes: no se inventan.

## Product Principles

1. La decisión primero: puntuación, porqué y captura antes que el detalle.
2. Nada sin explicar: cada puntuación muestra de dónde sale.
3. Pocos y buenos: la bandeja enseña lo que merece la pena, el resto queda accesible pero
   fuera de la vista.
4. Nunca envía nada por su cuenta: el envío es siempre un clic de Pablo.
5. Nada que ofenda: errores probados, contados como hechos y sin juicios.

## Accessibility & Inclusion

Mantener lo que ya tiene: enlace para saltar al contenido, navegación y filtros con
`aria-current`, botones de decisión con `aria-pressed`, etiquetas ocultas para lectores de
pantalla, contraste AA (también en los textos de ejemplo) y foco visible.
