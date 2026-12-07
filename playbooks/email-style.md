# Cómo escribe Pablo a un negocio que no le conoce

La meta de la secuencia es una respuesta, no una venta. Quien contesta «vale, prepáralo» ya
está medio dentro: el boceto hace el resto, y lo que pasa después (enseñarlo, quedar, la
propuesta) está en `playbooks/reply-handling.md`, «Del sí a la venta». Lo comprueba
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
   Lo que sí vale es una consecuencia prudente, con «puede», atada al hecho y a cómo decide su
   cliente: «Con una pareja que decide en pocos segundos, eso puede costaros consultas.» Una
   frase, sin cifras y sin dramatizar.
5. **Sin comparaciones.** Ni con la competencia ni con «otros restaurantes de la zona».
6. **Nunca seguridad ni temas legales** (cookies, RGPD, certificados, versiones viejas). Eso va
   por `/disclose`, en otro mensaje y sin venta.
7. **Sin cifras que no puedas probar** (porcentajes, euros, «el doble de reservas»).

## Objetivo del mensaje

Cada primer contacto tiene un objetivo («objectives» en `config/outreach.yaml`; por defecto
`writer.objective`, y en la ficha se elige otro). Cada cuenta los edita en la bandeja, en
Ajustes › Mensajes, y **el objetivo manda sobre los ejemplos de esta guía** en qué se ofrece y
cuánto se vende. Va en la cabecera del archivo: `Objetivo: boceto`.

- **Mejoras y boceto gratis** (`boceto`, el de serie): te presentas en una frase adaptada a su
  sector, dices algo bueno y concreto, cuentas lo que se puede mejorar (hasta 3 hechos probados)
  como lo vive su cliente y por qué importa, con prudencia; luego la solución que ya has pensado
  y el boceto, con plazo y sin ningún compromiso (50-120 palabras). Es la estructura de abajo.
  Nada de «he apuntado unas cosas» ni de mandar notas: suena a excusa para escribir y no dice
  qué ganan.
- **Contacto inicial** (`contacto`): abrir conversación sin vender todavía. Un hecho probado y
  algo pequeño y útil (notas, vídeo).
- **Venta directa** (`venta`): que quede claro quién eres y qué les propones. Te presentas en la
  primera frase, cuentas lo que has visto, lo que harías tú y ofreces un boceto o una propuesta
  sin compromiso (50-120 palabras). Hablas de lo que harías, no de lo que está mal en lo suyo.
  Puedes encadenar hasta 3 problemas probados de esa web y la solución los responde en el mismo
  orden (ver «Cada caso es distinto» en `playbooks/sales-angles.md`).

Se pueden añadir otros (en Ajustes › Mensajes o en ese archivo). Con cualquier objetivo valen las reglas de no ofender, sin
seguridad, sin cifras y una sola pregunta.

## Estructura del email 1 (50-120 palabras sin firma; la longitud la fija el objetivo)

El modelo es este (objetivo `boceto`). Cada párrafo hace un trabajo:

> Hola, equipo de Events by G:
>
> Soy Pablo, diseño webs para empresas de eventos y bodas. He visto vuestro portfolio y los
> montajes están muy cuidados.
>
> En el móvil, el logotipo y la foto ocupan casi toda la primera pantalla, así que quien llega
> desde el teléfono tiene que bajar para ver vuestros servicios y cómo contactaros. Con una
> pareja que decide en pocos segundos, eso puede costaros consultas.
>
> He pensado en una portada móvil que muestre bodas, eventos y un botón de contacto desde el
> primer vistazo. Si os interesa, os mando un boceto en menos de 48 horas, sin ningún
> compromiso. ¿Os lo envío?

1. **Saludo.** «Hola, equipo de Events by G:» o «Hola, Marta:» si consta el nombre.
2. **Quién eres, adaptado a su sector, y algo bueno que sea verdad.** «Soy Pablo, diseño webs
   para empresas de eventos y bodas.» Nombra su tipo de negocio, no tu tecnología, y no
   inventes especialidades, años ni clientes. Después, una frase concreta y verdadera de lo
   suyo: «He visto vuestro portfolio y los montajes están muy cuidados» (sale de «lo que está
   bien»: reseñas, fotos, su carta, sus proyectos). Si no hay nada bueno y verdadero, no lo
   inventes.
3. **El problema, como lo vive su cliente.** El lugar exacto y lo que le obliga a hacer: «En el
   móvil, el logotipo y la foto ocupan casi toda la primera pantalla, así que quien llega desde
   el teléfono tiene que bajar para ver vuestros servicios». Hasta 3 hechos probados, encadenados
   (ver «Cada caso es distinto» en `sales-angles.md`).
4. **Por qué importa, con prudencia.** Una frase con «puede», atada a cómo decide su cliente:
   «Con una pareja que decide en pocos segundos, eso puede costaros consultas». Sin cifras.
5. **La solución que ya has pensado**, espejo del problema: «He pensado en una portada móvil que
   muestre bodas, eventos y un botón de contacto desde el primer vistazo». Demuestra que has
   trabajado en su caso y les deja ver el resultado antes de pedir nada.
