# Hallazgos de seguridad y divulgación responsable

Principio: un fallo de seguridad que ves por casualidad se avisa, no se vende.

## Qué cuenta como hallazgo

Solo lo que aparece en las páginas públicas que `fetch.py` ha descargado de forma normal:

- Instalador de WordPress accesible (`setup-config.php`, `install.php`).
- Listado de directorios abierto ("Index of /").
- Errores de PHP o de base de datos visibles.
- Certificado TLS caducado o inválido; sitio sin HTTPS.
- Cabeceras que revelan versiones concretas o versiones de PHP sin soporte (severidad baja).

## Lo que NO se hace, nunca

- Probar rutas sensibles (`/.env`, `/.git`, `/wp-admin`, `/phpmyadmin`...).
- Completar un instalador, loguearse, probar credenciales o enviar formularios.
- Escanear puertos, hacer fuzzing o lanzar herramientas de pentesting.
- Descargar o guardar datos que no deberías ver. Si por accidente aparecen datos de
  terceros, no los copies: anota solo que existen y avisa.

En España, acceder o intentar acceder a sistemas ajenos sin autorización puede ser delito
(arts. 197 bis y 264 del Código Penal). No es asesoramiento legal.

## Cómo avisar

1. Canal: email corporativo o WhatsApp de la empresa; si hay `security@` o equivalente, ese.
   Si la web la lleva un proveedor identificable, avisa también al proveedor.
2. Mensaje breve con: qué has visto, dónde (URL exacta), por qué importa en una frase, cómo
   se arregla y qué has hecho (nada más que mirar). Plantilla: `templates/email-disclosure.md`.
3. Sin oferta de servicios, sin plazos amenazantes, sin pedir dinero y sin dramatizar.
4. Ofrece comprobar desde fuera cuando lo corrijan.
5. Seguimiento: un solo recordatorio a los 7 días. Si sigue igual y es grave, avisa al
   hosting o a INCIBE-CERT (https://www.incibe.es/incibe-cert).
6. Registra todo en `prospects/<slug>/notes.md` (fecha, canal, respuesta).
7. No publiques nada, ni siquiera anonimizado, mientras siga sin resolver.

## Separación con ventas

- No mezcles el aviso con una propuesta comercial. Mensajes distintos, en momentos distintos.
- Si quieres ofrecer servicios más adelante, espera a que lo hayan resuelto y no uses el
  hallazgo como argumento.
- Estado del pipeline para estos casos: `disclosed`.
