# Estilo de los emails de contacto

## Reglas

1. Español. Cercano y profesional. Si es una empresa, "vosotros"; si es una persona concreta
   y conocida, "tú". Nada de "estimado/a" ni "espero que se encuentre bien".
2. Máximo 120 palabras en el cuerpo (ajustable en `config/scoring.yaml`).
3. Abre con 1 o 2 observaciones concretas y comprobables sobre SU web o ficha. Cada una debe
   estar respaldada por una etiqueta [V] en `analysis.md`. Nada de "he visto vuestra web".
4. Una frase sobre qué les cuesta eso (clientes, reservas, tiempo), sin exagerar.
5. UNA sola petición: una llamada corta de 10 minutos, o permiso para enviarles un mini-informe
   gratuito. Nunca dos.
6. Sin urgencia falsa, sin miedo, sin halagos vacíos, sin falsa familiaridad y sin cifras que
   no puedas respaldar.
7. No menciones fallos de seguridad como argumento de venta (ver `security-disclosure.md`).
8. Identifícate y ofrece la baja en una línea final (LSSI).
9. Tres asuntos alternativos, máximo 8 palabras cada uno, sin mayúsculas gritonas ni emojis.
10. Si el potencial es bajo, no se escribe email.

## Cuando el motivo es renovar la web

Lo que más funciona es lo que el lector puede comprobar en 10 segundos desde su móvil.

- Observa, no juzgues: "en el móvil se ve la versión de escritorio en miniatura", no "vuestra
  web es antigua" ni "está mal hecha".
- Cuenta lo que pasa en el negocio ("quien llega desde Google no ve cómo reservar"), no la
  tecnología ("usáis jQuery 1.8").
- Usa las frases de `derived/renewal.json` (`top_reasons`) y solo si el veredicto es `nueva` o
  `mejorar`. Con `mantener` no se escribe.
- No menciones nunca quién la hizo ni critiques a su proveedor.
- Una sola observación de diseño o claridad, más una de negocio, como mucho.

## Asuntos que funcionan

- "Una idea para la web de {{empresa}}"
- "Vuestra ficha de Google y la web"
- "Algo que mejorar en {{empresa}} antes de temporada"

## Versión WhatsApp (si se pide)

Más corta aún (40-60 palabras), sin asunto, una observación y la misma petición.

## Ejemplo del tono

> Hola, equipo de {{empresa}}:
>
> Soy Pablo, desarrollador en Ibiza. Al mirar vuestra web he visto que no tiene versión en
> inglés ni en alemán, y gran parte de vuestras reseñas de Google vienen de turistas.
> Probablemente os estáis dejando reservas por el camino.
>
> Si os interesa, os preparo un mini-informe con tres mejoras concretas, sin compromiso.
> ¿Os lo envío?
>
> Un saludo,
> Pablo · impablo.dev
>
> Si no queréis recibir más mensajes míos, respondedme "baja" y no os escribo más.
