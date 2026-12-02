from dataclasses import asdict

import httpx
import pytest

import site_review
from llm import LLM
from discovery import Business, DataForSEO, csv_businesses, load_settings
from review_queue import ReviewQueue
from review_web import create_app
from web_helpers import signed_in
from site_review import Review, SiteReviewer


@pytest.fixture
def settings():
    return load_settings()


def test_discovery_reads_task_cost_and_paginates_ibiza():
    def handler(request):
        assert request.url.path == "/v3/business_data/business_listings/search/live"
        assert b'"categories":["dentist"]' in request.content
        assert b'"offset":2' in request.content
        result = {"total_count": 6, "items": [
            {"title": "Consulta A", "address_info": {"city": "Eivissa", "country_code": "ES"},
             "place_id": "a", "rating": {"votes_count": 29}, "url": "https://consulta.example",
             "latitude": 38.91, "longitude": 1.43},
            {"title": "Consulta B", "address_info": {"city": "Es Pujols", "country_code": "ES"},
             "latitude": 38.72, "longitude": 1.45},
        ]}
        return httpx.Response(200, json={"status_code": 20000, "cost": 0.01,
                                         "tasks": [{"status_code": 20000, "result": [result]}]})

    with httpx.Client(base_url="https://api.dataforseo.com/v3/", transport=httpx.MockTransport(handler)) as client:
        provider = DataForSEO(client, 5)
        businesses, offset = provider.discover("Eivissa", "38.91,1.43,5", "salud", ["dentist"], 2, 2)
    assert len(businesses) == 1 and businesses[0].reviews == 29
    assert offset == 4 and provider.calls == 1 and provider.cost == 0.01


def test_csv_supports_url_without_business_name(tmp_path, settings):
    path = tmp_path / "input.csv"
    path.write_text("name,url\n,https://www.consulta.example\n", encoding="utf-8")
    business, = list(csv_businesses(path, settings))
    assert business.name == "consulta.example"


@pytest.mark.parametrize(("website", "status"), [
    ("https://www.consulta.example", "unverified"),
    ("https://www.instagram.com/consulta", "no_website"),
])
def test_distinguishes_blocked_website_from_missing_website(monkeypatch, tmp_path, settings, website, status):
    monkeypatch.setattr(site_review, "public_url", lambda url: True)

    def response(request):
        return httpx.Response(404 if request.url.path == "/robots.txt" else 403)

    class Search:
        def search_websites(self, business, search):
            return [{"url": "https://www.doctoralia.es/consulta", "title": business.name}]

    business = Business("Consulta azul", "Eivissa", "salud", url=website, source="dataforseo", reviews=35)
    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        review = SiteReviewer(client, tmp_path).review(business.key, business, Search(), settings)
    assert review.status == status


def test_respects_robots_for_redirected_home(monkeypatch, tmp_path):
    monkeypatch.setattr(site_review, "public_url", lambda url: True)
    visited = []

    def response(request):
        visited.append(str(request.url))
        if request.url.host == "consulta.example" and request.url.path == "/":
            return httpx.Response(302, headers={"location": "https://blocked.example/"})
        if request.url.host == "blocked.example":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        with pytest.raises(site_review.WebsiteUnavailable, match="robots.txt"):
            SiteReviewer(client, tmp_path).homepage("https://consulta.example/")
    assert visited[-1] == "https://blocked.example/robots.txt"


