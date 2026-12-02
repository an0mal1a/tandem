# Cómo escribe Pablo por Instagram y Facebook

Todo lo de `playbooks/email-style.md` sigue mandando: nadie se tiene que sentir atacado, solo
hechos probados contados como circunstancia, sin juicios, sin cifras, sin jerga y sin
seguridad. Aquí está lo que cambia en un mensaje directo. Lo comprueba `tools/lint_email.py`, y
la bandeja no deja abrir el chat si hay algo que ofende o un enlace.

## Cuándo

- **El negocio no publica email ni móvil, pero enlaza su Instagram o su Facebook** desde su
  ficha de Google o desde su web. En ese caso es el canal que se propone. El orden lo decide
  `writer.channels` en `config/outreach.yaml` (por defecto email, WhatsApp y redes).
- O cuando Pablo elige «Redes» en la ficha.
- **Solo perfiles que el negocio publica como suyos** (ficha o web), o uno que Pablo pega
  después de comprobar a mano que es la cuenta del negocio. Nada de buscar perfiles, leer
  Instagram o Facebook con un programa ni escribir al perfil personal de un empleado. Las
  condiciones de Meta prohíben el acceso automatizado, y la herramienta no lo hace.

**Un solo mensaje y sin seguimientos.** Si no acepta la solicitud o no contesta, se deja. Las
redes limitan, y acaban bloqueando, las cuentas que escriben a desconocidos. Un segundo mensaje
en frío lo bloquea la bandeja (`limits.social_cold_max_per_year`).

## El toque distinto

Un mensaje directo no es un email corto ni un WhatsApp:

- **La primera línea es lo único que ven.** Un mensaje de alguien a quien no siguen cae en
  «Solicitudes de mensajes». Ahí solo se ve tu nombre, tu foto y el principio del texto, y con
  eso deciden si lo abren. Esa primera línea tiene que hablar de ellos, con algo suyo, concreto
  y verdadero (las reseñas, la carta, cómo se reserva), y no de ti ni de lo que vendes.
- **Tu perfil se presenta por ti.** Antes de contestar entran a ver quién eres. Por eso no
  hace falta abrir con «soy Pablo, hago webs»: basta con media frase después («soy Pablo, de
  Ibiza»). En WhatsApp, en cambio, hay que decirlo, porque no hay perfil que mirar.
- **De cuenta a cuenta.** Escribe como a un negocio de aquí al que sigues: «¡Hola!», de
  vosotros, frases cortas y buen rollo. Nada de «Estimados» ni de tono de anuncio.
- **Sin criticar sus redes.** Muchas veces las lleva un empleado o alguien de la familia, y lo
  va a leer. Los hechos que puedes señalar salen de su web o de su ficha (lo que está probado en
  `raw/` y `derived/`), nunca de cómo publican.
- **No digas que has visto sus publicaciones** si no las has visto. La IA nunca lo dice. Si
  Pablo ha visto de verdad algo concreto (la foto del arroz del domingo), lo puede añadir a
  mano; si no, no.

## Antes de escribir

Esto viene de la skill `cold-email` (LinkedIn y multicanal): primero el perfil, luego el
mensaje.

1. **Tu perfil es tu firma.** Escribe desde la cuenta con la que te presentas como
   profesional. Tiene que tener foto tuya, una bio que diga qué haces y dónde («Webs y
   programas a medida · Ibiza»), el enlace a impablo.dev y algún trabajo publicado. Un perfil
   vacío o personal hace que el mensaje parezca spam.
2. **Opcional, y solo si es sincero:** seguirles o darle a «me gusta» a algo reciente unos
   días antes. Nunca en masa ni con herramientas.

## Qué cambia respecto al email y al WhatsApp

| | Email 1 | WhatsApp | Redes |
|---|---|---|---|
| Longitud | 40-110 palabras | 15-60 | 12-55 (según el objetivo) |
| Primera línea | saludo al equipo | hola y quién eres | algo suyo (es lo único que se ve) |
| Quién escribe | la firma | media frase al principio | tu perfil; media frase después, opcional |
| Asunto | tres opciones | no hay | no hay |
| Pregunta | una, de sí o no | una, cerrada, al final | una, cerrada, al final |
| Lo que añade la bandeja | firma y pie legal | de dónde sale el número y «no vuelvo a escribiros» | «Si no os interesa, decídmelo y no vuelvo a escribiros» |
| Enlaces | no | no | no (bloquea) |
| Hashtags | — | — | no |
| Emojis | no | ninguno o uno | ninguno o uno |
| Cómo sale | «Enviar» (SMTP) | se abre con el texto puesto | se abre el chat y el texto se pega |

