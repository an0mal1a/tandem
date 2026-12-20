# Contribuir

## Preparación

```bash
uv sync --dev
uv run pytest
```

Las herramientas que cambian datos reales deben tener pruebas con directorios temporales.
No uses la instalación local ni datos de `pipeline/`, `prospects/` o `.env` en fixtures.

## Reglas

- Observación pasiva: no añadas escaneo activo, fuzzing, fuerza bruta ni envío de formularios.
- No envíes ni programes correos desde comandos o agentes.
- No anadas secretos a ejemplos, fixtures, capturas, logs o tests.
- Conserva los límites de datos y permisos por cuenta.
- Toda afirmación del análisis debe conservar su clasificación de evidencia.

## Comandos útiles

```bash
uv run ruff check .
uv run pytest
```
