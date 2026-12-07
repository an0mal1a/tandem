# Cuando contestan: clasificar, responder rápido y llevarlo a la reunión

Lo usan la bandeja («Sugerir respuesta») y quien conteste a mano. La secuencia termina en el
momento en que responden: cualquier respuesta para los seguimientos pendientes (la bandeja lo
hace sola al sincronizar el correo). **Si contestan por cualquier canal, se paran todos**: a
quien te ha respondido por Instagram no le llega después un email de la secuencia.

En WhatsApp y en redes la conversación sigue allí, en el mismo tono y más corta aún. En la
bandeja solo se marca cómo va («Interesado», «No le interesa», «Baja», «Sin respuesta»).

## Velocidad

Una respuesta positiva se contesta en minutos u horas, no al día siguiente. Quien contesta a un
email en frío suele haber contestado a otros. La bandeja la sube arriba del todo en «Hoy» y la
marca en rojo pasadas `replies.answer_within_hours` (config/outreach.yaml).

## Tipos de respuesta y qué hacer

| Tipo | Se parece a | Qué responder |
|------|-------------|---------------|
| **Interesado** | «Vale, mándalo», «¿cómo sería?», «cuéntame» | Lo que prometiste (el boceto o las notas) o, si es pronto, dos opciones concretas para verlo: «¿Os va bien el martes a las 10 o el jueves a las 17? Me paso por allí o lo vemos por videollamada, 15 minutos». |
| **Pide información** | «¿Cuánto cuesta?», «¿qué incluye?», «¿haces también X?» | Contesta la pregunta de verdad, corto. Precio: horquilla de `config/profile.md` si la hay; si no, «depende de lo que necesitéis, en 15 minutos os doy un precio cerrado». Después, una sola propuesta de siguiente paso. |
| **Ya tenemos a alguien** | «Nos lo lleva una agencia», «mi sobrino» | Respeta al proveedor, nunca lo critiques. «Perfecto, entonces lo tenéis cubierto. Si os sirve, os paso el boceto igualmente para que se lo paséis a quien os lo lleva.» Deja la puerta abierta sin insistir. |
| **No es buen momento** | «Ahora estamos a tope», «después del verano» | Agradece, pregunta (o propone) cuándo, y marca «Ahora no» con esa fecha. «Lógico en plena temporada. ¿Os escribo a mediados de octubre?» |
| **No me interesa** | «No, gracias» | Una línea, sin intentar convencer: «Entendido, gracias por contestar. Que vaya muy bien la temporada.» Marca «No le interesa». |
| **Deriva a otra persona** | «Habla con Marta, lleva esto» | Agradece y escribe a esa persona citando quién te deriva (con su permiso si no está claro). |
| **No es la persona** | «Esto no lo llevo yo», sin decir quién | Pregunta una sola vez quién lo lleva: «Gracias. ¿Me decís quién se encarga y le escribo directamente?». Si no contestan, se deja. |
| **Baja o enfado** | «Baja», «no me escribas», «¿de dónde has sacado mi email?» | Baja inmediata en todos los canales (la bandeja bloquea sus emails, su móvil y sus perfiles). Si respondes, una línea: «Hecho, no os vuelvo a escribir. Disculpad la molestia.» Si preguntan de dónde sale el email: responde con la verdad (la página donde aparecía). Nunca discutas. |
| **Ausencia** | Respuesta automática | Nada. La bandeja aplaza los seguimientos. |

## Estilo de las respuestas

- Más corto aún que el primer email. Responde a lo que han dicho, en su tono (si tutean,
  tutea; si usan usted, usted).
- Una sola pregunta o propuesta al final.
- Nada de jerga, cifras inventadas, seguridad ni promesas de resultados.
- Si piden algo que Pablo no ha decidido (precio, plazo, un trabajo que no está en
  `config/profile.md`), no lo inventes: deja un hueco claro como «[precio]» para que Pablo lo
  rellene antes de enviar (la bandeja no deja enviar con huecos sin rellenar).
- Firma corta: «Un saludo, Pablo».

## Cuando dicen que sí a verlo

1. **Dos opciones concretas**, no «¿cuándo te va bien?»: «¿El martes a las 10 o el jueves a las
   17? Me paso por allí o lo vemos por videollamada, 15 minutos».
2. **Invitación de calendario** en cuanto elijan, con el sitio o el enlace de la videollamada y
   una línea de qué vais a ver («el boceto de la reserva desde el móvil»).
