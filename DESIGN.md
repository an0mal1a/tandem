---
name: Prospección Ibiza
description: Bandeja local de prospección con aspecto de SaaS claro y compacto; carril lateral, panel de trabajo blanco y azul cian para la acción.
colors:
  shell: "#f2f4f7"
  panel: "#ffffff"
  raise: "#f9fafc"
  hover: "#f4f7fa"
  ink: "#0f172a"
  ink-2: "#334155"
  muted: "#5a6a80"
  faint: "#a3afbf"
  icon: "#7b8aa0"
  line: "#e2e7ee"
  line-soft: "#edf0f4"
  accent: "#0277b8"
  accent-hover: "#02649b"
  accent-ink: "#035a8c"
  accent-bright: "#0ea5e9"
  accent-tint: "#e9f6fd"
  accent-line: "#b8e1f7"
  tone-slate-bg: "#f0f3f7"
  tone-slate-fg: "#475569"
  tone-slate-dot: "#94a3b8"
  tone-indigo-bg: "#eef0fe"
  tone-indigo-fg: "#4338ca"
  tone-indigo-dot: "#6366f1"
  tone-violet-bg: "#fbeefd"
  tone-violet-fg: "#a21caf"
  tone-violet-dot: "#d946ef"
  tone-teal-bg: "#e6f6f3"
  tone-teal-fg: "#0f6b61"
  tone-teal-dot: "#14b8a6"
  tone-amber-bg: "#fdf5e1"
  tone-amber-fg: "#935606"
  tone-amber-dot: "#f59e0b"
  tone-emerald-bg: "#e9f8ee"
  tone-emerald-fg: "#15803d"
  tone-emerald-dot: "#22c55e"
  tone-rose-bg: "#fdedf0"
  tone-rose-fg: "#b91c3c"
  tone-rose-dot: "#f43f5e"
  tone-navy-bg: "#e7ebf3"
  tone-navy-fg: "#1e293b"
  tone-navy-dot: "#1e293b"
typography:
  display:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "24px"
    fontWeight: 650
    lineHeight: 1.1
    letterSpacing: "-0.025em"
    fontFeature: "\"tnum\""
  headline:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "19px"
    fontWeight: 650
    lineHeight: 1.25
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "17px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  section:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "13.5px"
    fontWeight: 650
    lineHeight: 1.4
    letterSpacing: "-0.005em"
  body:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "\"cv11\", \"ss01\""
  body-sm:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "11px"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "0.05em"
  mono:
    fontFamily: "ui-monospace, SF Mono, Cascadia Mono, Roboto Mono, Menlo, monospace"
    fontSize: "12px"
    fontWeight: 400
    letterSpacing: "-0.01em"
rounded:
  xs: "4px"
  chip: "6px"
  sm: "7px"
  md: "8px"
  inset: "9px"
  lg: "10px"
  work: "14px"
  pill: "99px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  panel: "20px"
  gutter: "24px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.panel}"
    typography: "{typography.section}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
    textColor: "{colors.panel}"
  button-secondary:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  button-secondary-hover:
    backgroundColor: "{colors.hover}"
    textColor: "{colors.ink}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  button-sm:
    rounded: "{rounded.sm}"
    padding: "0 10px"
    height: "28px"
  input:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "0 10px"
    height: "32px"
  select-set:
    backgroundColor: "{colors.accent-tint}"
    textColor: "{colors.accent-ink}"
    rounded: "{rounded.md}"
    height: "32px"
  chip:
    typography: "{typography.body-sm}"
    rounded: "{rounded.chip}"
    padding: "0 8px"
    height: "22px"
  chip-btn:
    backgroundColor: "{colors.accent-tint}"
    textColor: "{colors.accent-ink}"
    rounded: "{rounded.pill}"
    padding: "0 11px"
    height: "28px"
  nav-item:
    textColor: "{colors.ink-2}"
    rounded: "{rounded.md}"
    padding: "0 8px"
    height: "32px"
  nav-item-active:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
  segmented-on:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.accent-ink}"
    rounded: "{rounded.sm}"
    height: "27px"
  row-selected:
    backgroundColor: "{colors.accent-tint}"
    textColor: "{colors.accent-ink}"
  work-panel:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.work}"
  side-panel:
    backgroundColor: "{colors.raise}"
    width: "368px"
  mail-card:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.lg}"
  thread-item-current:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.inset}"
    padding: "10px 12px"
---

# Design System: Prospección Ibiza

## Overview

**Creative North Star: "El escritorio en calma"**

