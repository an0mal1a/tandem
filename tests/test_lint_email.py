"""Lint de la secuencia: lo que ofende bloquea, lo demás avisa."""
from pathlib import Path

import lint_email
import sequence

CFG = {"words": {"first": [40, 95], "followup": [18, 75], "whatsapp": [20, 60]}, "sequence": {"max_steps": 3}}

GOOD = """# Secuencia de contacto: Can Xumeu

Para: info@canxumeu.es
Ángulo: la carta no se ve en el móvil
Lector: dueño ocupado

## Email 1 · día 0
Asuntos:
1. la carta en el móvil
2. reservas en can xumeu
3. vuestra portada

Cuerpo:
Hola, equipo de Can Xumeu:

Vuestras reseñas hablan mucho del arroz de los domingos. Al abrir la web en el móvil, lo primero que sale es una foto a pantalla completa, y la carta y el teléfono quedan bastante más abajo. Pasa mucho con las plantillas que se pensaron para ordenador.

He apuntado dos cambios que lo dejan a la vista sin rehacer nada. ¿Os los mando?

Un saludo,
Pablo

## Email 2 · día 4
Cuerpo:
Hola de nuevo:

Una cosa más que vi: muchas reseñas están en inglés y la web solo en español. Con la carta y cómo llegar en inglés, ese cliente ya no tiene que preguntar por WhatsApp.

## Email 3 · día 11 · cierre
Cuerpo:
Hola:

Os escribo por última vez sobre esto. Si en algún momento queréis ver las ideas para la web, me escribís y os las paso. Que vaya muy bien la temporada.

## WhatsApp (opcional)
Hola, soy Pablo, de Ibiza. Al abrir vuestra web en el móvil la carta y el teléfono quedan bastante abajo. He apuntado dos cambios que lo dejan a la vista. ¿Os los mando por aquí?

---
## Notas internas (no se envían)

- «la carta queda abajo» -> [V: raw/screens/mobile-fold.png] SEO, H1, WordPress, anticuada [Apellidos]
"""


def lint(text):
    return lint_email.lint_text(text, CFG)


def test_good_sequence_passes_and_internal_notes_are_ignored():
    # Las notas internas tienen jerga, juicios y corchetes a propósito: no se evalúan.
    result = lint(GOOD)
    assert result["errors"] == []
    assert result["hard"] == []


def test_parser_reads_steps_and_strips_signoff():
    seq = sequence.parse(GOOD)
    assert [s.number for s in seq.steps] == [1, 2, 3]
    assert seq.steps[2].closing
    assert seq.steps[0].subjects == ["la carta en el móvil", "reservas en can xumeu", "vuestra portada"]
    assert "Un saludo" not in seq.steps[0].body
    assert seq.to == "info@canxumeu.es"


def test_offensive_words_block_sending():
    for phrase in ("vuestra web está anticuada", "se ve de hace años", "es una chapuza", "la web no funciona"):
        body = GOOD.replace("Pasa mucho con las plantillas", f"La verdad, {phrase}. Pasa mucho con las plantillas")
        result = lint(body)
        assert result["hard"], phrase
        assert any("Puede ofender" in e for e in result["hard"])


def test_security_and_legal_block_sending():
    body = GOOD.replace("Pasa mucho con las plantillas", "Además el aviso de cookies no cumple el RGPD. Pasa mucho con las plantillas")
    assert any("seguridad o de temas legales" in e for e in lint(body)["hard"])


def test_placeholders_and_links_in_first_email_block():
    result = lint(GOOD.replace("Hola, equipo de Can Xumeu:", "Hola, [Nombre]:"))
    assert any("marcadores" in e for e in result["hard"])
    result = lint(GOOD.replace("¿Os los mando?", "Lo tenéis en https://impablo.dev/boceto ¿Os los mando?"))
    assert any("enlaces" in e for e in result["hard"])


