# Ángulos de venta: del hallazgo a la frase

Cómo convertir lo que sale del análisis en algo que un dueño de negocio entienda y quiera
resolver. Se usa al escribir el email (`outreach-writer`) y al rellenar `top_reasons` en
`assessment.json`.

## Cada caso es distinto: compón el mensaje con lo que haya

Un negocio rara vez tiene un solo problema. Lo normal es una web antigua, difícil de recorrer
y, además, con una parte del negocio que no se ve. El email lo cuenta entero pero ordenado, con
los problemas que de verdad tiene ESA web, y la solución responde a cada uno.

### Paso 1. Reúne los problemas que sí tiene

Del análisis (`renewal.json`, `assessment.json`): dimensiones con puntuación 2 o 3,
`business_lines` con `visible` distinto de `yes` e `identity_check` con `match` distinto de
`yes`. Descarta lo que no sea cierto o no esté respaldado. No rellenes con problemas que no hay.

### Paso 2. Tradúcelos a lo que ve su cliente

| Problema del análisis | Cómo se dice | Cuándo |
|-----------------------|--------------|--------|
| Una línea de negocio no se reconoce | "la parte de restaurante apenas se nota" / "la carta queda escondida" | `business_lines` con `no` o `partial` |
| La web y Google no coinciden | "en Google aparecéis como X, pero la web habla de Y" | `identity_check.match` `no` o `partial` |
| No es intuitiva | "cuesta orientarse: hay que buscar dónde reservar" | `usability` ≥ 2 |
| Se ve antigua | "se ve de hace años" / "transmite menos calidad que lo que ofrecéis" | `visual_design` ≥ 2 |
| El móvil | "en el móvil se ve la web de escritorio en pequeño" / "se corta" | `mobile` ≥ 2 |
| Sin contacto o reserva claros | "no hay un botón claro para reservar o llamar" | `conversion` ≥ 2 |
| Falta de idiomas | "vuestras reseñas son de gente de fuera y la web solo habla español" | reseñas en otros idiomas y web en uno solo |
| Sin confianza visible (opiniones, equipo) | "no se ve quiénes sois ni lo que dicen de vosotros" | `trust` ≥ 2 |

### Paso 3. Elige hasta 3 y ordénalos

- **Máximo 3 problemas nombrados.** Con más, agrupa los parecidos ("antigua y difícil de
  recorrer" cubre diseño y usabilidad) o deja fuera los menos visibles.
- **Orden:** primero lo más propio de ese negocio (una línea que no se reconoce, la web distinta
  de Google), después lo que se nota al navegar (cuesta orientarse, antigua), y por último lo
  menor (móvil, idiomas). Si domina uno claramente, abre con él.
- **Encadénalos en una frase o dos**, con ritmo natural: "se ve de hace años, cuesta orientarse
  y la parte de restaurante apenas se nota". No hagas una lista.

### Paso 4. La solución responde a cada problema, en el mismo orden

Lo que haces tú es la imagen espejo del diagnóstico. Si nombraste tres problemas, la frase de
solución cubre esos tres y ninguno más.

| Problema nombrado | Solución espejo |
|-------------------|-----------------|
| Antigua | "una web actual" |
| Cuesta orientarse | "fácil de recorrer" / "reservar en un toque" |
| La parte X no se ve | "con X a la vista desde la primera pantalla" |
| Web distinta de Google | "que cuente lo mismo que contáis en Google" |
| Móvil | "que se vea bien en el móvil" |
| Sin contacto claro | "con el botón de reservar o llamar donde se vea" |
| Idiomas | "en los idiomas de vuestros clientes" |

### Casos tipo

| Caso | Diagnóstico | Solución |
|------|-------------|----------|
| Antigua + difícil de recorrer + restaurante escondido | "se ve de hace años, cuesta orientarse y la parte de restaurante apenas se nota" | "una web actual y fácil de recorrer, con el restaurante y la reserva a la vista desde la primera pantalla" |
| Antigua + móvil roto | "se ve de hace años y en el móvil aparece la versión de escritorio en pequeño" | "una web actual que se vea y funcione bien en el móvil" |
| Web moderna, pero una línea escondida | "la web está bien, pero la parte de talleres no se encuentra" | "ponerla a la vista sin tocar lo demás" (y valora si hace falta web nueva) |
| Web distinta de Google | "en Google sois una clínica de estética y la web habla de masajes" | "una web que cuente lo mismo que contáis en Google" |
| Sin contacto + antigua | "no hay un botón claro para reservar y la web se ve de hace años" | "una web actual con la reserva a un toque" |

Si el análisis dice `mantener` y solo hay una línea escondida o una mejora puntual, no se
vende web nueva: se escribe de esa mejora concreta.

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