Un espacio de trabajo SaaS claro, suave y compacto para la prospección de una sola persona. La referencia confirmada es la familia Warmbly (email en frío) y Linear (acabado y densidad): un carril lateral sobre un fondo pizarra frío, un único panel de trabajo blanco con esquinas amplias y, dentro, listas densas que se abren en un panel lateral sin perder el sitio. Nada grita: los números se leen en cifras tabulares, los estados son chips tintados con punto y el único color con voz propia es el azul cian, reservado para lo que se puede pulsar, lo elegido y el foco.

La densidad es de herramienta, no de folleto: texto base de 13,5 px, filas de dos líneas, controles de 32 px, márgenes interiores de 24 px en el panel y 20 px en los paneles laterales. La profundidad es casi plana: líneas de 1 px de pizarra y tonos de superficie (blanco, `raise`, `shell`) separan las zonas; la sombra solo despega el panel de trabajo y lo seleccionado.

El movimiento firma es el embudo: una barra proporcional segmentada por fases, con leyenda y recuentos, que a la vez es el filtro de fase (en Hoy y en Prospectos). El mundo antiguo de hoja de cálculo (letras de columna, números de fila, barra de fórmulas, pestañas de hoja abajo) está descartado de forma explícita.

**Key Characteristics:**
- Carril de 236 px sobre pizarra fría; panel de trabajo blanco con radio de 14 px.
- Inter autoalojada, 13,5 px, cifras tabulares en todo número.
- Un acento cian (#0277b8) solo para acción, selección y foco; los estados nunca usan el acento.
- Ocho tonos de estado (fondo, texto, punto) aplicados con clases `t-*`.
- Lista + panel lateral fijo como patrón de trabajo principal.
- Iconos SVG estilo Lucide en sprite, trazo 1,75, 16 px.
- Sin JavaScript ni estilos en línea: todo estado se expresa con enlaces, formularios y clases.

## Colors

Neutros fríos de pizarra con un único azul cian de acción y una paleta de tonos de estado tintados.

### Primary
- **Cian de acción** (accent): botón primario, enlaces, icono de la sección activa, flecha de orden activa, anillo de foco, borde del campo enfocado y caret. Pasa AA con texto blanco; por eso es el que lleva texto encima.
- **Cian hundido** (accent-hover): hover de botones primarios y enlaces.
- **Cian tinta** (accent-ink): texto sobre fondo tintado de acento: fila elegida, filtro aplicado, segmento pulsado, avisos.
- **Cian vivo** (accent-bright): solo rellenos sin texto: el medidor de «Enviados hoy», el punto del tono acento y el degradado de la marca. Nunca como color de texto ni de fondo de botón.
- **Cian velado** (accent-tint) y **Línea cian** (accent-line): fondo y borde de lo elegido (fila seleccionada, select con valor, `chip-btn`, aviso flash, borde del hilo abierto).

### Neutral
- **Pizarra fría** (shell): fondo de la aplicación y del carril.
- **Blanco de panel** (panel): panel de trabajo, tarjetas de email, botones secundarios, campos.
- **Blanco elevado** (raise): paneles laterales, lista de conversaciones, cabeceras de tabla, cuerpo del hilo, pie de los emails.
- **Hover** (hover): fondo al pasar por filas, tareas y botones.
- **Tinta** (ink): títulos, nombres de fila, cifras. **Tinta 2** (ink-2): texto corrido secundario y etiquetas de navegación.
- **Gris apagado** (muted): metadatos, subtítulos, cabeceras de tabla. Mantiene AA sobre blanco y sobre `raise`.
- **Gris tenue** (faint): solo marcas decorativas (separadores de miga, guiones de vacío). No lleva información.
- **Gris de icono** (icon): iconos de navegación, cabeceras de tarjeta y secciones del panel. Vive como valor repetido en el CSS, no como variable.
- **Línea** (line) y **Línea suave** (line-soft): bordes de estructura y divisiones entre filas.

### Tonos de estado
Cada tono aporta tres valores (fondo, texto y punto) y se aplica con `t-<tono>` sobre chips, puntos, medidores, puntuaciones y tramos del embudo.
- **slate**: por revisar, descartado, cerrado, sin valorar; el tono por defecto.
- **indigo**: aprobado por la IA, decisión «analizar».
- **violet** (fucsia): en análisis y procesos en marcha (incluido el indicador vivo de la barra superior y el contador de Lotes).
- **teal**: borrador listo.
- **amber**: en secuencia, dudoso, sin email, seguimientos que vencen, banda templada.
- **emerald**: respondió, interesado, recibido, banda caliente, correo configurado.
- **rose**: baja, rebote, fallo, competencia, correo sin configurar.
- **navy**: ganado.

### Named Rules
**The Cyan Is a Verb Rule.** El acento significa «puedes hacer esto» o «esto es lo elegido». Ningún estado de negocio usa el cian; si un estado necesita color, sale de los tonos.

**The Bright Fill Rule.** #0ea5e9 rellena, no escribe. Todo texto o fondo con texto encima usa `accent` o `accent-ink`.

**The Three-Value Tone Rule.** Un tono nuevo se define completo (fondo, texto, punto) como clase `t-*`; nunca se pinta un chip con un color suelto.

## Typography

**Body Font:** Inter variable autoalojada (latin + latin-ext, pesos 400–700), con `ui-sans-serif, system-ui` de reserva.
**Label/Mono Font:** `ui-monospace` del sistema, solo para claves, rutas y modelos.

**Character:** Una sola familia sin serifa en pesos intermedios (450, 550, 650) que da jerarquía por peso y tamaño, no por contraste de familias. Las alternativas `cv11` y `ss01` de Inter y las cifras tabulares le dan el aire de herramienta precisa.

### Hierarchy
- **Display** (650, 24 px, 1,1): cifras de los KPI de Hoy. La puntuación grande del panel sube a 28 px/700.
- **Headline** (650, 19 px, 1,25, −0,02em): título de página y del hilo abierto, con el contador en píldora al lado.
- **Title** (650, 17 px, 1,3): nombre del negocio en el panel lateral y cabecera de la lista de conversaciones.
- **Section** (650, 13,5 px): títulos de tarjeta; los títulos de sección del panel bajan a 12,5 px/650 con icono.
- **Body** (400, 13,5 px, 1,5): texto general; la lectura de emails y la prosa suben a 1,65 de interlínea, con medida de 76–80ch.
- **Body-sm** (12,5 px): metadatos, leyenda del embudo, detalles de tarea; 12 px para subtítulos de celda.
- **Label** (600, 11 px, 0,05em, mayúsculas): solo cabeceras de tabla y grupos del carril (Bandeja, Prospección).
- **Mono** (12 px): rutas de archivo y nombres de proveedor/modelo en Lotes y en la ficha.

### Named Rules
**The Tabular Rule.** Todo número que se compara (puntos, recuentos, fechas, cuotas, KPI) lleva `font-variant-numeric: tabular-nums`.

**The Mono Is for Keys Rule.** La mono es para claves técnicas que se copian; emails y teléfonos van en Inter con la clase de dirección.

**The Two Uppercase Places Rule.** Las mayúsculas espaciadas existen solo en cabeceras de tabla y etiquetas de grupo del carril. No hay antetítulos sobre los títulos.

## Layout

Armazón en rejilla de dos columnas: carril de 236 px y escenario flexible. El escenario tiene una barra superior de 54 px (miga a la izquierda; indicador de análisis en vivo y búsqueda de 300 px a la derecha) y debajo el panel de trabajo, separado 12 px del borde derecho e inferior.

Dentro del panel de trabajo, los patrones de página son:
- **Lista + panel** (Prospectos): tabla flexible y panel lateral de 368 px con su contenido fijo al hacer scroll. La selección viaja en la URL (`?sel=`). Orden del panel: cabecera (nombre, categoría, chips y enlaces) → Siguiente paso + Tu decisión → Revisor IA → puntuación por reglas con desglose plegable → contacto → capturas.
- **Lista + lectura** (Conversaciones e hilo): lista de 336 px fija a la izquierda, panel de lectura con estado, cuerpo del hilo sobre `raise` y compositor abajo. El hilo abierto siempre aparece en la lista, fijado arriba si el filtro lo excluye.
- **Principal + columna** (Hoy, ficha): contenido flexible y columna de 360 px sobre `raise`.
- **Franjas** (KPI de Hoy, lanzadores de Lotes): celdas iguales separadas por líneas verticales de 1 px, sin tarjetas.

Ritmo: márgenes laterales de 24 px en el panel de trabajo, 20 px en paneles laterales, 14 px dentro de los emails; separaciones de 8 px entre controles y de 12 px entre bloques. Filtros en una sola fila: un select por propiedad, botón «Filtrar» y chip de búsqueda quitable.

Puntos de corte:
- **1500 px**: se oculta la columna de actividad de Prospectos.
- **1320 px**: el panel lateral baja a 344 px y las columnas a 320 px; KPI en 3 columnas y lanzadores en 2.
- **1100 px**: todo pasa a una columna; el panel va debajo de la lista y la tabla gana scroll horizontal.
- **860 px**: el carril se convierte en fila superior con navegación horizontal; se ocultan la cuota y el pie; Conversaciones apila lista y lectura.

## Elevation & Depth

Casi plano. La profundidad la dan los tonos de superficie (shell → panel → raise) y las líneas de 1 px. Hay dos sombras suaves y frías, y solo las llevan el panel de trabajo, los controles en reposo y lo que está elegido.

### Shadow Vocabulary
- **Contacto** (`0 1px 2px rgba(15, 23, 42, .05)`): botones, búsqueda, tarjeta de cuota, ítem de navegación activo, pestaña y segmento activos.
- **Despegue** (`0 1px 2px rgba(15, 23, 42, .04), 0 6px 16px -6px rgba(15, 23, 42, .10)`): panel de trabajo, hilo abierto en la lista, captura en hover.
- **Botón primario** (`0 1px 2px rgba(2, 100, 155, .28), inset 0 1px 0 rgba(255, 255, 255, .14)`): solo el botón primario y la marca.
- **Anillo de campo** (`0 0 0 3px rgba(2, 119, 184, .16)`): campo enfocado, con borde `accent`.

### Named Rules
**The Selection Lifts Rule.** Lo elegido (sección actual, pestaña, segmento, hilo abierto) pasa a blanco con borde y sombra de contacto; lo no elegido queda plano sobre su fondo.

**The No Shadow Inside Rule.** Las tarjetas dentro del panel (emails, compositor, disclosure) llevan borde y no sombra.

## Shapes

Esquinas suaves en escala corta: 4 px en el foco y el código, 6 px en chips y puntuaciones, 7 px en botones pequeños y pestañas, 8 px en botones, campos y capturas, 9 px en avisos, segmentados y hilos, 10 px en tarjetas de email y cuota, 14 px solo en el panel de trabajo. Píldora (99 px) para contadores, `chip-btn`, el indicador vivo y los extremos del embudo y los medidores. Los puntos de estado son círculos de 6–7 px. Bordes de 1 px siempre; la única línea discontinua separa un formulario apilado.

## Components

### Buttons
Discretos y precisos: altura fija, icono a la izquierda, peso 550.
- **Shape:** esquinas de 8 px (7 px en `sm`), altura 32 px (28 px en `sm`).
- **Primary:** fondo cian de acción, texto blanco, borde algo más oscuro y sombra de botón primario. Uno por zona de decisión (Revisar y enviar, Analizar a fondo, Enviar ahora, Lanzar lote).
- **Secondary:** blanco con borde `line` y sombra de contacto; en hover, fondo `hover` y borde más marcado.
- **Ghost:** sin fondo ni borde, texto apagado; para «Quitar», «No enviar este», «Quitar filtros».
- **Disabled:** opacidad .45, sin sombra.
- **Contador en botón:** píldora blanca translúcida con el número dentro del primario.

### Chips
- **Style:** 22 px de alto, esquina de 6 px, fondo y texto del tono, punto de 6 px opcional. 20 px dentro de contactos y lista de hilos.
- **chip-btn:** píldora cian velada para quitar un filtro activo (la búsqueda).

### Segmented control
Pastilla gris de 2 px de relleno con botones POST; el pulsado (`aria-pressed`) pasa a blanco con texto cian tinta, anillo de línea cian y sombra de contacto. Se usa para «Tu decisión» y «Marcar como».

### Inputs / Fields
- **Style:** blanco, borde `line`, 8 px, 32 px de alto; los select llevan chevron SVG propio.
- **Focus:** borde cian de acción y anillo de 3 px al 16 %.
- **Filtro aplicado:** el select con valor se tiñe de cian velado con texto cian tinta.
- **En email:** los campos del editor van sin borde hasta el hover; el textarea enfocado muestra un borde interior de 2 px cian.

### Navigation
- **Carril:** marca Tándem (el símbolo de dos piezas de `branding/`, 28×25 px, en cian vivo y acento, con «Tándem» en Inter 700 a 16 px y «Prospección · Ibiza» debajo en `muted`), tarjeta «Enviados hoy» con medidor, grupos con etiqueta en mayúsculas (Bandeja, Prospección, Configuración) y estado del correo al pie. El favicon es el mismo símbolo.

### Settings
Pestañas de sección encima de un formulario de filas a dos columnas (etiqueta y ayuda a la izquierda, 300 px; control a la derecha), agrupadas con cabecera de 13,5 px y separadas por `line-soft`. Interruptor de 34×20 px en cian, días de la semana como casillas de 32 px, sectores como acordeones con borde de 9 px (el de «Añadir» con borde discontinuo). Errores en rosa bajo el campo. Barra de acciones fija abajo, blanca translúcida. Las vistas previas HTML van en un iframe aislado (sin scripts) con borde de 9 px.
- **Ítem:** 32 px, icono gris + texto `ink-2`; hover con velo de tinta al 4,5 %; actual en blanco con borde, sombra de contacto e icono cian.
- **Contadores:** píldora gris; Seguimientos en ámbar, Lotes en violeta y Conversaciones en rosa macizo con texto blanco (respuestas sin leer).
- **Miga:** gris con chevrons tenues; el nodo actual en tinta 550.

### Tables
Cabecera fija sobre `raise` con etiquetas en mayúsculas; celdas de 7×10 px, primera y última con 24 px; filas de dos líneas (nombre en 600 + subtítulo de 12 px). Cabeceras ordenables con flecha y color cian tinta en la activa. En Prospectos la fila entera es un enlace estirado al panel; la elegida se tiñe de cian velado. Fechas relativas («hace 3 h») con la absoluta en `title`.

### Meters and score
Barra de 6 px (4 px en el desglose) con relleno del punto del tono; las proporciones se reparten con clases `w-0`…`w-100` por la CSP. Puntuación en celda: rectángulo de 22 px tintado por banda (caliente emerald, templada amber, resto slate).

### Email card and composer
Tarjeta de 10 px con borde, sin sombra: cabecera con paso y estado, campos Para/Asunto en filas de 40 px, cuerpo en Inter 13,5/1,65, avisos del lint (duro en rosa, blando en ámbar), vista previa plegable y pie `raise` con acciones. Los entrantes llevan fondo verde muy pálido. El compositor repite la forma y marca el borde con línea cian al enfocar.

### El embudo (signature)
Barra de 10 px con tramos proporcionales separados 3 px, extremos en píldora, coloreados por el tono de cada fase (Por revisar slate, Aprobados indigo, En análisis violet, Borrador teal, En secuencia amber, Respondió emerald, Ganado navy). Debajo, leyenda de enlaces con punto, etiqueta y recuento; elegir una fase atenúa el resto de tramos al 25 % y eleva su enlace. Debajo, «Fuera del embudo» enlaza las etapas cerradas. En la columna de Hoy la leyenda se apila en vertical.

### Empty states
Icono en cuadrado de 40 px con borde interior, título de 14 px/650, texto de hasta 46ch y, si procede, una acción.

## Do's and Don'ts

### Do:
- **Do** reservar el cian (#0277b8) para botón primario, enlaces, selección y foco; foco siempre con contorno de 2 px `accent` y separación de 2 px.
- **Do** expresar cada estado con un tono `t-*` completo (fondo, texto, punto) de los ocho existentes.
- **Do** usar cifras tabulares en todo número y fechas relativas con la absoluta en `title`.
- **Do** abrir el detalle en el panel lateral (lista + panel) y llevar la selección en la URL.
- **Do** separar zonas con líneas de 1 px y tonos de superficie antes que con sombras.
- **Do** dibujar iconos desde el sprite (trazo 1,75, 16 px, `currentColor`) con `aria-hidden`.
- **Do** respetar `prefers-reduced-motion`: todas las transiciones y la animación viva se anulan.
- **Do** mantener la UI sin JavaScript y sin `style=` en línea; proporciones con `w-N`, estados con clases y formularios POST.

### Don't:
- **Don't** volver al aspecto de hoja de cálculo: nada de letras de columna, números de fila, barra de fórmulas ni pestañas de hoja abajo.
- **Don't** pintar un estado de negocio con el acento cian ni usar #0ea5e9 como texto o fondo con texto.
- **Don't** poner antetítulos en mayúsculas sobre los títulos; las mayúsculas espaciadas solo van en cabeceras de tabla y grupos del carril.
- **Don't** usar la mono para emails o teléfonos.
- **Don't** añadir sombras a las tarjetas dentro del panel de trabajo ni sombras duras desplazadas.
- **Don't** usar caracteres tipográficos como iconos; si hace falta un icono, va al sprite.
- **Don't** usar `faint` para texto que haya que leer.
