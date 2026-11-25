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

## Estructura (100-130 palabras)

1. **Qué he visto, con SU nombre** (1 o 2 frases). Empieza por lo que más se nota. Si la web
   cuenta una cosa y Google otra (por ejemplo, en Google son restaurante y en la web no se
   nota), ese es el mejor gancho: lo entienden al instante.
2. **Qué les cuesta** (1 frase): "quien llega desde el móvil se va sin reservar".
3. **Qué hago yo** (1 o 2 frases, como resultado): "hago webs que se entienden en cinco
   segundos: la carta a la vista, reservar en un toque y un diseño actual".
4. **Una sola pregunta** con el boceto gratis. Termina en pregunta fácil de contestar.

## Tono

- Español de tú a tú entre profesionales: "vosotros" si es una empresa. Frases cortas.
- Seguro, no servil: nada de "perdón por molestar", "no quiero robaros tiempo", "estimado/a".
- Cercano, no colega: nada de "crack", "bro", ni bromas.
- Empático con la web: nunca insultes ni a la web ni a quien la hizo. "Se ve de hace años" es
  la frase más dura. Nunca "fea", "mal hecha", "chapuza".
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
- "Cómo se ve {{empresa}} en el móvil"
- "Boceto de web para {{empresa}}"

Evita "Ideas para la web de..." o "Mini-informe": suenan a agencia.

## Ejemplo

Caso: en Google son restaurante, en la web cuesta verlo y no hay botón para reservar.

> Asunto: Vuestro restaurante no se ve en la web
>
> Hola, equipo de {{empresa}}:
>
> Soy Pablo, hago webs a medida en Ibiza. Os encontré en Google como restaurante, pero al entrar en
> vuestra web cuesta darse cuenta de que lo sois: la carta queda escondida y no hay un botón
> claro para reservar.
>
> Quien os busca desde el móvil decide en segundos, y si no lo ve a la primera se va a otro
> sitio.
>
> Hago webs que se entienden nada más abrirlas: la carta a la vista, reservar en un toque y un
> diseño actual. ¿Os preparo un boceto de cómo quedaría vuestra página de inicio? Es gratis y
> sin compromiso.
>
> Un saludo,
> Pablo {{apellidos}}
> Webs a medida · Ibiza
> https://impablo.dev
>
> Si no quieres recibir más mensajes míos, respóndeme "baja" y no te escribo más.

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
