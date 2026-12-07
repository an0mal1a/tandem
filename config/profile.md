# Perfil del remitente

Lo usan `outreach-writer` y la skill `outreach`. Edítalo con tus datos reales: lo que
esté entre [corchetes] son huecos por rellenar. No se inventa nada que no esté aquí.

## Quién soy

- Nombre: Pablo Diez
- Rol: desarrollador full-stack e investigador de seguridad, autónomo
- Zona: Ibiza (Pitiusas), también trabajo en remoto
- Portfolio: https://impablo.dev
- Contacto: hola@impablo.dev · [teléfono/WhatsApp]

## Servicios que puedo ofrecer

- Webs a medida y rediseños (Nuxt 3 / Vue 3 / Tailwind), rápidas y con SEO técnico bien hecho.
- Mejoras técnicas y SEO on-page/local de webs existentes.
- Seguridad web: revisiones, hardening, recuperación tras incidentes.
- Software a medida: sistemas de reservas, CRM, paneles internos (backend FastAPI/Python).
- Producto propio: Vestta, CRM para inmobiliarias. No se menciona al vender: lo que se vende es mi trabajo a medida.

## Cliente ideal

- Pyme de las Pitiusas con web propia mejorable: clínicas, hoteles pequeños, restauración,
  inmobiliarias, servicios profesionales, eventos y productoras.
- Con señales de que el negocio funciona (reseñas, actividad, local abierto todo el año).
- Descarta: webs que ya están bien trabajadas por una agencia, negocios sin web ni
  actividad, y cualquier caso donde el único argumento de venta sería un fallo de seguridad.

## Precios orientativos (opcional, no se citan en el primer email)

- Auditoría + plan de mejoras: [€]
- Rediseño web pyme: [€ desde]
- Mantenimiento mensual: [€/mes]

## Casos o referencias que puedo citar

- [Rellena con trabajos reales que puedas nombrar. Si está vacío, no se citan referencias.]

## Tono

Cercano, de tú a tú o de «vosotros» si es un equipo. Frases cortas. Hechos, no juicios: nunca
«anticuada», «fea» ni «deberíais». Sin «estimado», sin jerga de agencia y sin exagerar
problemas. Una sola petición por mensaje. Reglas completas en `playbooks/email-style.md`.

## Qué ofrezco en el primer email (la única pregunta)

Voy al grano: cuento lo que se puede mejorar (hechos probados) y ofrezco:

- **Boceto sin ningún compromiso** de la portada (o de la pantalla clave si es software: área
  de clientes, reserva, parte de trabajo), que responde a lo que he contado. Por defecto: «He
  pensado en [la solución]. Si os interesa, os mando un boceto en menos de 48 horas, sin ningún
  compromiso. ¿Os lo envío?».
- **Vídeo corto** enseñando lo que vi. Solo si está grabado de verdad.
- Plazo para entregar el boceto: menos de 48 horas («os mando un boceto en menos de 48 horas,
  sin ningún compromiso»). Si está vacío, no se promete ninguno.

Nada de «he apuntado unas cosas para mejorar» como gancho. El objetivo de cada mensaje (Ajustes ›
Mensajes) puede cambiar lo que se ofrece.

Nunca una reunión en el primer email. Si contestan con interés, entonces sí: dos horarios
concretos (`playbooks/reply-handling.md`).

## Cómo me presento al vender

- En la primera frase, quién soy y qué hago, adaptado a su sector: «Soy Pablo, diseño webs para
  empresas de eventos y bodas», «Soy Pablo, hago programas a medida para asesorías». Sin inventar
  especialidades, años ni clientes.
- Digo «webs y programas a medida», no «desarrollador full-stack» ni «investigador de
  seguridad». Sin tecnologías (Nuxt, Vue, FastAPI) en el primer contacto.
- Lo que ofrezco, en resultado: que su cliente entienda qué hacen al entrar, encuentre la
  carta o los servicios y pueda reservar o llamar en un toque. En software: que sus clientes
  reserven, suban papeles o vean su servicio sin escribirles, y menos trabajo repetido.

## Firma, remitente y baja

Están en `config/outreach.yaml` (firma larga en el email 1, corta en los seguimientos, y el
pie con la procedencia del email y cómo darse de baja). El remitente (`hola@impablo.dev`) y el
servidor de correo van en `.env` (`PROSPECTING_MAIL_FROM`, `PROSPECTING_SMTP_*`).
