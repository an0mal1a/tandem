"""Briefing de un negocio interesado: preguntas, respuestas en la bandeja y estado «Boceto»."""
import pytest

import briefing
from test_bandeja_libre import client_for
from test_crm import first_message, setup  # noqa: F401  (setup es un fixture)
from test_crm import Outbox


def test_questions_file_is_valid_and_covers_both_phases():
    sections = briefing.load()
    questions = briefing.questions(sections)
    keys = [q["key"] for q in questions]
    assert len(keys) == len(set(keys)) and len(keys) >= 20
    assert {q["phase"] for q in questions} == set(briefing.PHASES)
    logo = next(q for q in questions if q["key"] == "logo")
    assert logo["phase"] == "boceto"
    assert any(o["extra"].startswith("Branding") for o in logo["options"])
    assert next(q for q in questions if q["key"] == "publico")["phase"] == "boceto"
    assert next(q for q in questions if q["key"] == "idiomas")["phase"] == "proyecto"


def test_bad_questions_file_is_reported(tmp_path):
    path = tmp_path / "briefing.yaml"
    path.write_text("sections:\n  - key: a\n    questions:\n      - {key: x, ask: hola}\n      - {key: x, ask: otra}\n",
                    encoding="utf-8")
    with pytest.raises(briefing.BriefingError, match="repetida"):
        briefing.load(path)


def test_clean_state_flags_and_texts():
    sections = briefing.load()
    form = {"c_logo": "No tienen o hay que rehacerlo", "t_logo": "Lo hizo un primo.\r\nNo hay original.",
            "c_fotos": "Inventada", "t_publico": "  Turistas de lujo  ", "c_dominio": "Lo lleva otra persona o empresa"}
    answers = briefing.clean(sections, form, {"vieja": {"choice": "", "text": "de una pregunta borrada"}})
    assert answers["logo"] == {"choice": "No tienen o hay que rehacerlo", "text": "Lo hizo un primo.\nNo hay original."}
    assert "fotos" not in answers  # opción que no está en la lista
    assert answers["publico"]["text"] == "Turistas de lujo"
    assert answers["vieja"]["text"] == "de una pregunta borrada"  # no se pierde
    view = briefing.state(sections, {"answers": answers, "notes": "Llamar el lunes"}, "Can Xumeu")
    boceto = next(p for p in view["phases"] if p["key"] == "boceto")
    assert boceto["done"] == 2 and "Turistas" not in boceto["pending_text"]
    assert "¿Tenéis logo?" not in boceto["pending_text"] and "¿A quién queréis llegar" not in boceto["pending_text"]
    assert boceto["pending_text"].startswith("Para preparar el boceto")
    assert any(x.startswith("Branding") for x in view["extras"])
    assert any(w.startswith("Dominio en manos de otro") for w in view["warns"])
    assert view["summary_text"].startswith("Briefing de Can Xumeu")
    assert "- Logo: No tienen o hay que rehacerlo. Lo hizo un primo.\n  No hay original." in view["summary_text"]
    assert "NOTAS\nLlamar el lunes" in view["summary_text"]
    assert briefing.focus(view, "interesado") == "boceto" and briefing.focus(view, "ganado") == "proyecto"
    # Una opción guardada que ya no está en el YAML se conserva al volver a guardar.
    kept = briefing.clean(sections, {"c_fotos": "Antigua"}, {"fotos": {"choice": "Antigua", "text": ""}})
    assert kept["fotos"]["choice"] == "Antigua"
    assert briefing.state(sections, {"answers": kept})["phases"][0]["groups"]


def test_boceto_outcome_stops_follow_ups_and_shows_stage(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, first = first_message(manager, lead)
    manager.send(first["id"], Outbox())
    manager.set_outcome(thread["id"], "boceto")
    assert all(m["status"] != "draft" for m in manager.messages(thread["id"]) if m["step"] and m["step"] > 1)
    row = next(r for r in manager.lead_rows() if r["id"] == lead)
    assert row["stage"] == "boceto"
    assert manager.kpis()["interested"] == 1


def test_lead_page_shows_and_saves_the_briefing(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, first = first_message(manager, lead)
    manager.send(first["id"], Outbox())
    client, token = client_for(queue)
    page = client.get(f"/lead/{lead}").get_data(as_text=True)
    assert 'id="briefing"' not in page  # sin interés todavía, no hay briefing
    response = client.post(f"/hilo/{thread['id']}/estado", data={"token": token, "outcome": "interesado"},
                           follow_redirects=True)
    assert "briefing" in response.get_data(as_text=True)
    page = client.get(f"/lead/{lead}").get_data(as_text=True)
    assert 'id="briefing"' in page and "Antes del boceto" in page and "¿Tenéis logo?" in page
    data = {"token": token, "c_logo": "No tienen o hay que rehacerlo", "t_publico": "Familias que veranean",
            "notas": "Enseñar el boceto a los dos socios"}
    page = client.post(f"/lead/{lead}/briefing", data=data, follow_redirects=True).get_data(as_text=True)
    assert "Briefing guardado: 2 de" in page
    assert "Familias que veranean" in page and "Branding (logo, colores y tipografías)" in page
    saved = manager.briefing(lead)
    assert saved["answers"]["logo"]["choice"].startswith("No tienen") and saved["notes"].startswith("Enseñar")
    assert any(e["kind"] == "briefing" for e in manager.events(lead))
    page = client.post(f"/lead/{lead}/briefing", data=data, follow_redirects=True).get_data(as_text=True)
    assert "no tenía cambios" in page
    # Con algo apuntado sigue a la vista aunque cambie el estado.
    client.post(f"/hilo/{thread['id']}/estado", data={"token": token, "outcome": "perdido"})
    assert 'id="briefing"' in client.get(f"/lead/{lead}").get_data(as_text=True)
    hilo = client.get(f"/hilo/{thread['id']}").get_data(as_text=True)
    assert 'value="boceto"' in hilo


def test_briefing_needs_token(setup):
    queue, manager, lead = setup
    client, token = client_for(queue)
    assert client.post(f"/lead/{lead}/briefing", data={"t_publico": "x"}).status_code in (400, 403)
    assert manager.briefing(lead)["answers"] == {}
