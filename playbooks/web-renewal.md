# ¿Merece web nueva? Rúbrica de valoración

Objetivo: decidir con evidencia si a este negocio le conviene una web nueva, un rediseño parcial
o nada, y tener los argumentos para explicárselo en lenguaje de negocio.

Se puntúa cada dimensión de 0 a 3 y se guarda en `derived/assessment.json`
(`uv run python tools/assess.py <slug>` valida y calcula). `--hints` da una pista calculada
por dimensión; la puntuación final es tuya, viendo las capturas.

| Puntos | Significa |
|--------|-----------|
| 0 | Sin problema o es un punto fuerte |
| 1 | Mejorable, no urge |
| 2 | Problema claro que les cuesta clientes |
| 3 | Grave: frena al negocio o dan mala imagen |

Regla de evidencia: un 1 o más necesita evidencia etiquetada; un 2 o 3 necesita al menos un
`[V: ruta "cita"]` (captura de `raw/screens/`, `derived/*.json` o texto de `derived/text/`).
Si tu puntuación difiere de la pista en 2 o más, explica por qué en `note`.

## Cómo mirar las capturas

Abre con `Read` `raw/screens/desktop-fold.png` y `mobile-fold.png` (lo primero que ve el
visitante) y después `desktop-full.png` y `mobile-full.png`. El aviso de cookies se oculta en
la captura sin aceptarlo (`consent_hidden` en `raw/render.json`): no lo valores ni como fallo ni
como gancho. Si `stylesheets_failed` no está vacío, esa captura salió sin estilos: no puntúes el
aspecto con ella (`[N/V]`). Las medidas de `raw/render.json` son de laboratorio. Si no hay
capturas (sin Chrome), puntúa solo con HTML y márcalo `[N/V]`
en la sección de limitaciones. No des por vista una captura que no has abierto.

## El test de los 5 segundos

Mira solo la captura `desktop-fold.png` y `mobile-fold.png`, y lo que ve alguien al entrar,
como si lo vieras 5 segundos. Antes de leer más, contesta con `yes`, `partial` o `no`:

| Pregunta | Clave en el JSON |
|----------|------------------|
| ¿Sé qué hacen o venden? | `what_they_do` |
| ¿Sé para quién es? | `for_whom` |
| ¿Sé dónde están o a quién sirven? | `where` |
| ¿Sé qué debo hacer ahora (llamar, reservar, comprar)? | `next_action` |

Las respuestas puntúan `clarity` (la herramienta lo calcula como pista). Además, anota:

1. **`business_lines`: ¿se reconoce cada línea de negocio?** Lista cada cosa que el negocio
   hace o vende según la web, la ficha de Google o su propio menú (restaurante, talleres, comidas
   de grupo, tienda...). Para cada una: `visible` = `yes` si se ve a primera vista en la primera
   pantalla o en el menú con un nombre claro (Carta, Restaurante, Reservar), `partial` si solo
   está en un sitio secundario o con un nombre ambiguo, `no` si no se reconoce (solo en una
   imagen, en una frase perdida, o ausente). Una línea de la ficha de Google que no se ve en la
   web es un `no` con `source: google`.
2. **`identity_check`: ¿la web cuenta lo mismo que Google?** Lo que la web dice que es el
   negocio (`web_says`) frente a lo que dice la ficha (`google_says`: categoría, fotos como
   "Carta restaurante", reseñas). Obligatorio si hay `raw/gbp.md`. Ejemplo típico y muy
   vendible: en Google son restaurante y la web habla solo de eventos y talleres.

Ambos suben la pista de `clarity` y son los dos mejores ángulos de venta
(`playbooks/sales-angles.md`). Apoyo mecánico en
`derived/first_screen.json`: H1, texto de la primera pantalla, botones, menú. Un H1 tipo
"Bienvenidos", una foto sin texto o un menú de 12 entradas son causas típicas.

## Dimensiones

### visual_design: aspecto y época

- 0: se ve actual: jerarquía clara, tipografía cuidada, fotos propias y buen espaciado.
- 1: correcta pero genérica o con detalles viejos (iconos, sombras, botones).
- 2: se ve de hace 5-10 años: sliders, fuentes por defecto, bloques apretados, fotos flojas.
- 3: se ve de hace más de 10 años: tablas, colores planos, GIFs, Flash, texto sin jerarquía.

Apóyate en `derived/legacy.json` (`estimated_era`, `design_signals`). Una época vieja con buen
resultado visual no es un 3: puntúa lo que ves.

"Se ve antigua o fea" es subjetivo: justifícalo con esta lista, mirando `desktop-fold.png`:

