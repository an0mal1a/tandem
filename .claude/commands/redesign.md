---
description: Valora si una empresa necesita web nueva (diseño y tecnología antiguos, claridad, móvil, conversión) sin hacer el análisis SEO completo
argument-hint: <url | slug> [--no-screens]
---

Valora si necesitan web nueva: $ARGUMENTS

1. Si es una URL o nombre sin prospecto, créalo y descárgalo con la skill `triage` (pasos 1 a 4).
   Si ya existe el slug, reutiliza lo descargado.
2. Sigue la skill `redesign-audit` de principio a fin. Con `--no-screens` salta las capturas
   y dilo en las limitaciones.
3. Deja `derived/assessment.json` y `derived/renewal.json`, y actualiza la sección 6 de
   `analysis.md` si existe (si no, no lo crees: basta con el veredicto).
4. Respuesta final, corta: veredicto (nueva/mejorar/mantener y x/100), resultado del test de los
   5 segundos, las 3 razones principales a favor y las razones en contra si las hay, y qué no
   se pudo comprobar.

No contactes a nadie ni redactes emails: para eso, `/email <slug>`.