def test_reproach_competition_and_figures_are_errors_but_not_blocking():
    for phrase, label in (("Deberíais cambiarlo", "reproche"), ("Vuestra competencia ya lo tiene", "competencia"),
                          ("Eso sube un 30% las reservas", "Cifras")):
        body = GOOD.replace("Pasa mucho con las plantillas", f"{phrase}. Pasa mucho con las plantillas")
        result = lint(body)
        assert any(label in e for e in result["errors"]), phrase
        assert result["hard"] == [], phrase


def test_jargon_and_ai_tells():
    result = lint(GOOD.replace("Pasa mucho con las plantillas", "El SEO y el WordPress — en la era digital — pesan. Pasa mucho con las plantillas"))
    assert any("Jerga" in e for e in result["errors"])
    assert any("IA" in e for e in result["errors"])


def test_single_question_in_first_email():
    result = lint(GOOD.replace("¿Os los mando?", "¿Os los mando? ¿O preferís llamar?"))
    assert any("exactamente una pregunta" in e for e in result["errors"])


def test_length_limits():
    long = GOOD.replace("Pasa mucho con las plantillas que se pensaron para ordenador.", "Pasa mucho. " * 40)
    # Sin «Objetivo:», el de serie (mejoras y boceto gratis) con sus longitudes; con otro, las suyas.
    assert any("máximo 110" in e for e in lint(long)["errors"])
    contacto = long.replace("Para: ", "Objetivo: contacto\nPara: ", 1)
    assert any("máximo 95" in e for e in lint(contacto)["errors"])


def test_subjects():
    bad = GOOD.replace("1. la carta en el móvil", "1. Propuesta de rediseño web para vuestro restaurante").replace(
        "2. reservas en can xumeu", "2. Re: vuestra web")
    errors = lint(bad)["errors"]
    assert any("Entre 1 y 5" in e for e in errors)
    assert any("Re:/Fwd:" in e for e in errors)
    assert any("suena a venta" in e for e in errors)


def test_notes_need_evidence():
    no_evidence = GOOD.replace("[V: raw/screens/mobile-fold.png]", "(visto)")
    assert any("evidencia" in e for e in lint(no_evidence)["errors"])


def test_more_steps_than_allowed():
    extra = GOOD.replace("## WhatsApp (opcional)", "## Email 4 · día 20\nCuerpo:\nHola:\n\nOtra vez por aquí con una idea más para la carta de invierno, por si os sirve.\n\n## WhatsApp (opcional)")
    assert any("máximo 3" in e for e in lint(extra)["errors"])


def test_legacy_draft_is_read_with_a_warning(tmp_path):
    legacy = """# Borrador

## Asuntos
1. la carta en el móvil

## Cuerpo
Hola, equipo:

Al abrir la web en el móvil la carta y el teléfono quedan bastante abajo, debajo de varias fotos grandes. Suele pasar con plantillas pensadas para ordenador y se arregla sin rehacer la web entera.

He apuntado dos cambios. ¿Os los mando?

Un saludo,
Pablo

---
## Notas internas
- [V: raw/screens/mobile-fold.png]
"""
    path = tmp_path / "email.md"
    path.write_text(legacy, encoding="utf-8")
    assert lint_email.find_draft(str(path)) == path
    result = lint(legacy)
    assert any("formato antiguo" in w for w in result["warnings"])
    assert lint_email.main([str(path)]) == 1  # el formato antiguo pide 2-3 asuntos


def test_step_lint_for_sending_only_checks_the_chosen_subject():
    body = sequence.parse(GOOD).steps[0].body
    result = lint_email.lint_step(body, ["la carta en el móvil"], 1, False, CFG, require_options=False)
    assert result["errors"] == []
    result = lint_email.lint_step(body, [], 1, False, CFG, require_options=False)
    assert any("asunto" in e for e in result["hard"])


def test_warns_when_an_email_names_too_many_problems():
    many = GOOD.replace(
        "Pasa mucho con las plantillas que se pensaron para ordenador.",
        "Cuesta orientarse, la parte de restaurante apenas se nota, en Google aparecéis distinto y la web no está en inglés.")
    warnings = lint(many)["warnings"]
    assert any("muchos problemas" in w for w in warnings)
    assert not any("muchos problemas" in w for w in lint(GOOD)["warnings"])