- **Fotos**: ¿propias y buenas, o flojas, pequeñas, mal recortadas o de stock genérico?
- **Jerarquía**: ¿se distingue lo importante (nombre, qué ofrecen, botón) o todo pesa igual?
- **Tipografía**: ¿una o dos fuentes con tamaños coherentes, o mezcla sin criterio y texto pequeño?
- **Espacio y orden**: ¿respira y está alineado, o bloques apretados y desiguales?
- **Color**: ¿paleta coherente con la marca o colores sueltos?
- **Detalles de época**: sombras y biseles, bordes gruesos, iconos antiguos, banners, sliders.
- **Coherencia con el negocio**: ¿la web transmite el nivel de lo que venden? Un restaurante
  con buena cocina y una web cutre es una desconexión: es un buen argumento de venta.

### clarity: se entiende el negocio

Ver el test de los 5 segundos. Puntúa también el mensaje: propuesta de valor concreta frente
a eslóganes vacíos ("calidad y confianza"), jerga, menús confusos, demasiado texto sin
estructura.

### usability: ¿es intuitiva?

Hazte la prueba de las tres tareas, como un cliente nuevo desde el móvil, con las capturas y el
menú (`nav_labels`):

1. Saber qué ofrecen (ya está en el test de los 5 segundos).
2. Llegar a lo principal: la carta, los servicios, los precios o la reserva, en 3 toques o menos.
3. Contactar o reservar sin buscar.

- 0: las tres salen a la primera, el menú tiene nombres claros y pocas entradas.
- 1: se consigue, con alguna duda (nombres ambiguos, un paso de más).
- 2: hay que buscar: menú largo o con nombres poco claros, lo importante escondido en imágenes o
  en el pie, botones que no parecen botones.
- 3: un cliente nuevo no consigue llegar a lo principal sin ayuda.

