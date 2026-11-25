# Estilo de los emails de contacto: vender, no auditar

El email no es un informe. Es una venta: que el dueño del negocio sienta "me están diciendo
algo que me cuesta clientes" y "este tío me lo arregla". Todo el análisis técnico se queda en
`analysis.md`; al email solo llega lo que un cliente nota con los ojos.

## Las 3 reglas que mandan

1. **Habla de lo que ve su cliente, no de lo que mide Pablo.** Solo observaciones que el
   dueño pueda comprobar en 10 segundos abriendo su web en el móvil: "no se ve dónde reservar",
   "la carta está escondida", "parece una web de hace años". Nada que requiera saber de
   webs para entenderlo.
2. **Cuenta lo que pierde y lo que gana, en su idioma:** reservas, mesas, clientes que
   llaman, imagen de calidad. Nunca "contenido", "enlaces", "SEO", "responsive", "plugin".
3. **Ofrece el siguiente paso más fácil de decir que sí:** un boceto gratis de cómo quedaría
   SU página de inicio (ver `config/profile.md`, "Oferta de entrada"). Es lo que más vende: lo
   ven, no lo imaginan.

## Estructura (90-150 palabras)

Cada web tiene SUS problemas: el email cuenta los que de verdad tiene, no uno genérico. Cómo se
eligen y se ordenan está en `playbooks/sales-angles.md`.

1. **Diagnóstico con SU nombre** (1 o 2 frases, hasta 3 problemas encadenados). Lo propio de su
   negocio primero (una parte que no se ve, la web distinta de Google), luego lo que se nota al
   navegar (cuesta orientarse, se ve de hace años). Con ritmo natural, no como lista: "se ve de
   hace años, cuesta orientarse y la parte de restaurante apenas se nota".
2. **Qué les cuesta** (1 frase): "quien os busca desde el móvil se va sin reservar".
3. **Qué hago yo**, como espejo del diagnóstico: una cosa por cada problema nombrado, en el
   mismo orden y ninguna más. Si dijiste antigua, difícil de recorrer y restaurante escondido:
   "una web actual y fácil de recorrer, con el restaurante a la vista desde la primera pantalla".
4. **Una sola pregunta** con el boceto gratis. Termina en pregunta fácil de contestar.

Si solo tiene un problema, el email es más corto (mínimo 70 palabras). No inventes problemas
para llenarlo.

## Tono

- Español de tú a tú entre profesionales: "vosotros" si es una empresa. Frases cortas.
- Seguro, no servil: nada de "perdón por molestar", "no quiero robaros tiempo", "estimado/a".
- Cercano, no colega: nada de "crack", "bro", ni bromas.
- Empático con la web: nunca insultes ni a la web ni a quien la hizo. Se dice "se ve de hace
  años", "cuesta orientarse", "apenas se nota". Nunca "fea", "liosa", "mal hecha", "chapuza",
  "obsoleta". Lo antiguo y lo confuso se describe por lo que le pasa al cliente.
- Sin falsa urgencia, sin miedo, sin cifras inventadas ("perdéis un 40% de clientes" no).
  Lo que no puedes demostrar, se dice como pregunta o como probabilidad ("seguramente").

## Prohibido en el cuerpo (lo comprueba `tools/lint_email.py`)

- Jerga: SEO, H1, meta, schema, WordPress, plugin, CMS, jQuery, responsive, HTML, CSS, HTTPS,
  caché, backlinks, indexar, "contenido", "enlaces", "texto de relleno", "Core Web Vitals",
  "stack", "framework", "analítica", "conversión", "CTA", "landing", "UX/UI".
- Cualquier hallazgo de seguridad como argumento (van aparte, con `/disclose`).
- Marcadores sin rellenar como `[Apellidos]` o `{{empresa}}`: si el perfil no los tiene,
  avisa a Pablo en vez de enviarlos.
- Adjuntos, más de un enlace (solo el portfolio de la firma), dos peticiones, más de una
  pregunta.

