---
version: 1
slug: "templates-review-html"
primary_target: "templates/review.html"
related_targets: ["templates/lead.html"]
---

# Bandeja de prospección (review.html + lead.html)

Mode: operate. Audiencia: Pablo, solo, en el portátil, sesión semanal tras el lote del lunes.
Tarea: primero cribar rápido (sí/no con puntuación, porqué y captura); después, con los que le
interesan, leer el análisis completo y copiar el borrador. Restricciones: Flask + Jinja, sin
JavaScript, CSP estricta (estilos, imágenes y fuentes solo propios), español, accesibilidad
actual (skip link, aria-current, etiquetas ocultas, foco visible).

## Direction contract

THESIS: Cada prospecto es una ficha de escaparate de inmobiliaria de Ibiza: la puntuación ocupa
el sitio del precio. Rechaza la bandeja tipo CRM (lista gris, pastillas de color, panel lateral).

OWN-WORLD: Fondo de piedra marés claro (#ecebe6), fichas de cartulina blanca con sombra de
cristal, barra superior añil de agencia (#232f78) con subrayado ámbar en la pestaña activa,
franja superior de color por banda (bermellón caliente, ámbar templado, pizarra frío) y una
pegatina en diagonal con la banda. Archivo variable: cifras condensadas y pesadas, texto a
ancho normal. Tres tintas + acento; todas las cifras tabulares.

STORY: Pablo entra, ve cuántos calientes y templados hay esta semana, recorre la rejilla
leyendo cifra, nombre, desglose y captura, decide en la misma ficha y abre el detalle de los
que ya tienen análisis para leerlo y copiar el email.

FIRST VIEWPORT: Barra añil de 64px (marca, pestañas con recuento, fecha del último lote).
Cabecera con título de la pestaña y tres cifras resumen a la derecha. Rejilla de tres fichas
por fila a 1440: franja de banda, captura móvil recortada arriba con la pegatina, cifra /100
a 64px, nombre, municipio y sector, fila de cuatro datos (Sector, Actividad, Hueco, Contacto),
propuesta, veredicto de web, celda fija de estado del análisis y botones al pie
(Me interesa primario añil).

FORM: Escaparate de inmobiliaria, candidato 3 de 7 de la lista propia. seed:e88518d0108081a3.
Raises: nada desaparece (descartado se marca, sigue en Todos), estado en celda fija con marca
llena o vacía, la captura es el único color además de la banda, una cifra a tres tamaños fijos.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
