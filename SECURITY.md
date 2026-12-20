# Seguridad

No abras un issue público para informar de un problema de seguridad.

Abre una comunicación privada con el mantenedor y espera indicaciones antes de divulgar.
Incluye una descripción reproducible, versiones afectadas, impacto y pruebas mínimas.

Tándem maneja claves, cuentas, datos de prospectos y correo. Los hallazgos de una web
analizada nunca se usan como gancho comercial; van por el flujo de divulgación separado.

## Datos que no deben entrar en Git

- Claves, contraseñas y tokens.
- Bases SQLite de `pipeline/`.
- `prospects/`, `inbox/` y adjuntos.
- Copias de datos de fichas públicas o información de clientes.
- Archivos `.clave-datos`, `.clave-sesion` y sesiones de Claude/Codex.

Si una clave se publica o se sospecha exposición, ródala antes de seguir usando Tándem.
