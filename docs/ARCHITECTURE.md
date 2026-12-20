# Arquitectura

Tándem separa tres tipos de estado:

1. **Código público**: scripts, plantillas, skills y playbooks.
2. **Configuración predeterminada**: ejemplos neutros bajo `config/`.
3. **Datos privados**: cuentas, prospectos, correos, adjuntos y claves bajo `pipeline/`.

## Carpetas

| Ruta | Contenido | Publicable |
|---|---|---|
| `tools/` | CLI, bot, CRM, correo, IA y escaneo pasivo | Sí |
| `config/` | Perfiles y configuración predeterminada de plantilla | Sí, sin datos personales |
| `config/cuenta/` | Configuración inicial neutra de nuevas cuentas | Sí |
| `playbooks/` y `templates/` | Reglas y presentación | Sí |
| `pipeline/` | Cuentas, CRM, conversaciones y claves cifradas | No |
| `prospects/` | Evidencias y análisis de empresas | No |
| `inbox/` | Entradas locales | No |
| `.env` | Compatibilidad antigua; no debe contener secretos | No |

## Flujo de datos

```mermaid
flowchart LR
    UI[Bandeja local] --> ACC[Cuentas]
    ACC --> CRM[CRM por cuenta]
    ACC --> CFG[Configuracion por cuenta]
    ACC --> SEC[Secretos cifrados]
    ACC --> BOT[Bot y tareas]
    BOT --> PROS[Prospectos]
    BOT --> IA[CLI o API]
    UI -->|Pablo confirma| SMTP[SMTP]
```

El bot nunca marca un envío como automático. Un clic humano sigue siendo el límite de envío.
