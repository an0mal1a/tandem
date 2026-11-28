# {{nombre}}: análisis de prospección

- URL: {{url}}
- Slug: {{slug}}
- Fecha: {{fecha}}
- Puntuación de oportunidad técnica: {{opportunity_score}}/100
- ¿Web nueva?: {{renewal}} ({{renewal_score}}/100)
- Potencial como cliente: {{potencial}}
- Dificultad SEO: {{dificultad}}

> Etiquetas de evidencia. `[V: ruta "cita opcional"]` visto en un archivo de `raw/` o
> `derived/`. `[D]` deducido. `[N/V]` no verificable. Toda afirmación lleva una.

## 1. Ficha de la empresa

- A qué se dedica y a quién vende: ...
- Ubicación, tamaño aparente y actividad: ...
- Cómo gana dinero y qué quiere que haga el visitante (reservar, llamar, comprar): ...

## 2. Tecnología de la web

| Tecnología | Categoría | Versión | Evidencia |
|------------|-----------|---------|-----------|
| ... | ... | ... | [V: derived/stack.json] |

## 3. Estado técnico y on-page

- Responsive, HTTPS, velocidad percibida: ...
- Títulos, descripciones, H1, schema, imágenes: ...
- Aviso legal, privacidad y cookies: ...
- Canales de contacto y conversión (formulario, teléfono, WhatsApp, reservas): ...

## 4. Ficha de Google y SEO local

- Datos de la ficha (categoría, valoración, reseñas, fotos, horarios): ...
- Coherencia de nombre, dirección y teléfono: ...

## 5. SEO: dificultad y plazo

Dificultad SEO: ... (x/12). Estimación [con datos de DataForSEO | sin datos de herramienta].

- ...

Plazo realista: ...

## 6. ¿Necesitan web nueva?

Veredicto: nueva / mejorar / mantener (x/100). Época estimada del diseño: ... [D]

Test de los 5 segundos (capturas de `raw/screens/`): qué hacen ..., para quién ..., dónde ...,
qué hacer ... [V: raw/screens/desktop-fold.png]

Líneas de negocio (¿se reconocen a primera vista?): restaurante ..., talleres ..., ... [V: ...]

Web vs ficha de Google (`identity_check`): la web dice ... y Google dice ... [V: raw/gbp.md "..."]

| Dimensión | Puntos (0-3) | Evidencia |
|-----------|--------------|-----------|
| Diseño visual | ... | [V: ...] |
| Claridad del negocio | ... | [V: ...] |
| Usabilidad (¿es intuitiva?) | ... | [V: ...] |
| Móvil | ... | [V: ...] |
| Conversión | ... | [V: ...] |
| Tecnología | ... | [V: ...] |
| SEO base | ... | [V: ...] |
| Confianza | ... | [V: ...] |
| Contenido | ... | [V: ...] |
| Rendimiento | ... | [V: ...] |

A favor de renovar (máx. 5, ya redactadas en lenguaje de negocio): ... [V: derived/renewal.json]

En contra o dudas (`counter_signals`): ... [D]

## 6b. Oportunidades priorizadas (máximo 5)

1. **Título.** Problema → consecuencia para su negocio → qué podría hacer yo. [V: ...]

## 7. Potencial como cliente

Alto / Medio / Bajo, y por qué (necesidad real, capacidad de pago aparente, señales de que les
importa la web, encaje con `config/profile.md`).

## 8. Hallazgo de seguridad

Solo si lo hay. Qué se ve, dónde, severidad y por qué importa. Esto NO va en el email comercial:
se gestiona con `/disclose`.

## 9. Siguiente paso recomendado

...

## Limitaciones

Qué no se pudo verificar y por qué (Google Maps no accesible, sin datos de DataForSEO,
scripts cargados tarde, etc.).
