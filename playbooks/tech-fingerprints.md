# Detección de tecnologías

La fuente de verdad son las firmas de `tools/signatures.json`. `tools/stack.py` las aplica
sobre lo descargado por `fetch.py` (HTML, cabeceras, cookies, scripts) y escribe
`derived/stack.json`. No hace ninguna petición de red.

## Cómo ampliar

Añade una entrada a `signatures.json`:

```json
{
    "name": "Mi herramienta",
    "category": "booking",
    "html": ["regex que aparece en el HTML"],
    "assets": ["regex sobre URLs de scripts y CSS"],
    "meta": {"generator": "regex"},
    "headers": {"server": "regex"},
    "cookies": ["regex"],
    "version": [{"from": "assets", "regex": "mi-lib-(\\d+\\.\\d+)"}]
}
```

Categorías usadas: `cms`, `plugin`, `ecommerce`, `framework`, `library`, `analytics`,
`marketing`, `consent`, `hosting`, `server`, `booking`, `payment`, `contact`, `other`.

## Cómo interpretar

- Evidencia directa (`meta generator`, ruta `/wp-content/`) = [V]. Lo que se deduce de una
  combinación de señales = [D].
- Una tecnología no detectada no significa que no exista. Un sitio detrás de Cloudflare o con
  scripts cargados tarde puede esconder cosas. Dilo como limitación.
- Versiones visibles (WordPress, jQuery, PHP) son señal de mantenimiento, pero que una versión
  sea antigua es un dato, no un fallo explotable. No lo presentes como vulnerabilidad.
- Constructores (Wix, Squarespace, Shopify): no los despreciar. A veces lo correcto es
  ofrecer mejoras dentro de la plataforma, no migrar.