3. **Confirmación la víspera**, en una línea y por el canal por el que habléis: «Mañana a las
   10 me paso por el restaurante, ¿sigue en pie?».
4. **Si no se presentan**, una sola propuesta para cambiar de día y sin reproches: «Ayer no
   coincidimos, seguro que se complicó el día. ¿Os va bien el jueves a la misma hora?». Si no
   contestan, se deja.

## Del sí a la venta: qué toca en cada paso

La meta de cada mensaje es el siguiente paso, no cerrarlo todo de golpe. El estado de la
conversación («Marcar como» en la bandeja) dice en qué paso estás, y «Redactar con IA» lo lee.

| Paso (estado) | Lo que buscas | Qué escribir |
|---------------|---------------|--------------|
| **Dicen que sí al boceto** (Interesado) | Que lo vean contigo | Confirma y da fecha: «Perfecto, el jueves os lo mando». Pide solo lo que mejora el boceto (una o dos preguntas del briefing: logo, fotos, qué servicio quieren destacar). Si el boceto aún no existe, no pidas reunión todavía. |
| **Boceto enviado** (Boceto) | Verlo juntos 15 minutos | Dos o tres líneas de qué resuelve, en el mismo orden que el email 1 («la carta se lee en el móvil y el botón de reservar está arriba»), y dos horarios: «¿Lo vemos 15 minutos el martes a las 10 o el jueves a las 17, en vuestro local o por videollamada?». En la reunión, las preguntas del briefing antes de presupuestar. |
| **Después de verlo** | Propuesta aceptada | Propuesta corta en 24-48 horas: qué incluye (lo que les preocupaba, con sus palabras), plazo, precio y qué necesitas de ellos. Un solo siguiente paso: «Si os encaja, empiezo el lunes: solo necesito las fotos de la carta». |
| **Ganado** | Que empiece bien | Gracias, qué pasa ahora y cuándo. |

Precio, plazos y condiciones solo de `config/profile.md` o de lo que diga Pablo. Si faltan, un
hueco entre corchetes («[precio]») que la bandeja no deja enviar sin rellenar.

## Cuando dejan de contestar (después de haber respondido)

Quien contestó y luego calla casi nunca ha dicho que no: se le ha cruzado el día. Dos
seguimientos como mucho, cada uno con algo útil, y después se deja (márcalo «Ahora no» con fecha
o «Perdido»). La bandeja avisa en «Hoy» cuando toca (`replies.nudge_after_days`).

1. **A los pocos días (3 laborables)**: algo concreto que no tenían (un detalle del boceto, la
   respuesta a una duda que quedó en el aire, una idea para su caso) y una propuesta fácil: dos
   horarios o una pregunta de sí o no. «He añadido al boceto el botón de pedir presupuesto que
   comentasteis. ¿Os va bien verlo el martes a las 10 o el jueves a las 17?»
2. **Una semana después, el último**: corto, sin presión y con la puerta abierta. «Lo dejo aquí
   para no insistir. Cuando os venga bien retomarlo, me escribís y lo vemos.»

Nada de «¿lo visteis?», «os recuerdo», «solo quería saber» ni de reprochar el silencio.

## Retomar un «ahora no»

Cuando llega la fecha del recordatorio: empieza por lo que dijeron («me dijisteis que después
del verano»), trae una sola cosa nueva y vuelve a ofrecer lo mismo, sin presión y con una
pregunta de sí o no. Si no contestan, se deja.

## Objeciones al vender

Se contestan una vez, corto, y con una salida fácil. Nunca se discute.

| Dicen | Qué responder |
|-------|---------------|
| «Es caro», «no tenemos presupuesto» | No bajes el precio a la primera: propón hacerlo por fases (primero la portada y el contacto, luego lo demás) o quitar algo concreto. Pregunta qué tenían pensado. |
| «Ya nos lo lleva alguien» | Respeta al proveedor: «Perfecto. Si os sirve, os paso el boceto para que se lo enseñéis». |
| «No tengo tiempo para esto» | «Me encargo yo: os pido media hora para textos y fotos, y lo demás lo hago yo». |
| «Lo tengo que hablar con mi socio» | Propón verlo los tres juntos, con dos horarios. |
| «Mándame información» | Una sola cosa concreta (el boceto, una página de ejemplo) y una pregunta fácil. |
| «¿Cuánto cuesta?» antes de ver nada | Horquilla de `config/profile.md` si la hay; si no, «depende de lo que necesitéis; con el boceto delante os doy un precio cerrado». |