Causas típicas: menú de más de 8 entradas, la sección importante con un nombre raro ("Experiencias
gastronómicas" en lugar de "Restaurante"), textos solo dentro de imágenes, ningún botón de acción en
la primera pantalla. Pista automática en `first_screen.json` (`nav_labels`, `ctas`, `hero_words`).

### mobile: móvil

Muchos visitantes llegarán desde el móvil, así que se mira aparte. Usa `mobile-fold.png` y `render.json`.

- 0: se adapta y se lee bien.
- 1: se adapta con detalles (botones pequeños, imágenes enormes).
- 2: se rompe en parte: texto diminuto, menú inutilizable, elementos cortados.
- 3: no está adaptada: aparece la versión de escritorio reducida o hay scroll horizontal.

### conversion: ¿les es fácil contactar o comprar?

- 0: acción principal clara en la primera pantalla, teléfono/WhatsApp/reserva a un clic.
- 1: se puede contactar pero está escondido o hay fricción.
- 2: hay que buscar cómo contactar, o solo hay un formulario largo o un email en texto.
- 3: no hay forma obvia de contactar o reservar.

Mira `ctas`, `contact` y `contact_in_header` de `first_screen.json`.

### technology: obsolescencia técnica

Basada en `legacy.json` (`tech_signals`): WordPress < 6, PHP < 8.1, jQuery < 3, Bootstrap 2-3,
Universal Analytics, sin HTTPS, ASP clásico, Drupal 7, Magento 1... Una versión vieja es una
señal de mantenimiento, NO un fallo de seguridad: no lo presentes como tal.

- 0: pila actual o mantenida.
- 1: alguna pieza vieja sin impacto visible.
- 2: varias piezas fuera de soporte o analítica rota.
- 3: base obsoleta que impide mejorar sin rehacer (ASP clásico, Flash, sin HTTPS, CMS descatalogado).

### seo_foundation

Estructura mínima: títulos, descripciones, H1, schema, sitemap, indexación. Pista desde
`triage.json`. Esto es fundamento, no estrategia de posicionamiento (fase 2).

### trust: confianza

Señales: reseñas o testimonios, quiénes son, dirección, horarios, redes, aviso legal y
privacidad, fotos reales. Pista desde `first_screen.json` (`trust`).

### content: contenido

Actualizado, completo, en los idiomas de su cliente (en las Pitiusas, inglés y a menudo
alemán, ver `playbooks/local-seo-ibiza.md`), sin texto de relleno ni años pasados. Una
temporada sin actualizar en un negocio turístico es un 1; lorem ipsum o "en construcción", un 3.

### performance

Peso y velocidad (`raw/render.json`). Pista automática por peso, LCP y tamaño de imágenes. Es
medida de laboratorio: úsala para comparar y para webs claramente pesadas, no como cifra de
campo.

## Veredicto

`assess.py` suma `peso × puntuación / 3` y da:

- **nueva** (≥ 55, o disparador): web nueva. Es la propuesta cuando visual, móvil o base
  técnica están en 3, o cuando varias dimensiones graves se suman.
- **mejorar** (30 a 54): rediseño parcial o mejoras concretas sobre la web actual.
- **mantener** (< 30): la web cumple. No se vende web; como mucho, algo puntual.

## Razones para NO vender web nueva (`counter_signals`)

Anota siempre que existan (puede ser lista vacía, pero piénsalo antes de dejarla así):

- La web es reciente (menos de 2 años) y cuidada: probablemente la hizo una agencia buena.
- Está en una plataforma cerrada (Wix, Squarespace, Shopify) y bastaría con mejorarla ahí.
- El problema real no es la web (ficha de Google, reseñas, precio, local cerrado).
- El negocio parece inactivo o no tiene capacidad de pago aparente.
- Ya se contactó recientemente o tienen relación con otro proveedor.

## Cómo convertir los problemas en argumentos (`top_reasons`)

Máximo 5, de mayor a menor impacto, cada uno con una frase en lenguaje de negocio:

| Problema | Frase que funciona |
|----------|--------------------|
| No adaptada a móvil | "Quien os busca desde el móvil ve la web de escritorio en miniatura." |
| No se entiende al entrar | "Al entrar no queda claro qué ofrecéis ni cómo reservar." |
| Diseño de hace años | "La web transmite menos calidad que el servicio que dais." |
| Una línea no se reconoce | "En Google sois restaurante, pero en la web cuesta darse cuenta." |
| Web y Google no coinciden | "En Google aparecéis como X y la web habla de Y." |
| No es intuitiva | "Cuesta encontrar la carta y cómo reservar: hay que buscarlo." |
| Sin vía clara de contacto | "Hay que buscar cómo contactaros; mucha gente no lo hará." |
| Tecnología sin soporte | "Cada cambio os cuesta más y hay cosas que ya no se pueden mejorar." |
| Solo en un idioma | "Vuestros clientes son de fuera y la web no les habla." |

Reglas: nada de insultar la web ni a quien la hizo, nada de exageraciones, y NUNCA un hallazgo
de seguridad como argumento (`playbooks/security-disclosure.md`). `assess.py` rechaza frases con
palabras de seguridad.

## Formato de `derived/assessment.json`

```json
{
    "business_summary": "Clínica dental en Santa Eulària; la home lista servicios sin precios.",
    "five_second_test": {"what_they_do": "yes", "for_whom": "partial", "where": "yes", "next_action": "no"},
    "dimensions": {
        "visual_design": {"score": 2, "evidence": ["[V: raw/screens/desktop-fold.png]", "[V: derived/legacy.json \"legacy_slider\"]"], "note": ""},
        "clarity": {"score": 1, "evidence": ["[V: derived/text/home.txt \"Dentista en Santa Eulària\"]"]},
        "usability": {"score": 2, "evidence": ["[V: raw/screens/mobile-fold.png]"]},
        "mobile": {"score": 0, "evidence": []},
        "conversion": {"score": 2, "evidence": ["[V: derived/first_screen.json \"ctas\"]"]},
        "technology": {"score": 1, "evidence": ["[V: derived/legacy.json \"jquery_old\"]"]},
        "seo_foundation": {"score": 1, "evidence": ["[V: derived/triage.json \"no_schema\"]"]},
        "trust": {"score": 1, "evidence": ["[D]"]},
        "content": {"score": 0, "evidence": []},
        "performance": {"score": 1, "evidence": ["[V: raw/render.json \"images_over_300kb\"]"]}
    },
    "business_lines": [
        {"name": "Restaurante", "source": "google", "visible": "no", "evidence": ["[V: raw/screens/desktop-fold.png]", "[V: raw/gbp.md \"Carta restaurante\"]"]},
        {"name": "Talleres", "source": "web", "visible": "partial", "evidence": ["[V: derived/first_screen.json \"nav_labels\"]"]}
    ],
    "identity_check": {
        "web_says": "Eventos y talleres de cocina local",
        "google_says": "Restaurante (categoría y fotos de la carta)",
        "match": "partial",
        "evidence": ["[V: raw/gbp.md \"Restaurante\"]", "[V: derived/text/home.txt]"]
    },
    "counter_signals": ["Web de 2023 con constructor propio"],
    "top_reasons": [
        {"dimension": "conversion", "pitch": "Hay que buscar cómo pedir cita."}
    ]
}
```
