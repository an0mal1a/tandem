"""Primer email sin análisis, mensajes libres, firma HTML, Ajustes y lote a medida."""
import shutil
from dataclasses import asdict

import pytest
import yaml

import common
import mailer
import sequence
import settings_store
from crm import MANUAL, CRMError
from discovery import Business, load_settings
from llm import Answer
from review_web import create_app
from site_review import Review
from test_crm import OUTREACH, Outbox, first_message, setup  # noqa: F401  (setup es un fixture)
from web_helpers import signed_in


def add_plain_lead(queue, manager):
    """Un negocio que el revisor descartó y que no tiene análisis completo."""
    business = Business("Sa Punta", "Eivissa", "restauracion", source="dataforseo", source_id="y",
                        url="https://sapunta.es", category="Restaurante", reviews=40)
    queue.add([business])
    review = asdict(Review("redesign", "media", "Web vieja.", ["La carta es un PDF."], 70))
    review.update(website="https://sapunta.es", lead={"score": 70, "band": "warm", "parts": [], "notes": []})
    queue.assess(business.key, review)
    manager.save_contacts(business.key, [{"email": "hola@sapunta.es", "kind": "corporativo",
                                          "source_url": "https://sapunta.es/contacto", "how": "mailto"}])
    return business.key


def client_for(queue, outbox=None, **kwargs):
    app = create_app(queue, load_settings(), transport=outbox or Outbox(), outreach=OUTREACH,
                     spawner=kwargs.pop("spawner", lambda args: None), **kwargs)
    client = signed_in(app)
    with client.session_transaction() as session:
        token = session["token"]
    return client, token


BODY = ("Hola, equipo de Sa Punta:\n\nHe visto que la carta de la web es un PDF que en el móvil hay que ampliar "
        "para leer los platos. Os he apuntado cómo dejarla legible sin cambiar nada más. ¿Os lo mando?")


# --- primer email sin análisis -------------------------------------------------------

def test_start_draft_is_manual_and_protected_from_the_analysis(setup):
    queue, manager, lead = setup
    other = add_plain_lead(queue, manager)
    mid = manager.start_draft(other, subjects=["la carta en pdf", " "], body=BODY, note="a mano")
    thread = manager.current_thread(other)
    assert thread["draft_file"] == MANUAL and thread["to_addr"] == "hola@sapunta.es"
    msg = manager.message(mid)
    assert msg["step"] == 1 and msg["subject"] == "la carta en pdf" and msg["status"] == "draft"
    assert manager.preview(mid)["body"].rstrip().endswith("no vuelvo a escribir.")
    # Una secuencia que aparezca después no pisa lo preparado a mano, salvo que se pida.
    folder = common.PROSPECTS / "sa-punta" / "outreach"
    folder.mkdir(parents=True)
    (folder / "secuencia-2026-11-28.md").write_text(
        (common.PROSPECTS / "can-xumeu" / "outreach" / "secuencia-2026-11-28.md").read_text(encoding="utf-8"),
        encoding="utf-8")
    assert not manager.sync_draft(other, "sa-punta")
    assert manager.message(mid)["body"] == BODY.strip()
    # Volver a prepararlo sustituye el borrador, no lo duplica.
    manager.start_draft(other, body="Otro texto")
    drafts = [m for m in manager.messages(thread["id"]) if m["status"] == "draft"]
    assert len(drafts) == 1 and drafts[0]["body"] == "Otro texto"
    assert manager.sync_draft(other, "sa-punta", force=True)
    assert len(manager.messages(thread["id"])) == 3
    # Con la secuencia del análisis ya cargada, o con algo enviado, no se prepara encima.
    manager.sync_draft(lead, "can-xumeu")
    with pytest.raises(CRMError, match="secuencia"):
        manager.start_draft(lead, body="x")
    _, first = first_message(manager, lead)
    manager.send(first["id"], Outbox())
    with pytest.raises(CRMError, match="conversación"):
        manager.start_draft(lead, body="x")


def test_first_email_without_subject_is_blocked_and_never_fakes_a_reply(setup):
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    mid = manager.start_draft(other, body=BODY)
    assert manager.preview(mid)["subject"] == ""
    with pytest.raises(CRMError, match="Falta el asunto"):
        manager.send(mid, Outbox())


