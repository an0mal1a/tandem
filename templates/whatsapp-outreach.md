# Secuencia de contacto: {{empresa}}

Canal: whatsapp
Objetivo: {{clave de «objectives» en config/outreach.yaml: boceto (por defecto), contacto, venta...}}
Para: {{móvil de su ficha de Google o de su web, con prefijo: +34 6XX XXX XXX}}
Ángulo: {{el hecho principal en una línea, o la idea si no hay hecho}}
Lector: {{perfil de playbooks/reader-profiles.md}}

## WhatsApp
Hola, soy Pablo, {{media frase: hago webs (y programas) aquí en Ibiza}}. {{Un hecho probado en
lenguaje de su cliente, o algo bueno y verdadero + una idea concreta.}} ¿{{UNA pregunta
cerrada con lo que ofrece el objetivo; por defecto: os preparo un boceto gratis, sin compromiso}}?

---
## Notas internas (no se envían)

- «{{frase del mensaje}}» -> [V: {{ruta de raw/ o derived/}} "{{cita}}"]
- Teléfono: [V: raw/gbp.md "Teléfono"] (móvil según `uv run python tools/phones.py`)
- Por qué WhatsApp: no hay ningún email publicado (web, aviso legal, ficha).
- Qué NO se ha dicho a propósito (y por qué): ...

(Un solo mensaje, 15-60 palabras según el objetivo, sin seguimientos. Sin enlaces ni línea de procedencia: la
añade la bandeja desde config/outreach.yaml. Reglas en playbooks/whatsapp-style.md.)
