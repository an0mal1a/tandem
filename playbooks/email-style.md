# Cómo escribe Pablo a un negocio que no le conoce

La meta de la secuencia es una respuesta, no una venta. Quien contesta «vale, prepáralo» ya
está medio dentro: el boceto hace el resto. Lo comprueba
`tools/lint_email.py`, y la bandeja no deja enviar lo que puede ofender.

## La regla que manda sobre todas

**Nadie se tiene que sentir atacado.** Puedes señalar un error, pero tiene que estar probado
(con una captura o un archivo en las notas `[V: ...]`) y lo tienes que contar de forma que el
dueño, su sobrino que hizo la web o la agencia que se la lleva puedan leerlo sin ponerse a la
defensiva. Escribe como si el email fuera a acabar reenviado a quien hizo la web, porque
muchas veces acaba así.

En la práctica:

1. **Hechos, no juicios.** «En el móvil, el teléfono queda debajo de tres pantallas de fotos»
   se puede comprobar. «La web está anticuada» es una opinión que hiere y no ayuda.
2. **El problema es de la circunstancia, no de una persona.** «Pasa mucho con las plantillas»,
   «suele quedarse así después de cambiar de carta», «es normal cuando la web se hizo antes de
   abrir el restaurante». Nunca «quien os la hizo».
3. **Empieza por algo bueno que sea verdad.** Reseñas, años abiertos, una foto que luce, una
   carta que da hambre. Una frase, concreta. Si no hay nada bueno y verdadero, no inventes:
   ve directo al hecho.
4. **Sin reproches ni imperativos.** Nada de «deberíais», «tenéis que», «hay que», «os falta»,
   «estáis perdiendo clientes». Tú no sabes si pierden clientes; sí sabes lo que ve quien entra.
5. **Sin comparaciones.** Ni con la competencia ni con «otros restaurantes de la zona».
6. **Nunca seguridad ni temas legales** (cookies, RGPD, certificados, versiones viejas). Eso va
   por `/disclose`, en otro mensaje y sin venta.
7. **Sin cifras que no puedas probar** (porcentajes, euros, «el doble de reservas»).

## Objetivo del mensaje

Cada primer contacto tiene un objetivo («objectives» en `config/outreach.yaml`; por defecto
`writer.objective`, y en la ficha se elige otro). Cada cuenta los edita en la bandeja, en
Ajustes › Mensajes, y **el objetivo manda sobre los ejemplos de esta guía** en qué se ofrece y
cuánto se vende. Va en la cabecera del archivo: `Objetivo: boceto`.

- **Mejoras y boceto gratis** (`boceto`, el de serie): al grano. Cuentas lo que se puede mejorar
  (hasta 3 hechos probados, encadenados, como lo ve su cliente) y ofreces un boceto gratis y sin
  compromiso que responde a eso mismo (40-110 palabras). Nada de «he apuntado unas cosas» ni de
  mandar notas: suena a excusa para escribir y no dice qué ganan.
- **Contacto inicial** (`contacto`): abrir conversación sin vender todavía. Un hecho probado y
  algo pequeño y útil (notas, vídeo).
- **Venta directa** (`venta`): que quede claro quién eres y qué les propones. Te presentas en la
  primera frase, cuentas lo que has visto, lo que harías tú y ofreces un boceto o una propuesta
  sin compromiso (50-120 palabras). Hablas de lo que harías, no de lo que está mal en lo suyo.
  Puedes encadenar hasta 3 problemas probados de esa web y la solución los responde en el mismo
  orden (ver «Cada caso es distinto» en `playbooks/sales-angles.md`).

Se pueden añadir otros (en Ajustes › Mensajes o en ese archivo). Con cualquier objetivo valen las reglas de no ofender, sin
seguridad, sin cifras y una sola pregunta.

## Estructura del email 1 (40-110 palabras sin firma; la longitud la fija el objetivo)

1. **Saludo.** «Hola, equipo de Can Xumeu:» o «Hola, Marta:» si consta el nombre.
2. **Lo que has visto de bueno** (una frase, opcional si no hay nada verdadero).
3. **Lo que se puede mejorar**, en lenguaje de su cliente, con el lugar exacto: «al abrir la web
   en el móvil, lo primero que sale es...». Con `boceto` o `venta`, hasta 3 hechos probados,
   encadenados en una o dos frases (ver «Cada caso es distinto» en `sales-angles.md`); con
   `contacto`, uno.