def test_lead_page_prepares_email_with_ai_or_by_hand(setup):
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    calls = []

    def drafter(card, ai, **options):
        calls.append(card["id"])
        assert options == {"channel": "email", "instructions": "", "objective": ""}
        return {"subjects": ["la carta en pdf", "vuestra carta"], "body": BODY, "note": "IA (prueba): carta en PDF"}

    client, token = client_for(queue, drafter=drafter)
    page = client.get(f"/lead/{other}").data.decode()
    assert "Redactar con IA" in page and "Escribirlo yo" in page
    assert client.post(f"/lead/{other}/preparar", data={"modo": "ia"}).status_code == 403
    assert client.post(f"/lead/{other}/preparar", data={"token": token, "modo": "otro"}).status_code == 400
    response = client.post(f"/lead/{other}/preparar", data={"token": token, "modo": "ia"})
    assert response.status_code == 303 and response.headers["Location"].endswith("#secuencia")
    assert calls == [other]
    thread, msg = first_message(manager, other)
    assert msg["body"] == BODY.strip() and msg["subject"] == "la carta en pdf" and "carta en PDF" in msg["note"]
    page = client.get(f"/lead/{other}").data.decode()
    assert "Volver a redactar con IA" in page and "Preparado en la bandeja" in page and "Enviar ahora" in page
    client.post(f"/lead/{other}/preparar", data={"token": token, "modo": "manual"})
    _, msg = first_message(manager, other)
    assert msg["body"] == "" and msg["subject"] == ""


def test_ai_drafter_failure_keeps_the_lead_usable(setup):
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)

    def broken(card, ai, **_):
        raise RuntimeError("sin cuota")

    client, token = client_for(queue, drafter=broken)
    client.post(f"/lead/{other}/preparar", data={"token": token, "modo": "ia"})
    assert manager.current_thread(other) is None
    assert "sin cuota" in client.get(f"/lead/{other}").data.decode()


def test_first_email_writer_builds_prompt_and_strips_signoff(setup):
    import first_email
    queue, manager, _ = setup
    other = add_plain_lead(queue, manager)
    card = queue.card(other)
    prompt = first_email.build_prompt(card, None, OUTREACH)
    assert "Sa Punta" in prompt and "La carta es un PDF." in prompt

    class FakeLLM:
        def json(self, prompt, schema, system=""):
            return Answer({"subjects": ["La Carta En PDF"], "body": BODY + "\n\nUn saludo,\nPablo",
                           "fact": "carta en PDF", "note": ""}, "fake")

    out = first_email.draft(card, None, OUTREACH, llm=FakeLLM())
    assert out["subjects"] == ["la carta en pdf"] and not out["body"].endswith("Pablo")
    assert out["note"].startswith("IA (fake)")


# --- mensajes libres ------------------------------------------------------------------

