# Cómo escribe Pablo por WhatsApp

Todo lo de `playbooks/email-style.md` sigue mandando: nadie se tiene que sentir atacado, solo
hechos probados contados como circunstancia, sin juicios, sin cifras, sin jerga, sin seguridad.
Esto añade lo que cambia en WhatsApp. Lo comprueba `tools/lint_email.py` (y la bandeja no deja
abrir el chat si hay algo que ofende).

## Cuándo

- **El negocio no publica ningún email y el teléfono de su ficha es un móvil.** En España,
  empieza por 6 o 7; los fijos (8xx, 9xx) casi nunca tienen WhatsApp. Si dudas:
  `uv run python tools/phones.py "<número>"`. En ese caso es el canal por defecto.
- O cuando Pablo lo elige en la ficha («Preparar otro mensaje» › WhatsApp).
- Nunca a un número que no salga de la ficha de Google o de la web del negocio, ni al móvil
  personal de alguien que no lo publica como contacto del negocio.

**Un solo mensaje, sin seguimientos.** Si no contesta, se deja. La LSSI trata el WhatsApp
comercial igual que el email, y WhatsApp bloquea los números que la gente denuncia como spam.

## Qué cambia respecto al email

| | Email 1 | WhatsApp |
|---|---|---|
| Longitud | 40-110 palabras (según el objetivo) | 15-60 palabras (según el objetivo) |
| Quién escribe | lo dice la firma | lo dices tú en media frase: «soy Pablo, hago webs aquí en Ibiza» |
| Asunto | tres opciones | no hay |
| Pregunta | una, de sí o no | una, cerrada, y es lo último del mensaje |
| Lo que añade la bandeja | firma y pie legal | una línea final: de dónde sale el número y «no vuelvo a escribiros» |
| Enlaces | no | no |
| Emojis | no | ninguno, o uno como mucho |

## Estructura (tres frases)

1. **Hola y quién eres**, en media frase: «Hola, soy Pablo, hago webs aquí en Ibiza.»
2. **Lo que se puede mejorar**, en lenguaje de su cliente y con el lugar exacto (uno o dos
   hechos probados), o algo bueno y verdadero de su negocio y una idea concreta para su caso.
3. **Una pregunta cerrada**, de las que se contestan con un sí, con lo que ofrece el objetivo.
   Por defecto, el boceto: «¿Os preparo un boceto gratis, sin compromiso?». Nada de «os he
   apuntado unas cosas».

**Cercano**: de vosotros (o de tú si está claro que es una persona), palabras de la calle,
como escribirías a alguien de aquí. Nada de «Estimados», «Disculpad la molestia» ni «¿qué tal?»
(que es otra pregunta).

**Cerrado**: se entiende solo, sin contexto previo, y se contesta con un sí o un no. Nada de
«cuando podáis me contáis», «¿qué os parece?» ni «¿hablamos?».

No escribas de dónde sacaste el número ni cómo pedir que no escribas más: lo añade la bandeja
(`sender.whatsapp_footer` en `config/outreach.yaml`), en una línea aparte:

> He visto este número en vuestra ficha de Google. Si no os interesa, decídmelo y no vuelvo a
> escribiros.

## Cómo sale

La bandeja nunca envía WhatsApp. «Abrir en WhatsApp» abre el chat con el texto ya puesto; Pablo
lo envía desde su móvil y pulsa «Ya lo he enviado» para que quede registrado (cuenta en los
topes y en el historial, y bloquea un segundo WhatsApp en frío al mismo número). Si responde,
la conversación sigue en el móvil y en la bandeja solo se marca cómo va.

## Formato del archivo (análisis completo)

Sin email publicado y con móvil, el redactor deja solo el WhatsApp:

```text
# Secuencia de contacto: Sa Punta

Canal: whatsapp
Para: +34 612 345 678
Ángulo: la carta solo está en PDF
Lector: dueño que lleva la web él mismo

## WhatsApp
Hola, soy Pablo, hago webs aquí en Ibiza. ...

---
## Notas internas (no se envían)
- «la carta solo está en un PDF» -> [V: raw/html/home.html "carta.pdf"]
- Teléfono: [V: raw/gbp.md "Teléfono"]
```

Con email publicado van los tres emails y, si además hay móvil, una sección «## WhatsApp
(opcional)» que la bandeja ofrece como alternativa («Usar la versión WhatsApp»).

## Ejemplos

**Restaurante, carta en PDF** (hecho probado)

> Hola, soy Pablo, hago webs aquí en Ibiza. Vuestras reseñas hablan mucho del arroz de los
> domingos, y la carta está en un PDF que en el móvil cuesta leer sin ampliar. ¿Os preparo un
> boceto gratis, sin compromiso, con la carta fácil de leer en el móvil?

**Sin web, reservas por teléfono** (sin errores que señalar: algo bueno y una idea)

> Hola, soy Pablo, hago webs y programas aquí en Ibiza. Tenéis muy buenas reseñas en Google y
> las reservas van por teléfono. Os he preparado una idea de cómo podrían reservar desde el
> móvil. ¿Os la enseño?

**Así no**

> ¡Hola! 👋😊 ¿Qué tal? Somos una agencia de diseño web y hemos visto que vuestra web está algo
> anticuada. ¿Tenéis 5 minutos para una llamada? Echad un vistazo: impablo.dev

(Dos emojis, dos preguntas, un juicio, un enlace y una llamada que pide tiempo.)
