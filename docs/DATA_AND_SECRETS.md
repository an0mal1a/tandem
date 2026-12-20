# Datos y secretos

## Qué es privado

Nunca se publica:

- `pipeline/cuentas/cuentas.sqlite3`
- `pipeline/review/queue.sqlite3`
- `prospects/*`
- `inbox/*`
- `.env`
- `.clave-datos`
- `.clave-sesion`
- Adjuntos y capturas
- Sesiones de Claude, Codex o herramientas locales

El repositorio público debe contener plantillas, no instancias configuradas.

## Secretos cifrados

Las claves de cuenta se cifran con Fernet.

La clave maestra se toma de:

1. `TANDEM_DATA_KEY`, si existe y es válida.
2. `pipeline/cuentas/.clave-datos`, si no existe una variable.

Haz una copia cifrada o fuera del servidor de:

- `.clave-datos`
- `.clave-sesion`
- La carpeta `pipeline/cuentas/`
- Los volúmenes `/root/.claude` y `/root/.codex`

Si pierde `.clave-datos`, las claves cifradas no se pueden recuperar y deben
reintroducirse manualmente.

## Variables permitidas

El servidor solo usa variables globales de despliegue:

```text
TANDEM_TRUSTED_HOSTS
TANDEM_SECURE_COOKIE
TANDEM_PROXY
TANDEM_HOST
TANDEM_DATA_KEY
TANDEM_CONFIG_BASE
TANDEM_CODEX_SANDBOX
```

Las credenciales de correo, DataForSEO y API se guardan por cuenta en Ajustes.
No se deben volver a inyectar con `.env` después de hacer la migración inicial.

## Respuesta ante una exposición

1. Revoca la clave expuesta.
2. Cambia las contraseñas de las cuentas afectadas.
3. Rota `TANDEM_DATA_KEY` y vuelve a introducir claves.
4. Comprueba bases, logs y adjuntos locales.
5. Si el secreto ya llegó a Git, implica cambiarlo aunque se elimine el archivo.
