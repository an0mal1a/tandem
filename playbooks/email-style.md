# Cómo escribe Pablo a un negocio que no le conoce

La meta de la secuencia es una respuesta, no una venta. Quien contesta «vale, mándalo» ya
está medio dentro: el boceto o las notas hacen el resto. Lo comprueba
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

## Estructura del email 1 (40-95 palabras sin firma)

1. **Saludo.** «Hola, equipo de Can Xumeu:» o «Hola, Marta:» si consta el nombre.
2. **Lo que has visto de bueno** (una frase, opcional si no hay nada verdadero).
3. **El hecho**, en lenguaje de su cliente, con el lugar exacto: «al abrir la web en el móvil,
   lo primero que sale es...». Uno, como mucho dos si son de la misma idea.
4. **Por qué importa**, sin dramatizar y sin cifras: «y quien busca dónde cenar esa noche suele
   decidir con lo primero que ve».
5. **Qué tienes preparado** y **una sola pregunta**, de las que se contestan con un «sí»:
   «He apuntado otras dos cosas que se arreglan rápido. ¿Os las mando?» o «¿Os preparo un
   boceto de cómo quedaría la portada?».

Pablo no se presenta al principio: la firma ya dice quién es. Si hace falta, media frase al
final («soy de aquí, de Ibiza»). Ni «Me llamo», ni «Espero que estéis bien», ni «Os escribo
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
`prospects/<slug>/outreach/secuencia-AAAA-MM-DD.md`:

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

**Restaurante, la carta no aparece en el móvil** (lector: dueño ocupado)

> Hola, equipo de Can Xumeu:
>
> Vuestras reseñas hablan mucho del arroz de los domingos. Al abrir la web en el móvil, lo
> primero que sale es una foto a pantalla completa, y la carta y el teléfono quedan bastante
> más abajo. Pasa mucho con las plantillas que se pensaron para ordenador.
>
> He apuntado dos cambios que lo dejan a la vista sin rehacer nada. ¿Os los mando?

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
> Os escribo por última vez sobre esto. Si en algún momento queréis ver las ideas para la
> web, me escribís y os las paso. Que vaya muy bien la temporada.