4. **Por qué importa**, sin dramatizar y sin cifras: «y quien busca dónde cenar esa noche suele
   decidir con lo primero que ve».
5. **Lo que ofreces** y **una sola pregunta**, de las que se contestan con un «sí». Por
   defecto, el boceto gratis y sin compromiso, que responde a lo que has contado: «¿Os preparo
   un boceto gratis y sin compromiso de la portada, con la carta y el teléfono a la vista?». Lo
   que ofreces lo decide el objetivo.

Sin `intro` en el objetivo (`boceto`, `contacto`), Pablo no se presenta al principio: la firma
ya dice quién es. Si hace falta, media frase al final («soy de aquí, de Ibiza»). Con venta directa, sí: una
frase al empezar («Soy Pablo, hago webs y programas a medida en Ibiza»). Ni «Me llamo», ni «Espero que estéis bien», ni «Os escribo
porque».

La firma, la web y la línea de baja **no se escriben en el cuerpo**: las añade la herramienta
desde `config/outreach.yaml` al enviar.

## Seguimientos (email 2 y 3)

Cada uno trae algo nuevo y se entiende solo, sin haber leído el anterior. Se envían en el mismo
hilo («Re: asunto original» de verdad, no falso). Si responden, se paran solos.

- **Email 2 (día 4, 18-75 palabras): da algo.** El segundo hallazgo probado, ya resuelto en una
  frase («la carta en PDF se puede pasar a una página que se lee en el móvil sin ampliar»), o
  una idea concreta para su caso. Termina con una pregunta suave o sin pregunta.
- **Email 3 (día 11, cierre): se despide de verdad.** Corto. Dice que es el último y lo cumple.
  Deja la puerta abierta sin presión: «Si en algún momento os encaja, me escribís y os lo
  preparo. No os vuelvo a escribir por esto.»
- Nada de «solo quería saber si lo visteis» ni de «vuelvo a escribiros por si acaso».

Máximo 3 mensajes (ver el aviso legal en `config/outreach.yaml`).

## Asuntos

Tres opciones en el email 1, de 1 a 5 palabras, en minúscula, como un email entre conocidos.
Que nombre algo suyo, no lo que vendes.

- Bien: «la carta en el móvil», «reservas en can xumeu», «vuestra portada», «una idea para la web».
- Mal: «Propuesta de diseño web», «Mejora tu presencia online», «¡Oferta!», «Re: vuestra web»
  (falso), cualquier cosa con «informe», «auditoría», «gratis» o «urgente».

## Cómo suena

- De tú a tú, o de «vosotros» si es un equipo. Frases cortas, palabras de la calle.
- Habla de lo que ve su cliente: «quien os busca», «quien entra desde Instagram», «un
  turista que no habla español».
- Una idea por frase. Sin guiones largos (—), sin «no es X, es Y», sin preguntas que te
  contestas tú, sin «en la era digital», «presencia online», «llevar al siguiente nivel».
- Sin enlaces en el primer email. Sin adjuntos. Texto plano: el cuerpo es siempre texto. Si
  Pablo pone una firma HTML en Ajustes › Firma, el email sale también en HTML (mismo cuerpo,
  esa firma y el pie), pero el texto que escribes no cambia: ni negritas, ni enlaces, ni
  formato.

## Formato del archivo (lo lee la bandeja)

Plantilla en `templates/email-outreach.md`. Va en
`prospects/<slug>/outreach/secuencia-AAAA-MM-DD.md`. Si el negocio no publica email pero tiene
un móvil, el archivo lleva `Canal: whatsapp` y solo el WhatsApp: reglas y formato en
`playbooks/whatsapp-style.md`. Sin email ni móvil y con su Instagram o Facebook enlazado,
`Canal: instagram` y solo «## Mensaje por redes»: `playbooks/social-style.md`.

```text
# Secuencia de contacto: Nombre del negocio

Para: info@negocio.com
Ángulo: la carta no se ve en el móvil
Lector: dueño que lleva la web él mismo

## Email 1 · día 0
Asuntos:
1. la carta en el móvil
2. reservas en can xumeu
3. vuestra portada

Cuerpo:
Hola, equipo de Can Xumeu:
...

## Email 2 · día 4
Cuerpo:
...

## Email 3 · día 11 · cierre
Cuerpo:
...

## WhatsApp (opcional)
...

---
## Notas internas (no se envían)
- «la carta solo está en PDF» -> [V: raw/html/home.html "carta.pdf"]
```

