# Cuentas y CLI

## Modelo de cuentas

La primera cuenta creada es la **cuenta principal** (`owner`). Solo puede existir una.
Tiene estas capacidades permanentes:

- Administrar el registro y las tareas concurrentes.
- Activar o desactivar cuentas.
- Otorgar o retirar el permiso de usar Claude Code y Codex a otras cuentas.
- Usar siempre `claude-cli` y `codex-cli`.
- Acceder a su propio espacio propietario:
  `pipeline/review/` y `config/`.

Las demás cuentas reciben un espacio aislado bajo `pipeline/cuentas/<id>/`.
No pueden leer:

- La lista de secretos de otra cuenta.
- El token de Claude de la principal.
- Las claves de correo o DataForSEO de la principal.
- Los datos del propietario.

La lista de cuentas vive en `pipeline/cuentas/cuentas.sqlite3`. Las claves cifradas
viven en la misma base con una clave Fernet separada.

## Crear la cuenta principal

En el primer arranque, la bandeja imprime un enlace de un solo uso:

```text
/configurar?clave=...
```

También se puede crear desde la terminal:

```bash
uv run python tools/prospecting_bot.py cuentas principal tu@email
```

La cuenta principal debe tener una contraseña fuerte. El número mínimo se aplica por
el código y no conviene rebajarlo.

## Crear otras cuentas

Con el registro abierto, una cuenta nueva se registra en `/registro`.
Al crearse se le copia una plantilla neutra desde `config/cuenta/`.

Desde «Cuentas» la principal puede:

- Desactivar o reactivar una cuenta.
- Cambiar su rol administrativo.
- Permitir `claude-cli` y `codex-cli`.
- Cerrar o abrir el registro.
- Cambiar el límite de tareas simultáneas.

Solo la cuenta principal puede decidir el acceso CLI de terceros.

## Claude Code

Claude Code es opcional y se configura por papel.

### Contenedor o servidor

1. Monta `/root/.claude` como volumen persistente.
2. Lanza `claude` una vez y completa `/login`.
3. O usa `claude setup-token` y guarda el token en Ajustes > Conexiones.

Solo la cuenta principal puede guardar el token de su suscripción.
Cuando se permite a otra cuenta, esta obtiene el CLI desde el entorno del servidor
pero no puede leer ni exportar el token.

### Proveedor por papel

En Ajustes > Inteligencia artificial:

```text
claude-cli/sonnet
claude-cli/haiku
claude-cli/opus
anthropic/<modelo>
```

La clave de API solo se usa si se elige un proveedor API. La clave nunca se pasa a
`claude -p`.

## Codex CLI

Codex usa la sesión del servidor o un proveedor configurado en `CODEX_HOME`.

### Instalación manual

```bash
codex login --device-auth
```

En Docker, monta un volumen persistente:

```text
/root/.codex
```

También puede usarse un `model_provider` de proxy. Si el proxy usa una CA privada,
monta su certificado `.crt` en `/usr/local/share/ca-certificates/` y reinicia el
contenedor para actualizar el almacén.

### Proveedor por papel

```text
codex-cli/gpt-6-luna
codex-cli/gpt-6.2-sol
openai/<modelo>
```

El análisis completo solo permite `claude-cli` y `codex-cli` y exige el permiso de
la cuenta principal. El revisor y la redacción pueden usar API si la cuenta ha
guardado una clave.

## Reglas de acceso

La marca `TANDEM_ALLOW_CLI` se asigna por proceso:

- Cuenta principal: siempre `1`.
- Otras cuentas: `1` solo si la principal concede `cli`.
- Sin permiso: los proveedores CLI están deshabilitados.

Las funciones `accounts.env()` y `accounts.process_env()` son el punto central. Los
procesos reciben las claves de su cuenta, no las credenciales globales del servidor.
Los archivos de sesión se excluyen del entorno de las llamadas CLI.