## Asuntos (tres, máximo 8 palabras, sin emojis ni mayúsculas gritonas)

Mejor un asunto que nombre su problema o su negocio que uno genérico.

- "Vuestro restaurante no se ve en la web"
- "Que os reserven más desde el móvil"
- "Cómo se ve vuestra web en el móvil"
- "Boceto de web para {{empresa}}"

Con nombres largos, di "vuestra web" en vez del nombre para no pasar de 8 palabras. Evita
"Ideas para la web de..." o "Mini-informe": suenan a agencia.

## Ejemplos (el mismo molde, distinto caso)

### A. Web antigua + difícil de recorrer + la parte de restaurante no se ve

> Asunto: Vuestro restaurante no se ve en la web
>
> Hola, equipo de {{empresa}}:
>
> Soy Pablo, hago webs a medida en Ibiza. Os encontré en Google como restaurante y entré en
> vuestra web: se ve de hace años, cuesta orientarse (hay que buscar dónde está la carta y cómo
> reservar) y la parte de restaurante apenas se nota.
>
> Quien os busca desde el móvil decide en segundos y, si no lo ve a la primera, se va a otro
> sitio.
>
> Hago webs actuales y fáciles de recorrer, con el restaurante y la reserva a la vista desde la
> primera pantalla. ¿Os preparo un boceto de cómo quedaría vuestra página de inicio? Es gratis y
> sin compromiso.
>
> Un saludo,
> Pablo {{apellidos}}
> Webs a medida · Ibiza
> https://impablo.dev
>
> Si no quieres recibir más mensajes míos, respóndeme "baja" y no te escribo más.

### B. Otro caso: web antigua + móvil roto, sin problema de líneas de negocio

> Asunto: Cómo se ve vuestra web en el móvil
>
> Hola, equipo de {{empresa}}:
>
> Soy Pablo, hago webs a medida en Ibiza. Abrí vuestra web desde el móvil y se ve la versión de
> escritorio en pequeño, con letras difíciles de leer, y el diseño parece de hace años.
>
> Mucha gente busca un sitio desde el móvil, y si cuesta leer, se va al siguiente.
>
> Hago webs actuales que se ven y funcionan bien en el móvil. ¿Os preparo un boceto de cómo
> quedaría vuestra página de inicio? Es gratis y sin compromiso.
>
> [firma y baja como en A]

### C. Otro caso: la web habla de una cosa y Google dice otra

> Asunto: Google dice una cosa y vuestra web otra
>
> Hola, equipo de {{empresa}}:
>
> Soy Pablo, hago webs a medida en Ibiza. En Google aparecéis como clínica de estética, pero la
> web habla sobre todo de masajes, y quien llega desde Google no sabe si está en el sitio
> correcto.
>
> Es una visita que ya tenéis y que se pierde en el primer vistazo.
>
> Hago webs que cuentan lo mismo que contáis en Google, con vuestros tratamientos a la vista.
> ¿Os preparo un boceto de cómo quedaría vuestra página de inicio? Es gratis y sin compromiso.
>
> [firma y baja como en A]

## WhatsApp (si se pide)

40-60 palabras, sin asunto, sin firma larga, misma pregunta:

> Hola, soy Pablo, hago webs a medida en Ibiza. Os vi en Google como restaurante, pero en vuestra
> web cuesta ver la carta y cómo reservar. Hago webs que se entienden al abrirlas. ¿Os
> preparo un boceto gratis de cómo quedaría vuestra página de inicio?

## Seguimiento (uno solo, a los 7 días)

Dos frases, nada nuevo que explicar: "Hola de nuevo, por si se perdió mi mensaje: ¿os
preparo el boceto de la página de inicio? Sin compromiso." Después, silencio.

## Legal (LSSI)

Identifícate (nombre y web en la firma) y ofrece la baja en la última línea. Solo
direcciones corporativas, nunca personales.