## Ejemplos

**Restaurante, la carta no aparece en el móvil** (objetivo `boceto`, lector: dueño ocupado)

> Hola, equipo de Can Xumeu:
>
> Vuestras reseñas hablan mucho del arroz de los domingos. Al abrir la web en el móvil, lo
> primero que sale es una foto a pantalla completa, la carta y el teléfono quedan bastante más
> abajo y la carta es un PDF que en el móvil cuesta leer sin ampliar. Pasa mucho con las
> plantillas que se pensaron para ordenador.
>
> ¿Os preparo un boceto gratis y sin compromiso con la carta legible en el móvil y el teléfono
> a la vista nada más entrar?

**Asesoría, papeles por email** (software, lector: socia analítica)

> Hola, Marta:
>
> En vuestra web explicáis muy bien cada trámite. Para mandaros documentos, el camino que
> se ve es escribir al email general, y con muchos clientes eso acaba en hilos largos.
>
> He hecho un boceto rápido de un área donde cada cliente sube lo suyo y ve en qué punto está.
> ¿Te lo enseño?

**Seguimiento con valor** (email 2)

> Hola de nuevo:
>
> Una cosa más que vi: las reseñas en inglés son casi la mitad, y la web solo está en español.
> Con una versión en inglés de la carta y de cómo llegar, ese cliente ya no tiene que
> preguntar por WhatsApp.

**Cierre** (email 3)

> Hola:
>
> Os escribo por última vez sobre esto. Si en algún momento queréis ver el boceto, me
> escribís y os lo preparo. Que vaya muy bien la temporada.

## Base: skills `cold-email` y `prospecting`

Estas guías (email, `whatsapp-style.md`, `social-style.md` y `reply-handling.md`) siguen las
skills `cold-email` y `prospecting` de marketingskills. Se apartan de ellas a propósito donde la
ley española o el tipo de cliente lo piden.

**Lo que se adopta:**

- Escribir de igual a igual, con «vosotros» por delante de «yo». La personalización sirve para
  algo: es el hecho probado que lleva al motivo del mensaje.
- Una sola petición, fácil de contestar (sí o no). Nunca pedir una llamada en el primer mensaje.
- Asuntos cortos, en minúscula, que parecen de un compañero.
- Cada seguimiento aporta algo nuevo y el último cierra de verdad. Nada de «solo quería saber».
- Sin frases de plantilla ni señales de IA (la lista está en `tools/lint_email.py`).
- Texto plano, sin enlaces en el primer mensaje y sin medir aperturas: se miden respuestas.
- Pie con de dónde sale la dirección y cómo pedir que no escribas más.
- Solo contactos que publica el negocio, guardados con su fuente (verificar antes de escribir).
- **Si responde por un canal, se paran todos. Una baja por un canal bloquea todos** (emails,
  móvil y perfiles; la bandeja lo hace sola).
- En redes, primero el perfil y luego el mensaje, y como mucho una interacción sincera antes
  (`social-style.md`).
- Respuestas: clasificarlas y contestar rápido, con dos horas concretas para quedar
  (`reply-handling.md`).

**Lo que se aparta, y por qué:**

- **3 emails como máximo, no 3-5.** La referencia de cumplimiento de la skill no incluye
  España. Aquí la LSSI (art. 21) pide consentimiento previo también entre empresas, y más de 3
  al mismo destinatario en un año pasa de infracción leve a grave (art. 38.3.b).
- **WhatsApp en frío.** La skill desaconseja WhatsApp para el primer contacto. Aquí solo se usa
  si el negocio publica un móvil y ningún email, con un solo mensaje y sin seguimientos. Si
  prefieres redes antes que WhatsApp, cambia el orden en `writer.channels`
  (`[email, social, whatsapp]`).
- **Sin LinkedIn ni Sales Navigator.** Los clientes son negocios locales de Ibiza: se
  encuentran en Google y en sus propias redes.
- **Sin herramientas de envío masivo.** Pablo envía uno a uno desde la bandeja, con topes
  diarios.

**Pendiente fuera del código** (entregabilidad, según la skill): enviar desde un dominio
secundario con SPF, DKIM y DMARC, calentar ese buzón 3 o 4 semanas antes de subir el volumen y
mantener los rebotes por debajo del 2 %.