Con el objetivo «Venta directa» (`intro: true`) sí te presentas al empezar. Con «Mejoras y
boceto gratis» (el de serie) y «Venta directa», 20-55 palabras.

## Estructura (tres frases)

1. **¡Hola! y algo suyo**, concreto y verdadero, en lenguaje de su cliente.
2. **Lo que se puede mejorar** (uno o dos hechos probados, con el lugar exacto) o una idea
   concreta para su caso, y quién eres en media frase.
3. **Una pregunta cerrada**, de las que se contestan con un sí, con lo que ofrece el objetivo.
   Por defecto, el boceto: «¿Os preparo un boceto gratis, sin compromiso?».

No escribas la línea de «si no os interesa...»: la añade la bandeja (`sender.social_footer`).

## Cómo sale

La bandeja nunca envía mensajes por redes (regla 6 de `CLAUDE.md`):

1. En la ficha, «Abrir en Instagram» (o Facebook) abre el chat con su perfil (`ig.me/m/...` o
   `m.me/...`). Esas redes no dejan poner el texto en el enlace.
2. Debajo está el «Texto para pegar», con la línea final incluida. Haz clic dentro, Ctrl+A,
   Ctrl+C, pégalo en el chat y envíalo desde tu cuenta. Si cambias el texto, guarda antes.
3. Pulsa «Ya lo he enviado». Queda en el historial, cuenta en los topes y bloquea un segundo
   mensaje en frío a ese perfil.

Si contestan, la conversación sigue en la red y en la bandeja se marca cómo va («Interesado»,
«No le interesa», «Baja»...). Si no, «Sin respuesta» la cierra. **Una baja por cualquier canal
bloquea todos los del negocio**: email, móvil y perfiles.

Nada automático: ni bots, ni extensiones que envíen mensajes, ni programarlos.

## Legal

La LSSI (art. 21) pide consentimiento previo para las comunicaciones comerciales por medios
electrónicos, y un mensaje directo con una oferta probablemente entra. Es el mismo riesgo que
en WhatsApp. Por eso es un solo mensaje, a la cuenta de empresa que el propio negocio publica,
con una salida clara y sin insistir. Si preguntan de dónde has sacado su cuenta, la verdad: de
su web o de su ficha de Google. Esto no es asesoramiento legal: si dudas, consúltalo.

## Formato del archivo (análisis completo)

Sin email ni móvil y con perfil, el redactor deja solo el mensaje por redes:

```text
# Secuencia de contacto: Sa Punta

Canal: instagram
Objetivo: contacto
Para: https://www.instagram.com/sapunta/
Ángulo: la carta solo está en PDF
Lector: dueño que lleva la web él mismo

## Mensaje por redes
¡Hola! ...

---
## Notas internas (no se envían)
- «la carta de la web es un PDF» -> [V: raw/html/home.html "carta.pdf"]
- Perfil: [V: raw/html/home.html "instagram.com/sapunta"]
```

## Ejemplos (pasan el lint)

**Restaurante, carta en PDF** (hecho probado)

> ¡Hola! Vuestro arroz negro sale en casi todas las reseñas de Google, y la carta de la web es
> un PDF que en el móvil cuesta leer. Soy Pablo, de Ibiza: ¿os preparo un boceto gratis, sin
> compromiso, con la carta fácil de leer?

**Sin web, reservas por teléfono** (sin errores que señalar: algo bueno y una idea)

> ¡Hola! Tenéis muy buenas reseñas en Google y las reservas van por teléfono. Soy Pablo, hago
> webs y programas aquí en Ibiza, y os he preparado una idea para reservar desde el móvil.
> ¿Os la enseño?

**Taller, citas** (software a medida)

> ¡Hola! Muchas reseñas os recomiendan por lo rápido que dais cita, y en Google no sale cómo
> pedirla fuera de horario. Soy Pablo, hago programas a medida en Ibiza. ¿Os mando una idea en
> un vídeo corto?

**Venta directa** (te presentas primero)

> ¡Hola! Soy Pablo, hago webs y programas a medida en Ibiza. En vuestra web, reservar mesa es
> un formulario de once campos que desde el móvil cuesta rellenar. Os haría una reserva en dos
> pasos y os enseño un boceto sin compromiso. ¿Os lo mando?

**Así no**

> Hola!! 🙌🔥 Somos una agencia de marketing digital y vimos vuestro perfil, ¡nos encanta!
> #ibiza #webdesign Vuestra web se ve antigua, ¿os interesa una llamada? Mirad: impablo.dev

Falla en todo: dos emojis, la primera línea habla de ti, hashtags, un juicio («antigua»), un
enlace, pide una llamada y dice que ha visto su perfil sin decir nada concreto de él.
