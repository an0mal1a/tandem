"""Capturas fiables (proxy de salida, avisos de cookies, estilos), descartes fuera de «Para enviar»,
indicaciones que mandan en el primer mensaje y web puesta a mano."""
import socket
from dataclasses import asdict

import httpx
import pytest

import egress
import first_email
import screenshot
import site_review
import social
from crm import CRMError
from discovery import Business
from llm import Answer
from review_queue import ReviewQueue
from site_review import Review, SiteReviewer
from test_bandeja_libre import BODY, add_plain_lead, client_for
from test_crm import OUTREACH, Outbox, setup  # noqa: F401  (setup es un fixture)


# --- proxy de salida -------------------------------------------------------------------

@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "10.0.0.8", "192.168.1.1", "169.254.169.254", "::1",
                                  "::ffff:127.0.0.1", "0.0.0.0"])
def test_egress_refuses_private_addresses(host):
    assert egress.public_addresses(host, 443) == []


def test_egress_accepts_public_literals_and_rejects_bad_ports():
    assert egress.public_addresses("1.1.1.1", 443)
    assert egress.public_addresses("1.1.1.1", 0) == []


def _ask(proxy, raw: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", proxy.server.server_address[1]), timeout=5) as sock:
        sock.sendall(raw)
        return sock.recv(200)


def test_egress_proxy_refuses_tunnels_and_requests_to_the_local_network():
    with egress.EgressProxy() as proxy:
        assert _ask(proxy, b"CONNECT 127.0.0.1:8765 HTTP/1.1\r\nHost: 127.0.0.1:8765\r\n\r\n").startswith(b"HTTP/1.1 403")
        assert _ask(proxy, b"GET http://localhost:8765/ HTTP/1.1\r\nHost: localhost\r\n\r\n").startswith(b"HTTP/1.1 403")
        assert _ask(proxy, b"GET ftp://ejemplo.es/ HTTP/1.1\r\n\r\n").startswith(b"HTTP/1.1 403")
        assert proxy.refused == ["127.0.0.1:8765", "localhost:8765"]
        assert proxy.playwright() == {"server": proxy.url, "bypass": "<-loopback>"}


# --- capturas: aviso de cookies y estilos (con Chrome, si lo hay) ----------------------

PAGE = """<!doctype html><html><head><link rel="stylesheet" href="https://estilos.example/falta.css"></head>
<body style="margin:0">
<header style="position:fixed;top:0;left:0;right:0;height:60px;background:#fff">
  <nav><a href="/">Inicio</a> <a href="/cookies">Política de cookies</a> <a href="/contacto">Contacto</a></nav>
</header>
<div id="barra" style="position:fixed;top:60px;left:0;right:0;height:40px;background:#ddd">
  <a href="/cookies">Política de cookies</a> <button>Reservar</button></div>
<main style="padding-top:110px;height:2000px"><h1>Reformas en Ibiza</h1></main>
<div id="aviso" style="position:fixed;bottom:0;left:0;right:0;height:120px;background:#eee;z-index:999">
  Usamos cookies propias y de terceros. <button>Aceptar</button> <button>Rechazar</button></div>
<div id="CybotCookiebotDialog" style="position:fixed;top:30%;left:30%;width:300px;height:200px">Consentimiento</div>
<div id="velo" style="position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:500"></div>
</body></html>"""


@pytest.fixture
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    chrome = screenshot.find_chrome(None)
    if not chrome:
        pytest.skip("Sin Chrome en esta máquina")
    with sync_api.sync_playwright() as pw:
        launched = pw.chromium.launch(executable_path=chrome, headless=True)
        yield launched
        launched.close()


def serve(context):
    """La portada de PAGE en https://reformas.example/; la hoja de estilos externa no llega."""
    def handler(route):
        if route.request.url == "https://reformas.example/":
            route.fulfill(status=200, body=PAGE, content_type="text/html")
        else:
            route.abort()
    context.route("**/*", handler)


def test_capture_hides_consent_banners_but_not_the_site_header(browser, tmp_path):
    result = screenshot.capture(browser, "https://reformas.example/", screenshot.DESKTOP, "desktop", tmp_path, False,
                                context_setup=serve, fold_only=True)
    assert result["ok"] and (tmp_path / "desktop-fold.png").is_file()
    hidden = result["consent_hidden"]
    assert "#CybotCookiebotDialog" in hidden and "velo" in hidden
    assert any(item.startswith("aviso: Usamos cookies") for item in hidden)
    assert "<header" in result["rendered_html"] and "Reformas en Ibiza" in result["rendered_html"]


def test_capture_retries_once_and_flags_missing_stylesheets(browser, tmp_path):
    result = screenshot.capture(browser, "https://reformas.example/", screenshot.MOBILE, "mobile", tmp_path, True,
                                context_setup=serve, fold_only=True)
    assert result["ok"] and result["reloaded"]
    assert result["stylesheets_failed"] == ["https://estilos.example/falta.css"]
    assert screenshot.unreliable(result) and not screenshot.unreliable({"stylesheets_failed": []})


def test_consent_hiding_keeps_the_header_visible(browser):
    page = browser.new_page()
    page.set_content(PAGE)
    screenshot.hide_consent(page)
    shown = page.evaluate("""() => ['header', '#barra', '#aviso', '#CybotCookiebotDialog', '#velo']
        .map(s => getComputedStyle(document.querySelector(s)).display)""")
    page.close()
    assert shown == ["block", "block", "none", "none", "none"]


def test_unstyled_captures_are_not_shown_to_the_reviewer(tmp_path):
    import reviewer
    folder = tmp_path / "lead" / "c1"
    folder.mkdir(parents=True)
    for kind in ("mobile", "desktop"):
        (folder / f"{kind}-fold.png").write_bytes(b"png")
    queue = type("Q", (), {"assets": tmp_path})()
    review = {"capture_id": "c1", "scan": {"capture": {"unstyled": ["desktop"], "consent_hidden": True}}}
    assert [p.name for p in reviewer.captures(queue, "lead", review)] == ["mobile-fold.png"]
    lines = reviewer._capture_lines(review["scan"]["capture"])
    assert "no se adjunta" in lines[0] and "cookies" in lines[1]


# --- descartar saca el borrador de «Para enviar» -----------------------------------------

def test_discarding_takes_the_draft_out_of_the_outbox_until_you_change_your_mind(setup):
    queue, manager, _ = setup
    lead = add_plain_lead(queue, manager)
    mid = manager.start_draft(lead, subjects=["la carta en pdf"], body=BODY)
    assert [d["lead_id"] for d in manager.outbox()] == [lead]
    assert next(r for r in manager.lead_rows() if r["id"] == lead)["stage"] == "listo"

    queue.decide(lead, "discarded")
    assert manager.outbox() == []
    assert next(r for r in manager.lead_rows() if r["id"] == lead)["stage"] == "descartado"
    with pytest.raises(CRMError, match="descartaste"):
        manager.send(mid, Outbox())
    assert manager.message(mid)["status"] == "draft"  # el borrador se guarda

    queue.decide(lead, "pending")
    assert [d["lead_id"] for d in manager.outbox()] == [lead]
    manager.send(mid, Outbox())
    assert manager.message(mid)["status"] == "sent"


def test_discard_button_in_the_inbox_empties_para_enviar(setup):
    queue, manager, _ = setup
    lead = add_plain_lead(queue, manager)
    manager.start_draft(lead, subjects=["la carta en pdf"], body=BODY)
    client, token = client_for(queue)
    assert "Sa Punta" in client.get("/enviar").data.decode()
    response = client.post(f"/lead/{lead}/decision", data={"token": token, "decision": "discarded"},
                           follow_redirects=True)
    assert "sale de «Para enviar»" in response.data.decode()
    assert "Sa Punta" not in client.get("/enviar").data.decode()
    assert "descartaste" in client.get(f"/lead/{lead}").data.decode()


# --- indicaciones del primer mensaje -----------------------------------------------------

def test_instructions_lead_the_angle_and_count_as_seen(setup):
    queue, manager, _ = setup
    lead = add_plain_lead(queue, manager)
    card = queue.card(lead)
    wish = "La web está bien, pero para un estudio de cocinas no está a la altura. El captcha es una simple suma."
    prompt = first_email.build_prompt(card, None, OUTREACH, "email", wish)
    assert "INDICACIONES DE PABLO" in prompt and wish in prompt
    assert prompt.index("INDICACIONES DE PABLO") > prompt.index("Escribe el email 1")  # lo último que lee
    assert "cuenta como hecho comprobado" in prompt and "captcha fácil" in prompt and "skipped" in prompt
    assert "junto con lo que Pablo dice haber visto" in prompt
    plain = first_email.build_prompt(card, None, OUTREACH, "email", "")
    assert "INDICACIONES" not in plain and "En skipped, una cadena vacía." in plain


def test_writer_reports_what_it_left_out_of_the_instructions(setup):
    queue, manager, _ = setup
    card = queue.card(add_plain_lead(queue, manager))

    class FakeLLM:
        def json(self, prompt, schema, system=""):
            assert "skipped" in schema["required"]
            return Answer({"subjects": ["vuestras cocinas"], "body": BODY, "fact": "visto por Pablo: la web",
                           "note": "ángulo: proyectos", "skipped": "lo del captcha: es seguridad"}, "fake")

    out = first_email.draft(card, None, OUTREACH, llm=FakeLLM(), instructions="el captcha es una suma")
    assert out["skipped"] == "lo del captcha: es seguridad"
    assert "Fuera de tus indicaciones: lo del captcha" in out["note"]
    assert first_email.draft(card, None, OUTREACH, llm=FakeLLM())["skipped"] == ""  # sin indicaciones no aplica


def test_scan_notes_are_not_facts_for_the_message():
    evidence = ["La captura móvil muestra una página más ancha que la pantalla.", "Web indicada en la ficha.",
                "La revisión automática requiere confirmar el aspecto visual.",
                "No se pudo obtener una captura móvil válida.", "La ficha de Google enlaza a su Facebook, no a su web."]
    assert first_email.facts({"evidence": evidence}, None) == [evidence[0], evidence[-1]]


def test_inbox_keeps_the_instructions_and_shows_what_was_left_out(setup):
    queue, manager, _ = setup
    lead = add_plain_lead(queue, manager)

    def drafter(card, ai, **options):
        assert options["instructions"] == "habla de sus proyectos"
        return {"subjects": ["vuestros proyectos"], "body": BODY, "note": "IA (prueba)", "skipped": "nada de cifras"}

    client, token = client_for(queue, drafter=drafter)
    response = client.post(f"/lead/{lead}/preparar", follow_redirects=True,
                           data={"token": token, "modo": "ia", "indicaciones": "habla de sus proyectos"})
    page = response.data.decode()
    assert "De tus indicaciones ha dejado fuera: nada de cifras" in page
    assert manager.current_thread(lead)["instructions"] == "habla de sus proyectos"
    assert ">habla de sus proyectos</textarea>" in page  # «Volver a redactar con IA» no las pierde


# --- web puesta a mano -------------------------------------------------------------------

FACEBOOK = "https://m.facebook.com/pages/category/Local-Service/Dise%C3%B1os-Cocibiza-1779240725698211/?locale2=es_ES"


def test_facebook_page_links_from_google_point_to_the_page_id():
    assert social.parse(FACEBOOK) == ("facebook", "1779240725698211")
    assert social.parse("https://www.facebook.com/pages/foo") is None


def test_manual_website_survives_a_new_lot(tmp_path):
    queue = ReviewQueue(tmp_path)
    business = Business("Diseños Cocibiza", "Eivissa", "reformas", url=FACEBOOK, source="dataforseo", source_id="c")
    queue.add([business])
    queue.assess(business.key, asdict(Review("no_website", "media", "", [])))
    assert queue.set_website(business.key, "https://cocibiza.example/")
    queue.add([business])  # el siguiente lote trae la ficha otra vez, con su Facebook
    stored = queue.card(business.key)["business"]
    assert stored["manual_url"] == "https://cocibiza.example/" and stored["url"] == FACEBOOK


def test_scan_uses_the_manual_website_and_notes_where_google_points(monkeypatch, tmp_path, settings):
    monkeypatch.setattr(site_review, "public_url", lambda url: True)
    html = ("<!doctype html><html><head><title>Cocibiza</title></head><body><h1>Cocinas a medida en Ibiza</h1>"
            "<p>Diseñamos y montamos cocinas. Pide presupuesto.</p></body></html>")

    def response(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        assert request.url.host == "cocibiza.example"
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    business = Business("Diseños Cocibiza", "Eivissa", "reformas", url=FACEBOOK, source="dataforseo",
                        manual_url="https://cocibiza.example/")
    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        review = SiteReviewer(client, tmp_path).review(business.key, business, None, settings)
    assert review.website == "https://cocibiza.example/" and review.status != "no_website"
    assert review.evidence[0] == "La ficha de Google enlaza a su Facebook, no a su web."
    assert "Web indicada a mano en la bandeja." in review.evidence


@pytest.fixture
def settings():
    from discovery import load_settings
    return load_settings()


def test_inbox_saves_the_website_and_rescans_the_lead(setup):
    queue, manager, _ = setup
    lead = add_plain_lead(queue, manager)
    launched = []
    client, token = client_for(queue, spawner=launched.append)
    page = client.post(f"/lead/{lead}/web", data={"token": token, "web": "https://instagram.com/sapunta"},
                       follow_redirects=True).data.decode()
    assert "no cuentan como web" in page and launched == []
    assert client.post(f"/lead/{lead}/web", data={"web": "sapunta.com"}).status_code == 403

    page = client.post(f"/lead/{lead}/web", data={"token": token, "web": "sapunta.com"},
                       follow_redirects=True).data.decode()
    assert queue.card(lead)["business"]["manual_url"] == "https://sapunta.com"
    assert launched == [("scan", "--lead", lead)] and "puesta por ti" in page and "Volver a la de Google" in page

    client.post(f"/lead/{lead}/web", data={"token": token, "web": "otra.es", "volver": "1"})
    assert queue.card(lead)["business"]["manual_url"] == "" and len(launched) == 2
