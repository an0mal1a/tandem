# Ángulos de venta: del hecho probado a la frase que no ofende

Cómo pasar lo que sale del análisis a una frase que el dueño reconoce en un segundo y que no
le duele leer. Lo usan `outreach-writer`, el revisor IA (`angle`) y `assessment.json`
(`top_reasons`). Con los objetivos **boceto** (el de serie) y **venta directa** se pueden
encadenar hasta 3 problemas reales de esa web (ver «Cada caso es distinto»). Con **contacto
inicial**, una idea principal por email (la segunda va al email 2).

Cada ángulo necesita su prueba en `analysis.md` (`[V: ...]`: captura abierta, texto de
`derived/`, ficha de Google). Sin prueba no hay ángulo.

## Ángulos de web, por orden de preferencia

Elige el primero que sea cierto y esté probado.

| # | Ángulo | Prueba que hace falta | Frase base (hecho + circunstancia, sin juicio) |
|---|--------|-----------------------|-----------------------------------------------|
| W1 | **Una línea de su negocio no aparece** | `business_lines` con `visible: no/partial` | «En Google salís como restaurante, y en la web la carta aparece dentro del menú "Más". Suele pasar cuando la web se hizo antes de abrir el restaurante.» |
| W2 | **La web y Google cuentan cosas distintas** | `identity_check.match` = `no/partial` | «En Google aparecéis como escuela de vela, y la portada habla sobre todo de alquiler de barcos. Quien llega desde Google puede dudar de si está en el sitio correcto.» |
| W3 | **Lo importante queda lejos en el móvil** | captura `mobile-fold.png` abierta | «Al abrir la web en el móvil, el teléfono y el botón de reservar quedan debajo de varias fotos.» |
| W4 | **Cuesta encontrar cómo reservar o pedir precio** | `usability` ≥ 2, `ctas` vacío | «Para reservar hay que ir a Contacto y escribir un mensaje; no hay un botón que lo haga directo.» |
| W5 | **Restos de plantilla** | `placeholder_text` o texto de ejemplo visto | «En la página de preguntas frecuentes sigue el texto de ejemplo de la plantilla. Es de las cosas que se quedan cuando se monta todo con prisa.» |
| W6 | **Idiomas que piden sus clientes** | reseñas en otros idiomas + web en uno | «Muchas de vuestras reseñas están en inglés y la web solo en español.» |
| W7 | **La web transmite menos que el sitio** | `visual_design` ≥ 2 **y** fotos o reseñas que lo demuestren | «Las fotos de vuestra ficha lucen muchísimo más que las de la web.» Compara con lo suyo, nunca digas «anticuada». |
| W8 | **Sin web propia** | ficha sin web o solo redes | «Os encontré en Google y el enlace lleva a Instagram. Para quien quiere ver la carta y reservar sin abrir la app, una página propia sencilla lo pone fácil.» |

W1 y W2 son los más fuertes: el dueño los comprueba en un segundo y entiende que la visita
que le llega de Google se desaprovecha. W7 es el más delicado: úsalo solo comparando con algo
suyo que esté mejor.

## Cada caso es distinto: hasta 3 problemas (boceto y venta directa)

Un negocio rara vez tiene un solo problema. Lo normal es una web difícil de recorrer, con una
parte del negocio que no se ve y distinta de lo que dice Google. Con los objetivos `boceto` y
`venta`, el email lo cuenta entero pero ordenado, con los problemas que de verdad tiene ESA web,
y la solución (o el boceto que ofreces) responde a cada uno. Con `contacto` se mantiene un solo
hecho.

1. **Reúne los problemas que sí tiene.** Del análisis (`renewal.json`, `assessment.json`):
   dimensiones con puntuación 2 o 3, `business_lines` con `visible` distinto de `yes` e
   `identity_check` con `match` distinto de `yes`. Descarta lo que no esté respaldado. No rellenes
   con problemas que no hay: con uno solo, el email es más corto.
2. **Tradúcelos a lo que ve su cliente** (sin las palabras que el lint bloquea):

   | Problema del análisis | Cómo se dice |
   |-----------------------|--------------|
   | Una línea de negocio no se reconoce | «la parte de restaurante apenas se nota», «la carta queda escondida» |
   | La web y Google no coinciden | «en Google aparecéis como X, pero la web habla de Y» |
   | No es intuitiva (`usability` ≥ 2) | «cuesta orientarse: hay que buscar dónde reservar» |
   | Transmite menos que el sitio (`visual_design` ≥ 2) | «las fotos de la ficha lucen más que las de la web» |
   | El móvil (`mobile` ≥ 2) | «en el móvil se ve la web de escritorio en pequeño» |
   | Sin contacto o reserva claros (`conversion` ≥ 2) | «no hay un botón claro para reservar o llamar» |
   | Idiomas | «vuestras reseñas son de gente de fuera y la web solo habla español» |
3. **Elige hasta 3 y ordénalos.** Primero lo más propio del negocio (una línea que no se
   reconoce, la web distinta de Google), después lo que se nota al navegar y por último lo menor
   (móvil, idiomas). Encadénalos en una o dos frases con ritmo natural, no en lista.
