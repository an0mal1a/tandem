# Ángulos de venta: del hallazgo a la frase

Cómo convertir lo que sale del análisis en algo que un dueño de negocio entienda y quiera
resolver. Se usa al escribir el email (`outreach-writer`) y al rellenar `top_reasons` en
`assessment.json`. Una sola idea principal por email.

## Orden de preferencia de ángulos

Elige el primero que sea cierto y esté respaldado en el análisis.

| # | Ángulo | Cuándo | Frase base (adáptala con su nombre y su caso) |
|---|--------|--------|------------------------------------------------|
| 1 | **Una línea de su negocio no se reconoce** | `business_lines` con `visible: no` o `partial` (por ejemplo, tienen restaurante y en la web no se ve) | "En Google sois restaurante, pero al entrar en la web cuesta darse cuenta: la carta queda escondida." |
| 2 | **La web dice una cosa y Google otra** | `identity_check.match` = `no` o `partial` | "En Google aparecéis como X, pero la web habla de Y: quien llega desde Google no sabe si está en el sitio correcto." |
| 3 | **No es intuitiva** | `usability` ≥ 2 | "Cuesta encontrar cómo reservar / dónde está la carta: hay que buscarlo." |
| 4 | **Se ve de hace años** | `visual_design` ≥ 2 | "La web transmite menos calidad que lo que ofrecéis." |
| 5 | **El móvil** | `mobile` ≥ 2 | "En el móvil se ve la web de escritorio en pequeño / se corta." |
| 6 | **Sin forma clara de contactar o reservar** | `conversion` ≥ 2 | "No hay un botón claro para reservar o llamar." |
| 7 | **Falta de idiomas** | clientes de fuera (ficha de Google con reseñas en inglés o alemán) y web en un solo idioma | "Vuestras reseñas son de gente de fuera y la web solo habla español." |

Los ángulos 1 y 2 son los más fuertes porque el dueño los comprueba en un segundo y duelen:
le pagan a Google por ser visible y la web desaprovecha la visita.

## Cómo decirlo

Regla: describe lo que le pasa a SU cliente, no lo que falla en la web.

| No (técnico) | Sí (venta) |
|--------------|------------|
| "La home no tiene H1 ni texto, solo imágenes" | "Al entrar solo se ven fotos y no se entiende qué ofrecéis" |
| "No es responsive" | "En el móvil se ve la web de escritorio en miniatura" |
| "Las FAQ tienen texto de relleno" | "Las preguntas frecuentes están sin rellenar" |
| "WordPress 4.9 sin actualizar" | (no se menciona: ya se verá si hay que migrar) |
| "Sin CTA de reserva" | "No hay un botón claro para reservar" |
| "Mejoraría vuestro SEO" | "Os encontrarían más clientes" (solo si hay base; mejor no prometer) |

## Qué ofrece Pablo (siempre como resultado)

- "Una web que se entiende en cinco segundos."
- "La carta (o los servicios) a la vista y reservar o llamar en un toque."
- "Un diseño actual que haga justicia a lo que ofrecéis."
- "Hecha a medida por alguien de aquí, que os conoce y está cerca."

Nada de promesas de ventas ni de posicionamiento ("saldréis los primeros", "+30% reservas").

## El siguiente paso (oferta de entrada)

Por defecto: **boceto gratis de la página de inicio**. Está definido en `config/profile.md`.
Es mejor que "mini-informe" o "llamada": el dueño ve su web nueva en vez de leer críticas, y
con el boceto delante la conversación es sobre precio y plazo, no sobre si lo necesita.

Alternativa si el negocio es pequeño o muy ocupado: "¿os viene bien que os llame 10 minutos?".
Solo una de las dos por email.

## Reglas de honestidad

- "Os encontré en Google" solo si hay ficha de Google leída (`raw/gbp.md`) o la han
  mencionado. Si no, "Me topé con vuestra web".
- Cada observación del email tiene respaldo en `analysis.md`, pero el respaldo no se pone en el
  cuerpo: va en las notas internas del borrador.
- Si el análisis dice `mantener` (la web está bien), no se escribe para vender web. Si hay otra
  necesidad real (reservas, idiomas), se escribe sobre esa y no sobre la web.
- Si el único hallazgo es de seguridad, no es un email de venta: `/disclose`.

## Cuándo enviar

Fuera de su pico de trabajo. Mira en el análisis si hay campaña o temporada en marcha y
recomienda una fecha (por ejemplo, un restaurante en plena campaña de Navidad responde mejor
pasado el 7 de enero). Antes de enviar, vuelve a mirar la home por si ha cambiado.
