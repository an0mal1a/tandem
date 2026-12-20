# Despliegue en Coolify

El repositorio incluye `compose.coolify.yaml` para desplegar la bandeja y su planificador
como un recurso Docker Compose. Este despliegue crea volúmenes nuevos y no migra
ni modifica una instalación existente.

## Instalar

1. En Coolify, crea un recurso desde el repositorio Git y selecciona Docker Compose.
   Configura el archivo Compose como `compose.coolify.yaml`. Se mantiene separado
   del archivo de construcción `Dockerfile` para no cambiar el despliegue existente.
2. Antes de desplegar, configura estas variables en Coolify:

   | Variable | Valor |
   |---|---|
   | `TANDEM_TRUSTED_HOSTS` | El dominio asignado a `web`, sin `https://` |
   | `TZ` | Zona horaria de la instalación; por defecto `Europe/Madrid` |
   | `TANDEM_DATA_KEY` | Opcional. Clave Fernet estable; si se omite, se guarda en el volumen de cuentas |

   HTTPS, cookies seguras y confianza en el proxy quedan activados por la plantilla.
   No publiques el puerto del contenedor directamente: asigna el dominio al servicio
   `web` en Coolify, puerto interno `8765`.
   La bandeja todavía arranca con el servidor de desarrollo de Flask; antes de ofrecer
   la instancia como servicio público de producción, conviene cambiarlo por un servidor
   WSGI de producción.
3. Despliega y abre los logs de `web`. Usa el enlace de un solo uso
   `/configurar?clave=...` que aparece en el registro para crear la cuenta principal.
   El registro de nuevas cuentas se cierra al crearla. Después, configura las claves,
   buzones y proveedores en **Ajustes › Conexiones**.
4. Si vas a usar Claude Code o Codex CLI, inicia sesión desde la terminal del servicio
   `web`; sus sesiones se conservan en volúmenes persistentes.

## Volúmenes y tareas

Compose crea y monta estos volúmenes, compartidos por `web` y `scheduler` cuando
ambos necesitan los mismos datos:

| Volumen | Ruta del contenedor | Contenido |
|---|---|---|
| `tandem_pipeline` | `/app/pipeline` | Cuentas, CRM, claves cifradas, estado y tareas |
| `tandem_prospects` | `/app/prospects` | Evidencias y análisis |
| `tandem_config` | `/app/config` | Configuración persistente de la cuenta principal |
| `tandem_codex` | `/root/.codex` | Inicio de sesión y configuración de Codex |
| `tandem_claude` | `/root/.claude` | Inicio de sesión y configuración de Claude Code |

El servicio `scheduler` ejecuta el mismo programa y comparte estos volúmenes. Según
`TZ`, lanza el lote los lunes a las 09:00 y procesa la cola de análisis cada hora,
de 09:30 a 20:30. La bandeja ya sincroniza los buzones mientras está activa, por lo
que no se programa una tarea IMAP adicional. Los horarios son los mismos que los del
cron del README.

Si `scheduler` está detenido al llegar una hora programada, no recupera esa ejecución
al volver a arrancar.

Haz copias de seguridad regulares de los cinco volúmenes. La pérdida del volumen
`tandem_pipeline` puede hacer irrecuperables las claves cifradas si no conservas
`TANDEM_DATA_KEY` o el archivo `.clave-datos`. No uses «eliminar volúmenes» al
recrear o actualizar el recurso.

## Instancia existente

Esta plantilla no reutiliza automáticamente los volúmenes de otra instalación:
Compose les asigna nombres según el recurso/proyecto de Coolify. Para migrar, primero
haz una copia de seguridad y planifica una copia de cada volumen; no cambies los
montajes de la instalación actual durante un despliegue normal.