def test_free_message_in_thread_new_subject_signature_and_cold_cap(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, first = first_message(manager, lead)
    outbox = Outbox()
    manager.send(first["id"], outbox)
    thread = manager.thread(thread["id"])
    defaults = manager.reply_defaults(thread)
    assert defaults == {"to": "info@canxumeu.es", "subject": "Re: la carta en el móvil", "signature": "completa",
                        "cold": True}
    # En el hilo: Re: real, firma completa y pie legal porque aún no ha contestado.
    manager.reply(thread["id"], "Os paso también el horario de cocina, por si os sirve.", outbox)
    sent = outbox.sent[-1]
    assert sent["subject"] == "Re: la carta en el móvil" and sent["in_reply_to"] == "<m1@impablo.dev>"
    assert "Pablo Diez" in sent["body"] and "no vuelvo a escribir" in sent["body"]
    # Otro asunto: email nuevo, sin cabeceras de hilo; sin firma.
    manager.reply(thread["id"], "Una pregunta rápida sobre las reservas.", outbox, subject="reservas", signature="")
    sent = outbox.sent[-1]
    assert sent["subject"] == "reservas" and sent["in_reply_to"] == "" and sent["references"] == []
    assert "Pablo Diez" not in sent["body"] and "no vuelvo a escribir" in sent["body"]
    # Tres emails sin respuesta en un año: el cuarto no sale (LSSI).
    with pytest.raises(CRMError, match="tope sin su consentimiento es 3"):
        manager.reply(thread["id"], "Otra cosa más.", outbox)
    assert len(outbox.sent) == 3
    with pytest.raises(CRMError, match="dirección"):
        manager.save_reply_draft(thread["id"], "x", to="no-es-un-email")
    with pytest.raises(CRMError, match="Firma"):
        manager.save_reply_draft(thread["id"], "x", signature="rara")


def test_free_message_after_a_reply_goes_without_footer(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, first = first_message(manager, lead)
    outbox = Outbox()
    manager.send(first["id"], outbox)
    manager.set_outcome(thread["id"], "interesado")
    thread = manager.thread(thread["id"])
    assert manager.reply_defaults(thread)["signature"] == ""
    manager.reply(thread["id"], "Perfecto, os lo mando el jueves.", outbox)
    assert "no vuelvo a escribir" not in outbox.sent[-1]["body"]


def test_free_message_lint_blocks_offence_only_when_cold(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, first = first_message(manager, lead)
    outbox = Outbox()
    manager.send(first["id"], outbox)
    with pytest.raises(CRMError):
        manager.reply(thread["id"], "Vuestra web está anticuada y fea.", outbox)
    assert len(outbox.sent) == 1


def test_web_composer_on_lead_and_thread(setup):
    queue, manager, lead = setup
    manager.sync_draft(lead, "can-xumeu")
    thread, first = first_message(manager, lead)
    outbox = Outbox()
    manager.send(first["id"], outbox)
    client, token = client_for(queue, outbox)
    page = client.get(f"/lead/{lead}").data.decode()
    assert 'id="escribir"' in page and "Re: la carta en el móvil" in page
    response = client.post(f"/hilo/{thread['id']}/responder",
                           data={"token": token, "accion": "guardar", "body": "Borrador libre", "to": "info@canxumeu.es",
                                 "subject": "otra cosa", "signature": "corta", "next": "lead"})
    assert response.headers["Location"].endswith(f"/lead/{lead}#escribir")
    draft = manager.reply_draft(thread["id"])
    assert (draft["subject"], draft["signature"], draft["body"]) == ("otra cosa", "corta", "Borrador libre")
    hilo = client.get(f"/hilo/{thread['id']}").data.decode()
    assert "Borrador libre" in hilo and "email nuevo, fuera del hilo" in hilo
    client.post(f"/hilo/{thread['id']}/responder", data={"token": token, "accion": "enviar", "body": "Borrador libre",
                                                         "to": "info@canxumeu.es", "subject": "otra cosa",
                                                         "signature": "corta"})
    assert outbox.sent[-1]["subject"] == "otra cosa"


# --- firma HTML -----------------------------------------------------------------------

HTML_SIG = ('<table><tr><td><b>Pablo Diez</b><br><a href="https://impablo.dev">impablo.dev</a></td></tr></table>'
            '<script>alert(1)</script><img src="https://impablo.dev/logo.png" alt="logo" onerror="x()">')


def test_clean_html_strips_active_content_and_warns():
    html, notes = sequence.clean_html(HTML_SIG + '<a href="javascript:x()">x</a><img src="http://a/b.png" width="1">')
    assert "<script" not in html and "onerror" not in html and "javascript:" not in html
    assert any("script" in n for n in notes) and any("1 píxel" in n for n in notes) and any("http" in n for n in notes)


def test_html_email_is_a_letter_with_inline_styles():
    """El HTML es una carta: una columna del ancho de la firma, con estilos en línea y sin pedir nada fuera."""
    cfg = {**OUTREACH, "sender": {**OUTREACH["sender"], "signature_html": sequence.clean_html(HTML_SIG)[0]}}
    body = "Hola, equipo de Can Xumeu:\n\nOs escribo por la web.\nSegunda línea & <cosas>.\n\n¿Lo vemos?"
    text, html = sequence.render(body, "completa", cfg, "vuestra web")
    assert html.startswith("<!doctype html>") and '<html lang="es">' in html
    assert "<style" not in html and "<link" not in html and "@import" not in html  # Gmail quita <style>
    assert f"max-width:{sequence.LETTER_WIDTH}px" in html and "line-height:26px" in html
    paragraphs = html.count(f'<p style="{sequence.LETTER_P}">')
    assert paragraphs == 3 and "Os escribo por la web.<br>Segunda línea &amp; &lt;cosas&gt;." in html
    # Despedida, firma y pie, en ese orden y dentro de la misma columna.
    assert html.index("¿Lo vemos?") < html.index("Un saludo,") < html.index("<b>Pablo Diez</b>") \
        < html.index("no vuelvo a escribir") < html.index("</table>\n</td></tr></table>")
    assert "Os escribo por la web." in text and "<p" not in text  # el texto plano no cambia
    # Sin firma HTML, el email sigue saliendo solo en texto.
    assert sequence.render(body, "completa", OUTREACH, "vuestra web")[1] == ""


def test_html_signature_sends_multipart_with_same_text(setup, monkeypatch):
    queue, manager, lead = setup
    cfg = {**OUTREACH, "sender": {**OUTREACH["sender"], "signature_html": sequence.clean_html(HTML_SIG)[0]}}
    manager.cfg = cfg
    manager.sync_draft(lead, "can-xumeu")
    _, first = first_message(manager, lead)
    out = manager.preview(first["id"])
    assert "<b>Pablo Diez</b>" in out["html"] and "no vuelvo a escribir" in out["html"]
    assert "Pablo Diez" in out["body"]  # el texto plano sigue llevando la firma de texto
    outbox = Outbox()
    manager.send(first["id"], outbox)
    assert outbox.sent[0]["html"] == out["html"]
    assert manager.message(first["id"])["html"] == out["html"]
    monkeypatch.setenv("PROSPECTING_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("PROSPECTING_MAIL_FROM", "Pablo Diez <hola@impablo.dev>")
    monkeypatch.delenv("PROSPECTING_MAIL_TEST_TO", raising=False)
    msg = mailer.build(mailer.MailConfig.from_env(), "info@canxumeu.es", "la carta", out["body"], html=out["html"])
    assert msg.get_content_type() == "multipart/alternative"
    kinds = [part.get_content_type() for part in msg.iter_parts()]
    assert kinds == ["text/plain", "text/html"]
    client, _ = client_for(queue, outbox)
    view = client.get(f"/mensaje/{first['id']}/vista")
    assert view.status_code == 200 and b"<b>Pablo Diez</b>" in view.data
    assert "script-src" not in view.headers["Content-Security-Policy"]
    assert "frame-ancestors 'self'" in view.headers["Content-Security-Policy"]


# --- ajustes --------------------------------------------------------------------------

@pytest.fixture
def store(tmp_path):
    folder = tmp_path / "config"
    folder.mkdir()
    for name in ("ibiza.yaml", "outreach.yaml"):
        shutil.copy(common.CONFIG / name, folder / name)
    return settings_store.Store(ibiza=folder / "ibiza.yaml", outreach=folder / "outreach.yaml")


def form_for(store, section, **changes):
    """Lo que enviaría el formulario de esa sección sin tocar nada, con `changes` encima."""
    from werkzeug.datastructures import MultiDict
    data = MultiDict()
    for f in settings_store.fields(section):
        value = store.values(section)[f.name]
        if f.kind == "bool":
            if value:
                data.add(f.name, "1")
        elif f.kind == "weekdays":
            for day in value:
                data.add(f.name, str(day))
        elif f.kind == "window":
            data.add(f"{f.name}-start", value[0])
            data.add(f"{f.name}-end", value[1])
        elif f.kind == "days":
            data.add(f.name, ", ".join(str(v) for v in value))
        else:
            data.add(f.name, "" if value is None else str(value))
    if section == "busqueda":
        zones = store.zones()
        data.add("zone-count", str(len(zones)))
        for i, (name, coords) in enumerate(zones):
            data.add(f"zone-{i}-key", name)
            data.add(f"zone-{i}-coords", coords)
    for key, value in changes.items():
        data.setlist(key.replace("__", "-"), value if isinstance(value, list) else [value])
    return data


def test_settings_roundtrip_keeps_comments_and_validates(store):
    before = store.paths["ibiza"].read_text(encoding="utf-8")
    for section in ("busqueda", "revisor", "ia"):
        changed, errors, _ = store.apply(section, form_for(store, section))
        assert (changed, errors) == ([], {}), section
    assert store.paths["ibiza"].read_text(encoding="utf-8") == before  # sin cambios no se reescribe
    changed, errors, _ = store.apply("busqueda", form_for(store, "busqueda", lot_limit="20",
                                                          zone__new__name="Sant Antoni", zone__new__coords="38.98,1.30,6"))
    assert errors == {} and "Webs a revisar por lote" in changed and "Zonas" in changed
    changed, errors, _ = store.apply("revisor", form_for(store, "revisor", rev_min="71"))
    assert errors == {} and changed == ["Puntuación mínima para revisar"]
    after = store.paths["ibiza"].read_text(encoding="utf-8")
    comments = [line.strip() for line in before.splitlines() if line.strip().startswith("#")]
    assert all(c in after for c in comments)
    plain = yaml.safe_load(after)
    assert plain["lot"]["limit"] == 20 and plain["reviewer"]["min_score"] == 71
    assert plain["zones"]["Sant Antoni"] == "38.98,1.30,6"
    assert load_settings(store.paths["ibiza"])["lot"]["limit"] == 20
    _, errors, _ = store.apply("busqueda", form_for(store, "busqueda", lot_limit="0", zone__0__coords="norte"))
    assert {"lot_limit", "zone-0"} <= set(errors)
    assert "warm" in store.apply("revisor", form_for(store, "revisor", warm="95"))[1]
    assert yaml.safe_load(store.paths["ibiza"].read_text(encoding="utf-8"))["lot"]["limit"] == 20  # nada a medias


def test_settings_without_cli_reject_new_cli_models_only(store, monkeypatch):
    monkeypatch.setenv("TANDEM_ALLOW_CLI", "1")  # lo que cuenta es la cuenta, no el proceso
    limited = settings_store.Store(store.paths["ibiza"], store.paths["outreach"], store.profile, cli=False)
    # El codex-cli que ya tiene el revisor no impide guardar lo demás...
    changed, errors, _ = limited.apply("ia", form_for(limited, "ia", writer="anthropic/claude-sonnet-5-5"))
    assert errors == {} and changed == ["Redactar y sugerir respuestas"]
    # ...pero no se puede poner uno nuevo.
    _, errors, _ = limited.apply("ia", form_for(limited, "ia", rev_model="claude-cli/haiku"))
    assert "Tu cuenta no puede usar claude-cli" in errors["rev_model"]
    _, errors, _ = limited.apply("ia", form_for(limited, "ia", an_model="claude-cli/opus"))
    assert "an_model" in errors
    changed, errors, _ = limited.apply("ia", form_for(limited, "ia", rev_model="anthropic/claude-haiku-5-5"))
    assert errors == {} and changed == ["Revisor IA"]
    # Con permiso (la principal siempre lo tiene), sí.
    changed, errors, _ = store.apply("ia", form_for(store, "ia", rev_model="claude-cli/haiku"))
    assert errors == {} and changed == ["Revisor IA"]


def test_settings_envio_and_firma(store):
    _, errors, _ = store.apply("envio", form_for(store, "envio", days="0, 3, 9", weekdays=["0", "2"],
                                                 window__start="09:30", window__end="12:00"))
    assert errors == {}
    text = store.paths["outreach"].read_text(encoding="utf-8")
    plain = yaml.safe_load(text)
    assert plain["sequence"]["days"] == [0, 3, 9] and plain["sequence"]["send_weekdays"] == [0, 2]
    assert plain["sequence"]["send_window"] == ["09:30", "12:00"]  # comillas: no se lee como número
    _, errors, _ = store.apply("envio", form_for(store, "envio", days="2, 1", first="99", total="10"))
    assert {"days", "first"} <= set(errors)
    _, errors, warnings = store.apply("firma", form_for(store, "firma", sig_html=HTML_SIG))
    assert errors == {} and any("script" in w for w in warnings)
    assert "<script" not in yaml.safe_load(store.paths["outreach"].read_text(encoding="utf-8"))["sender"]["signature_html"]
    _, errors, _ = store.apply("firma", form_for(store, "firma", footer="Sin procedencia {fuente}"))
    assert "footer" in errors


def test_settings_sectors_add_edit_and_drop(store):
    from werkzeug.datastructures import MultiDict
    sec = store.sectors()
    key = next(iter(sec["sectors"]))
    data = MultiDict()
    for tier, points in sec["tiers"].items():
        data.add(f"tier-{tier}", str(points))
    for k, s in sec["sectors"].items():
        data.add(f"s-{k}-label", s.get("label") or k)
        data.add(f"s-{k}-tier", s.get("tier") or "C")
        data.add(f"s-{k}-categories", ", ".join(s.get("categories") or []))
        data.add(f"s-{k}-offer", ",".join(s.get("offer") or ["web"]))
        data.add(f"s-{k}-reviews_full", str(s.get("reviews_full") or 60))
        data.add(f"s-{k}-pitch", s.get("pitch") or "")
    data.add("exclude", "\n".join(sec["exclude"]))
    data.add("competitors", "\n".join(sec["competitors"]))
    assert store.apply("sectores", data)[:2] == ([], {})
    data.setlist(f"s-{key}-drop", ["1"])
    data.setlist("s-new-key", ["gimnasios"])
    data.setlist("s-new-label", ["Gimnasios"])
    data.setlist("s-new-tier", ["B"])
    data.setlist("s-new-categories", ["gym, fitness_center"])
    data.setlist("s-new-offer", ["web,software"])
    data.setlist("s-new-reviews_full", ["40"])
    changed, errors, _ = store.apply("sectores", data)
    assert errors == {}, errors
    sectors = yaml.safe_load(store.paths["ibiza"].read_text(encoding="utf-8"))["sectors"]
    assert key not in sectors and sectors["gimnasios"]["categories"] == ["gym", "fitness_center"]
    data.setlist("s-new-key", ["Con Tilde"])
    assert "s-new-key" in store.apply("sectores", data)[1]


def messages_form(store, **changes):
    """Lo que enviaría Ajustes › Mensajes sin tocar nada, con `changes` encima."""
    from werkzeug.datastructures import MultiDict
    current = store.messages()
    data = MultiDict({"default": current["default"]})
    for key, item in current["objectives"].items():
        data.add(f"o-{key}-label", item["label"])
        data.add(f"o-{key}-goal", " ".join(str(item["goal"]).split()))
        if item.get("intro"):
            data.add(f"o-{key}-intro", "1")
    for name, value in changes.items():
        data.setlist(name, [value])
    return data


def test_messages_settings_edit_add_drop_and_default(store):
    current = store.messages()
    assert current["default"] == "boceto" and list(current["objectives"])[:3] == ["boceto", "contacto", "venta"]
    before = store.paths["outreach"].read_text(encoding="utf-8")
    assert store.apply("mensajes", messages_form(store)) == ([], {}, [])
    assert store.paths["outreach"].read_text(encoding="utf-8") == before  # sin cambios no se reescribe

    goal = "Ve al grano: lo que se puede mejorar y un boceto gratis de la portada, sin compromiso. " * 2
    changed, errors, _ = store.apply("mensajes", messages_form(
        store, **{"o-boceto-goal": goal, "o-new-label": "Pedir un café", "o-venta-drop": "1",
                  "o-new-goal": "Propón un café de 15 minutos en su local para enseñarle lo que harías."}))
    assert errors == {}, errors
    assert "Objetivo «Pedir un café» añadido" in changed and "Objetivo «Venta directa» quitado" in changed
    text = store.paths["outreach"].read_text(encoding="utf-8")
    cfg = yaml.safe_load(text)
    assert cfg["objectives"]["boceto"]["goal"] == goal.strip()
    assert cfg["objectives"]["boceto"]["words"]["first"] == [50, 120]  # sus longitudes no se tocan
    assert cfg["objectives"]["pedir_un_cafe"]["label"] == "Pedir un café" and "venta" not in cfg["objectives"]
    assert "# Objetivos del primer contacto" in text and "goal: >-" in text  # comentarios y estilo conservados
    assert max(len(line) for line in text.splitlines() if "Ve al grano" in line) < 110

    changed, errors, _ = store.apply("mensajes", messages_form(store, default="pedir_un_cafe", **{
        "o-contacto-intro": "1"}))
    assert errors == {} and "Objetivo por defecto" in changed
    cfg = yaml.safe_load(store.paths["outreach"].read_text(encoding="utf-8"))
    assert sequence.objective(cfg)[0] == "pedir_un_cafe" and cfg["objectives"]["contacto"]["intro"] is True

    # Lo que no vale no se guarda: quitar el de por defecto, nombres repetidos, objetivos vacíos.
    bad = store.apply("mensajes", messages_form(store, **{"o-pedir_un_cafe-drop": "1"}))[1]
    assert "default" in bad
    bad = store.apply("mensajes", messages_form(store, **{"o-new-label": "contacto inicial",
                                                          "o-new-goal": "Otra forma de abrir conversación."}))[1]
    assert "o-new-label" in bad
    assert "o-boceto-goal" in store.apply("mensajes", messages_form(store, **{"o-boceto-goal": "corto"}))[1]
    assert sequence.objective(yaml.safe_load(store.paths["outreach"].read_text(encoding="utf-8")))[0] == "pedir_un_cafe"


def test_web_settings_pages_save_and_reload(setup, store):
    queue, manager, _ = setup
    client, token = client_for(queue, store=store, config_path=store.paths["ibiza"])
    assert client.get("/ajustes").status_code == 302
    for section in settings_store.SECTIONS:
        page = client.get(f"/ajustes/{section}")
        assert page.status_code == 200, section
    assert client.get("/ajustes/otra").status_code == 404
    page = client.get("/ajustes/mensajes").data.decode()
    assert "Mejoras y boceto gratis" in page and 'name="o-boceto-goal"' in page and "Añadir un objetivo" in page
    saved = client.post("/ajustes/mensajes", data=messages_form(store, token=token, **{"o-new-label": "Pedir un café",
                                                                                      "o-new-goal": "Un café de 15 minutos."}))
    assert saved.status_code == 303 and "pedir_un_cafe" in store.messages()["objectives"]
    assert client.post("/ajustes/busqueda", data=form_for(store, "busqueda")).status_code == 403
    bad = client.post("/ajustes/busqueda", data=form_for(store, "busqueda", token=token, lot_limit="abc"))
    assert bad.status_code == 400 and "No se ha guardado nada".encode() in bad.data
    ok = client.post("/ajustes/busqueda", data=form_for(store, "busqueda", token=token, lot_limit="12"))
    assert ok.status_code == 303
    assert "hasta <span class=\"num\">12</span> webs" in client.get("/lotes").data.decode()  # recargado al momento
    preview = client.get("/ajustes/firma/vista?cual=corta")
    assert preview.status_code == 200 and "frame-ancestors 'self'" in preview.headers["Content-Security-Policy"]


def test_custom_lot_and_reviewer_build_safe_arguments(setup, store):
    queue, _, _ = setup
    launched = []
    client, token = client_for(queue, store=store, config_path=store.paths["ibiza"], spawner=launched.append)
    settings = load_settings()
    zones, sectors = list(settings["zones"]), list(settings["sectors"])
    form = {"token": token, "tipo": "lote_medida", "limite": "10", "api": "8", "zona": zones[:1], "sector": sectors,
            "capturas": "1", "revisor": "1", "descubrir": "1"}
    client.post("/lotes/lanzar", data=form)
    assert launched[-1] == ("run", "--limit", "10", "--max-api-calls", "8", "--zone", zones[0], "--no-analyze",
                            "--discover") \
        if len(zones) > 1 else launched[-1][:5] == ("run", "--limit", "10", "--max-api-calls", "8")
    assert launched[-1][-1] == "--discover"
    client.post("/lotes/lanzar", data={k: v for k, v in form.items() if k != "descubrir"})
    assert launched[-1][-1] == "--no-discover"  # sin marcar: revisa solo lo que ya hay
    count = len(launched)
    client.post("/lotes/lanzar", data={**form, "limite": "9999"})
    client.post("/lotes/lanzar", data={**form, "zona": ["; rm -rf /"]})
    assert len(launched) == count  # nada inválido llega a lanzarse
    client.post("/lotes/lanzar", data={"token": token, "tipo": "revisor", "medida": "1", "min_score": "60", "max": "5",
                                       "rehacer": "1"})
    assert launched[-1] == ("review", "--min-score", "60", "--limit", "5", "--rehacer", "--no-enqueue")
    client.post("/lotes/lanzar", data={"token": token, "tipo": "lote"})
    assert launched[-1] == ("run",)
