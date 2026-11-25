from pathlib import Path

import lint_email

CFG = {"min_words": 60, "max_words": 130, "max_whatsapp_words": 65}

GOOD = """# Borrador de email de contacto: Casa Sa Cala

## Asuntos (elige uno)

1. Vuestro restaurante no se ve en la web
2. Que os reserven más desde el móvil
3. Boceto de web para Casa Sa Cala

## Cuerpo (esto es lo único que se envía)

Hola, equipo de Casa Sa Cala:

Soy Pablo, hago webs a medida en Ibiza. Os encontré en Google como restaurante, pero al entrar en vuestra web cuesta darse cuenta de que lo sois: la carta queda escondida, las comidas de grupo apenas se nombran y no hay un botón claro para reservar. Además, se ve una web de hace años.

Quien os busca desde el móvil decide en segundos, y si no lo ve a la primera, se va a otro sitio.

Hago webs que se entienden nada más abrirlas: la carta a la vista, reservar en un toque y un diseño actual. ¿Os preparo un boceto de cómo quedaría vuestra página de inicio? Es gratis y sin compromiso.

Un saludo,
Pablo Diez
Webs a medida · Ibiza
https://impablo.dev

Si no quieres recibir más mensajes míos, respóndeme "baja" y no te escribo más.

## Versión WhatsApp (opcional, 40-60 palabras)

Hola, soy Pablo, hago webs a medida en Ibiza. Os vi en Google como restaurante, pero en vuestra web cuesta ver la carta y cómo reservar. Hago webs que se entienden al abrirlas. ¿Os preparo un boceto gratis de cómo quedaría vuestra página de inicio?

---

## Notas internas (NO copiar al enviar)

- "la carta queda escondida" -> [V: raw/img/home-desktop.png] y SEO, H1, WordPress [Apellidos]
"""


def _errors(text):
    return lint_email.lint_text(text, CFG)["errors"]


def test_good_draft_passes_and_internal_notes_are_ignored():
    # las notas internas contienen jerga y corchetes a propósito: no se evalúan
    assert _errors(GOOD) == []


def test_original_technical_draft_is_rejected():
    bad = GOOD.replace(
        "la carta queda escondida, las comidas de grupo apenas se nombran y no hay un botón claro para reservar.",
        "la página de inicio no tiene enlaces ni contenido y hay texto de relleno en las FAQ.",
    ).replace("Pablo Diez", "Pablo [Apellidos]")
    errs = " | ".join(_errors(bad))
    assert "Jerga técnica" in errs and "enlaces" in errs and "marcadores sin rellenar" in errs


def test_single_question_and_no_links():
    two = GOOD.replace("Es gratis y sin compromiso.", "¿Os parece bien?")
    assert any("2 preguntas" in e for e in _errors(two))
    no_q = GOOD.replace("¿Os preparo un boceto", "Os preparo un boceto").replace("inicio? Es", "inicio. Es")
    assert any("Falta la pregunta" in e for e in _errors(no_q))
    link = GOOD.replace("Hago webs que", "Mirad https://impablo.dev. Hago webs que")
    assert any("Enlaces en el cuerpo" in e for e in _errors(link))


def test_tone_and_claims():
    assert any("Cifras" in e for e in _errors(GOOD.replace("decide en segundos", "pierde un 40% de reservas")))
    assert any("duro" in e for e in _errors(GOOD.replace("se ve una web de hace años", "la web es fea")))
    assert any("servil" in e for e in _errors(GOOD.replace("Soy Pablo,", "Perdón por molestar. Soy Pablo,")))
    assert any("seguridad" in e.lower() for e in _errors(GOOD.replace("web de hace años", "una vulnerabilidad")))


def test_length_limits():
    short = GOOD.split("Quien os busca")[0] + "\nUn saludo,\nPablo\nhttps://impablo.dev\n\nrespóndeme baja\n\n## Versión"
    assert any("mínimo" in e for e in _errors(short))
    long = GOOD.replace("Quien os busca", "Palabra " * 90 + "Quien os busca")
    assert any("máximo" in e for e in _errors(long))


def test_subjects():
    bad = GOOD.replace("1. Vuestro restaurante no se ve en la web", "1. Esto es un asunto demasiado largo para ser bueno")
    assert any("más de 8 palabras" in e for e in _errors(bad))
    caps = GOOD.replace("2. Que os reserven más desde el móvil", "2. OFERTA ÚNICA PARA VOSOTROS")
    assert any("mayúsculas" in e for e in _errors(caps))
    two = GOOD.replace("3. Boceto de web para Casa Sa Cala\n", "")
    assert any("3 asuntos" in e for e in _errors(two))


def test_whatsapp_checks():
    long = GOOD.replace("Hola, soy Pablo,", "Hola, soy Pablo, " + "palabra " * 70)
    assert any("WhatsApp de" in e for e in _errors(long))


def test_find_draft_by_path(tmp_path):
    f = tmp_path / "email.md"
    f.write_text(GOOD, encoding="utf-8")
    assert lint_email.find_draft(str(f)) == f
    assert lint_email.main([str(f)]) == 0