6. **La oferta y una sola pregunta corta.** «Si os interesa, os mando un boceto en menos de 48
   horas, sin ningún compromiso. ¿Os lo envío?». El plazo sale de `config/profile.md` (si está
   vacío, no se promete ninguno). Lo que ofreces lo decide el objetivo.

Con `contacto` no te presentas al principio (la firma ya dice quién eres) y cuentas un solo
hecho. Ni «Me llamo», ni «Espero que estéis bien», ni «Os escribo porque».

La firma, la web y la línea de baja **no se escriben en el cuerpo**: las añade la herramienta
desde `config/outreach.yaml` al enviar.

## Seguimientos (email 2 y 3): cada uno mueve otra palanca

Casi la mitad de las respuestas llegan en los seguimientos, pero solo si cada uno trae algo
nuevo y se entiende solo, sin haber leído el anterior. Se envían en el mismo hilo («Re: asunto
original» de verdad, no falso). Si responden, se paran solos. Una idea nueva por email.

- **Email 2 (día 4, 18-75 palabras): otra palanca y una petición más fácil.** Elige la que más
  le pueda mover y que no saliera en el email 1:
  - **otro hecho probado, ya resuelto** en una frase: «la carta en PDF se puede pasar a una
    página que se lee en el móvil sin ampliar»;
  - **una idea concreta para su caso**, que se apoye en lo que está bien («con tantas reseñas en
    inglés, la carta y cómo llegar en inglés le ahorran preguntas a ese cliente»);
  - **cómo quedaría**, contado como una imagen: «la portada con vuestras tres bodas más
    recientes y el botón de pedir presupuesto debajo».
  Termina con una petición más pequeña que la del email 1 («¿Os lo mando?») o sin pregunta.
- **Email 3 (día 11, cierre): se despide de verdad y pone fácil contestar.** Dice que es el
  último y lo cumple. Una de dos formas:
  - **la última cosa útil**: una idea que les sirva aunque no contesten, en una frase, y la
    puerta abierta: «Si en algún momento os encaja, me escribís y os lo preparo. No os vuelvo a
    escribir por esto.»;
  - **contestar con un número**, sin pregunta: «Para no insistir más, si os va mejor contestad
    solo con un número: 1, me interesa verlo; 2, ahora no, escribidme más adelante; 3, no,
    gracias.». Un «2» se marca «Ahora no» con la fecha que digan; un «3», «No le interesa».
- Nada de «solo quería saber si lo visteis», «vuelvo a escribiros por si acaso», «os recuerdo»
  ni de reprochar que no contesten.
- Si te despides en el email 3, cúmplelo: la bandeja no redacta otro mensaje en frío a ese
  negocio salvo que des un motivo nuevo en las indicaciones.

Máximo 3 mensajes (ver el aviso legal en `config/outreach.yaml`). Lo que va después de que
contesten (enseñar el boceto, quedar, la propuesta, cuando dejan de contestar) está en
`playbooks/reply-handling.md`.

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
> Soy Pablo, hago webs para restaurantes de aquí, de Ibiza. Vuestras reseñas hablan mucho del
> arroz de los domingos.
>
> Al abrir la web en el móvil, lo primero que sale es una foto a pantalla completa, y la carta
> es un PDF que cuesta leer sin ampliar. Con quien decide dónde comer desde el teléfono, eso
> puede costaros alguna reserva.
>
> He pensado en una portada con la carta legible en el móvil y el botón de reservar a la vista.
> Si os interesa, os mando un boceto en menos de 48 horas, sin ningún compromiso. ¿Os lo envío?

**Asesoría, papeles por email** (software, lector: socia analítica)

> Hola, Marta:
>
> En vuestra web explicáis muy bien cada trámite. Para mandaros documentos, el camino que
> se ve es escribir al email general, y con muchos clientes eso acaba en hilos largos.
>
> He hecho un boceto rápido de un área donde cada cliente sube lo suyo y ve en qué punto está.
> ¿Te lo enseño?

**Seguimiento con valor** (email 2: otro hecho, ya resuelto, y una petición más fácil)

> Hola de nuevo:
>
> Una cosa más que vi: muchas de vuestras reseñas están en inglés, y la web solo está en
> español. Con la carta y cómo llegar también en inglés, ese cliente ya no tiene que preguntar
> por WhatsApp. ¿Os lo incluyo en el boceto?

**Cierre con la última cosa útil** (email 3)

> Hola:
>
> Os escribo por última vez sobre esto. Una idea que os sirve igual: poner el teléfono como
> botón arriba del todo en el móvil ya ahorra el paso de bajar a buscarlo. Si en algún momento
> queréis ver el boceto, me escribís y os lo preparo. Que vaya muy bien la temporada.

**Cierre con un número** (email 3)

> Hola:
>
> Es el último email que os mando sobre esto. Para no insistir más, si os va mejor contestad
> solo con un número: 1, me interesa ver el boceto; 2, ahora no, escribidme más adelante; 3, no,
> gracias.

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