def test_does_not_open_admin_redirect(monkeypatch, tmp_path):
    monkeypatch.setattr(site_review, "public_url", lambda url: True)

    def response(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        assert request.url.path == "/"
        return httpx.Response(302, headers={"location": "/wp-admin/setup-config.php"})

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        with pytest.raises(site_review.WebsiteUnavailable, match="administración"):
            SiteReviewer(client, tmp_path).homepage("https://consulta.example/")


def test_reads_a_homepage_through_the_existing_analyzers(monkeypatch, tmp_path, settings):
    monkeypatch.setattr(site_review, "public_url", lambda url: True)
    html = ("<!doctype html><html><head><title>Consulta Azul</title></head>"
            "<body><h1>Clínica dental en Eivissa</h1>"
            "<p>Ofrecemos tratamientos dentales y ortodoncia. Pide tu cita.</p></body></html>")

    def response(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    business = Business("Consulta Azul", "Eivissa", "salud", url="https://consulta.example", reviews=35)
    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        reviewer = SiteReviewer(client, tmp_path)
        review = reviewer.review(business.key, business, None, settings)
    assert review.status == "unverified"
    assert review.website == business.url
    assert review.evidence[-1] == "No se pudo obtener una captura móvil válida."


def test_visual_issue_is_eligible_even_when_stack_is_current(tmp_path):
    class Vision:
        def assess(self, folder, note=""):
            return {"usable": True, "visual_design": {"score": 2, "evidence": "Contraste bajo en móvil."},
                    "clarity": {"score": 0, "evidence": "Servicios visibles."},
                    "conversion": {"score": 0, "evidence": "Botón de cita visible."}}

    initial = Review("unverified", "baja", "Facilitar citas.", [], screenshots=["mobile", "desktop"])
    old = {"design_signals": [], "tech_points": 0}
    first = {"generic_h1": False, "ctas": ["Pide cita"], "contact_in_header": True}
    with httpx.Client() as client:
        reviewer = SiteReviewer(client, tmp_path, vision=Vision())
        result = reviewer.score(initial, old, first, {"ok": True}, "a")
    assert result.status == "improve"
    assert "Contraste bajo en móvil." in result.evidence


def test_lot_reviews_the_best_listings_first(tmp_path, settings, monkeypatch):
    import lead_score
    import prospecting_bot
    points = {"Baja": 40, "Alta": 75, "Fuera": 0, "Media": 60}
    queue = ReviewQueue(tmp_path)
    queue.add([Business(name, "Eivissa", "salud", source="dataforseo", source_id=name) for name in points])
    monkeypatch.setattr(lead_score, "prescreen", lambda business, settings, chain=False: {
        "skip_reason": "" if points[business.name] else "Fuera de perfil.", "score": points[business.name], "pitch": ""})
    monkeypatch.setattr(lead_score, "score", lambda *a: {"score": 50, "band": "warm", "pitch": ""})
    seen = []

    class Reviewer:
        browser = None

        def review(self, lead_id, business, provider, settings):
            seen.append(business.name)
            return Review("unverified", "baja", "", [])

    counts = prospecting_bot.evaluate(queue, Reviewer(), None, settings, "dataforseo", 2, False)
    assert seen == ["Alta", "Media"]
    assert (counts["reviewed"], counts["skipped"], counts["left"]) == (2, 1, 1)
    assert queue.unscanned() == 1  # «Baja» espera al próximo lote


def test_lot_skips_discovery_while_the_backlog_is_long(tmp_path):
    import argparse
    import prospecting_bot
    queue = ReviewQueue(tmp_path)
    queue.add([Business(f"Negocio {i}", "Eivissa", "salud", source="dataforseo", source_id=str(i)) for i in range(3)])
    auto = argparse.Namespace(discover=None)
    assert not prospecting_bot.should_discover(auto, queue, {"discover_below": 3})
    assert prospecting_bot.should_discover(auto, queue, {"discover_below": 4})
    assert prospecting_bot.should_discover(auto, queue, {"discover_below": 0})  # 0 = siempre
    assert prospecting_bot.should_discover(auto, queue, {})  # 3 < 100 por defecto: sí busca
    assert prospecting_bot.should_discover(argparse.Namespace(discover=True), queue, {"discover_below": 1})
    assert not prospecting_bot.should_discover(argparse.Namespace(discover=False), queue, {"discover_below": 0})


def test_untrusted_host_is_a_clear_400_not_a_500(tmp_path, settings, monkeypatch):
    monkeypatch.setenv("TANDEM_TRUSTED_HOSTS", "tandem.example")
    client = create_app(ReviewQueue(tmp_path), settings, outreach={}).test_client()
    response = client.get("/", base_url="https://otro.example")
    assert response.status_code == 400 and b"TANDEM_TRUSTED_HOSTS" in response.data
    assert client.get("/", base_url="https://tandem.example").status_code == 302  # a la página de entrada


def test_csv_then_provider_update_keeps_the_manual_decision(tmp_path, settings):
    queue = ReviewQueue(tmp_path)
    manual = Business("Consulta Ázul", "Eivissa", "salud")
    queue.add([manual])
    queue.assess(manual.key, asdict(Review("no_website", "media", "Pedir cita.", ["30 reseñas."], 65)))
    app = create_app(queue, settings, transport=lambda *a: ("<id@x>", "hola@impablo.dev"), outreach={})
    client = signed_in(app)
    assert "Consulta Ázul".encode() in client.get("/prospectos?todo=1").data
    with client.session_transaction() as session:
        token = session["token"]
    assert client.post(f"/lead/{manual.key}/decision", data={"decision": "interested"}).status_code == 403
    response = client.post(f"/lead/{manual.key}/decision", data={"decision": "interested", "token": token})
    assert response.status_code == 303

    discovered = Business("Consulta Azul", "Eivissa", "salud", source="dataforseo", source_id="place")
    moved = Business("Consulta Azul", "Sant Antoni", "salud", source="dataforseo", source_id="place")
    queue.add([discovered])
    queue.add([moved])
    assert queue.summary()["discovered"] == 1
    assert queue.summary()["pending"] == 0
    assert queue.summary()["interested"] == 1
    assert b"Sant Antoni" in client.get(f"/lead/{manual.key}").data


def test_vision_from_env_picks_the_provider_with_a_key(monkeypatch):
    from site_review import Vision
    for name in ("PROSPECTING_VISION_MODEL", "PROSPECTING_VISION_PROVIDER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
                 "TANDEM_ALLOW_CLI"):
        monkeypatch.delenv(name, raising=False)
    assert Vision.from_env() is None
    # Un modelo sin proveedor ni clave: tu sesión de Codex, no una clave que no hay.
    monkeypatch.setenv("PROSPECTING_VISION_MODEL", "modelo-con-vision")
    assert (Vision.from_env().provider, Vision.from_env().key) == ("codex-cli", "")
    # Lo mismo con el proveedor de vision.model si es de su familia.
    assert Vision.from_env("codex-cli/gpt-6-luna").label == "codex-cli/modelo-con-vision"
    monkeypatch.setenv("OPENAI_API_KEY", "sk-prueba")
    vision = Vision.from_env()
    assert (vision.provider, vision.key, vision.model) == ("openai", "sk-prueba", "modelo-con-vision")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant")
    assert Vision.from_env().provider == "openai"  # un modelo que no es de Claude no va a Anthropic
    monkeypatch.setenv("PROSPECTING_VISION_MODEL", "claude-haiku-5-5")
    assert Vision.from_env().provider == "anthropic"
    monkeypatch.setenv("PROSPECTING_VISION_PROVIDER", "OpenAI")
    assert Vision.from_env().provider == "openai"
    monkeypatch.setenv("PROSPECTING_VISION_PROVIDER", "gemini")
    with pytest.raises(ValueError):
        Vision.from_env()
    # Sin CLI (como las demás cuentas), un modelo sin proveedor ni clave sí pide la clave.
    monkeypatch.delenv("PROSPECTING_VISION_PROVIDER")
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.setenv("PROSPECTING_VISION_MODEL", "modelo-con-vision")
    monkeypatch.setenv("TANDEM_ALLOW_CLI", "0")
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        Vision.from_env()


def test_main_account_never_needs_an_api_key(monkeypatch, caplog):
    """PROSPECTING_<PAPEL>_PROVIDER=openai sin OPENAI_API_KEY: la cuenta principal usa su sesión."""
    from llm import LLMError
    from review_web import role_model
    for name in ("PROSPECTING_VISION_MODEL", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "TANDEM_ALLOW_CLI"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PROSPECTING_VISION_PROVIDER", "openai")
    monkeypatch.setenv("PROSPECTING_VISION_MODEL", "gpt-6-luna")
    vision = site_review.Vision.from_env("codex-cli/gpt-6-luna")
    assert (vision.label, vision.key) == ("codex-cli/gpt-6-luna", "")
    assert "PROSPECTING_VISION_PROVIDER=openai" in caplog.text
    import os
    shown = role_model("VISION", "codex-cli/gpt-6-luna", env=os.environ)
    assert shown["provider"] == "codex-cli" and "tu sesión" in shown["origin"]
    assert LLM.build("REVIEWER", "anthropic", "claude-haiku-5-5").provider == "claude-cli"
    # Las demás cuentas (su propio entorno, sin CLI) siguen necesitando su clave.
    with pytest.raises(LLMError, match="OPENAI_API_KEY"):
        LLM.build("REVIEWER", "openai", "gpt-6-luna", env={"TANDEM_ALLOW_CLI": "0"})
    assert role_model("VISION", "", env={"TANDEM_ALLOW_CLI": "0", "PROSPECTING_VISION_PROVIDER": "openai",
                                         "PROSPECTING_VISION_MODEL": "x"})["provider"] == "openai"


def test_openai_vision_sends_both_captures_and_reads_the_json(tmp_path, monkeypatch):
    import json as jsonlib
    import site_review
    for tag in ("mobile", "desktop"):
        (tmp_path / f"{tag}-fold.png").write_bytes(b"\x89PNG" + tag.encode())
    answer = {"usable": True, "visual_design": {"score": 2, "evidence": "Texto diminuto en la captura móvil."},
              "clarity": {"score": 0, "evidence": "Se ve que es una gestoría."},
              "conversion": {"score": 1, "evidence": "El teléfono solo aparece abajo."}}
    seen = {}

    def post(url, **kwargs):
        seen.update(url=url, **kwargs)
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"role": "assistant", "content": jsonlib.dumps(answer), "refusal": None}}]})

    monkeypatch.setattr(site_review.httpx, "post", post)
    result = site_review.Vision(LLM("openai", "modelo-con-vision", "sk-prueba")).assess(tmp_path)
    assert result == answer
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer sk-prueba"
    body = seen["json"]
    assert body["response_format"]["json_schema"]["strict"] is True
    images = [part for part in body["messages"][0]["content"] if part["type"] == "image_url"]
    assert len(images) == 2 and all(part["image_url"]["url"].startswith("data:image/png;base64,") for part in images)


def test_openai_refusal_counts_as_unavailable(tmp_path, monkeypatch):
    import site_review
    for tag in ("mobile", "desktop"):
        (tmp_path / f"{tag}-fold.png").write_bytes(b"\x89PNG")
    monkeypatch.setattr(site_review.httpx, "post", lambda url, **kwargs: httpx.Response(
        200, request=httpx.Request("POST", url),
        json={"choices": [{"message": {"content": None, "refusal": "No puedo ayudar con eso."}}]}))
    with pytest.raises(ValueError):
        site_review.Vision(LLM("openai", "modelo", "sk-prueba")).assess(tmp_path)