4. **La solución es el espejo del diagnóstico**: una cosa por cada problema nombrado, en el mismo
   orden y ninguna más. Si dijiste «cuesta orientarse» y «el restaurante apenas se nota»:
   «una web fácil de recorrer, con el restaurante y la reserva a la vista desde la primera
   pantalla».

En las notas internas se anotan los problemas contados y los descartados, cada uno con su `[V: ...]`.

## Software a medida

Para los sectores cuyo `offer` empieza por `software` en `config/ibiza.yaml`, o cuando la web
está bien (`mantener`) pero se ve un proceso hecho a mano. Hablan de cómo trabajan con SUS
clientes, no del diseño.

| # | Ángulo | Prueba | Frase base | Pregunta (la única) |
|---|--------|--------|------------|---------------------|
| S1 | **Socio técnico en marca blanca** | Estudio que NO desarrolla (foto, vídeo, branding, eventos) y ofrece webs o «digital» a clientes | «Hacéis la imagen de muchos negocios de la isla. Cuando un cliente os pide algo que no sale de una plantilla, como reservas o un área privada, suele tocar buscar a alguien.» | «¿Os vendría bien tener a alguien de aquí para esos encargos, con vuestra marca?» |
| S2 | **Papeles por email** | Asesoría o despacho que pide documentos por email o formulario genérico | «Para mandaros documentos, el camino que se ve en la web es escribir al email general.» | «¿Os enseño un boceto de un área donde cada cliente sube lo suyo y ve cómo va su trámite?» |
| S3 | **El propietario no está en la isla** | Villas, limpieza o mantenimiento con clientes de fuera | «Trabajáis para propietarios que muchas veces están fuera de Ibiza.» | «¿Os enseño cómo verían cada servicio hecho, con fotos y fecha, sin tener que escribirles?» |
| S4 | **Reservar exige esperar** | Chárter, coches, escuelas o clínicas que reservan por WhatsApp o formulario | «Para reservar, el camino es escribiros y esperar respuesta.» | «¿Os preparo un boceto de cómo sería reservar y pagar desde la web?» |
| S5 | **No queda claro para quién trabajáis** | Consultora cuya portada no dice a quién ayuda | «En la portada se ve qué hacéis, pero no a qué tipo de empresa ayudáis.» | Oferta normal: boceto de la portada. |

Las agencias de diseño web, desarrollo o marketing digital son **competencia**: no se les
escribe (lo filtra el revisor IA).

## Del hallazgo técnico a la frase de cliente

| No (técnico o juicio) | Sí (hecho que ve su cliente) |
|-----------------------|------------------------------|
| «La web está anticuada» | «Las fotos de la ficha de Google lucen más que las de la web.» |
| «No es responsive» | «En el móvil la página se ve en pequeño y hay que ampliar para leer.» |
| «La home no tiene H1, solo imágenes» | «Al entrar solo se ven fotos y cuesta saber qué ofrecéis.» |
| «Sin CTA de reserva» | «No hay un botón para reservar; hay que ir a Contacto.» |
| «Las FAQ tienen lorem ipsum» | «En preguntas frecuentes sigue el texto de ejemplo de la plantilla.» |
| «WordPress 4.9 sin actualizar» | (no se menciona: es técnico y suena a seguridad) |
| «Estáis perdiendo reservas» | «Quien busca dónde cenar esa noche suele decidir con lo primero que ve.» |
| «Mejoraría vuestro SEO» | (no se promete: no lo puedes probar) |

## Qué ofrece Pablo (la oferta de la pregunta)

La decide el objetivo del mensaje (`objectives` en `config/outreach.yaml`; cada cuenta lo cambia
en Ajustes › Mensajes). Una por mensaje:

- **Boceto gratis y sin compromiso** (por defecto): «¿Os preparo un boceto gratis y sin
  compromiso de la portada, con la reserva a la vista?». Responde a lo que has contado: si
  dijiste que la carta no se lee en el móvil, el boceto es la carta legible en el móvil. En
  software, de la pantalla clave (área de clientes, reserva, parte de trabajo).
- **Vídeo corto**: «Grabé un vídeo de 2 minutos enseñando lo que vi en el móvil. ¿Os lo
  paso?» Solo si de verdad está grabado.
- **Notas**: solo si el objetivo lo pide (p. ej. `contacto`). Nunca «he apuntado unas cosas»
  como gancho de serie: suena a excusa para escribir y no dice qué ganan.

Nunca una reunión de media hora en el primer email.

## Reglas de honestidad

- «Os encontré en Google» solo si hay ficha leída (`raw/gbp.md`) o el piloto la trae.
- Todo lo que se dice tiene `[V: ...]` en las notas internas. Las deducciones `[D]` no se
  presentan como hechos («puede que», «suele»).
- Web bien hecha (`mantener`): no se vende web. Si hay un proceso de software probado, ángulo S;
  si no, no se escribe.
- Si lo único que hay es un fallo de seguridad: no es venta, es `/disclose`.

## Cuándo enviar

Martes a jueves por la mañana (la bandeja programa los seguimientos así). Fuera de su pico:
en plena temporada, un restaurante o un chárter responde peor; anota en las notas internas si
conviene esperar (por ejemplo, «mejor a partir de octubre»).
