from dataclasses import asdict

import httpx
import pytest

import site_review
from discovery import Business, DataForSEO, csv_businesses, load_settings
from review_queue import ReviewQueue
from review_web import create_app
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
        def assess(self, folder):
            return {"usable": True, "visual_design": {"score": 2, "evidence": "Contraste bajo en móvil."},
                    "clarity": {"score": 0, "evidence": "Servicios visibles."},
                    "conversion": {"score": 0, "evidence": "Botón de cita visible."}}

    initial = Review("unverified", "baja", "Facilitar citas.", [], screenshots=["mobile", "desktop"])
    old = {"design_signals": [], "tech_points": 0}
    first = {"generic_h1": False, "ctas": ["Pide cita"], "contact_in_header": True}
    with httpx.Client() as client:
        reviewer = SiteReviewer(client, tmp_path, vision=Vision())
        result = reviewer.score(initial, 25, old, first, {"ok": True}, "a")
    assert result.status == "improve" and result.priority > 0
    assert "Contraste bajo en móvil." in result.evidence


def test_csv_then_provider_update_keeps_the_manual_decision(tmp_path, settings):
    queue = ReviewQueue(tmp_path)
    manual = Business("Consulta Ázul", "Eivissa", "salud")
    queue.add([manual])
    queue.assess(manual.key, asdict(Review("no_website", "media", "Pedir cita.", ["30 reseñas."], 55)))
    app = create_app(queue, settings)
    client = app.test_client()
    assert "Consulta Ázul".encode() in client.get("/").data
    with client.session_transaction() as session:
        token = session["token"]
    assert client.post(f"/decision/{manual.key}", data={"decision": "interested"}).status_code == 403
    response = client.post(f"/decision/{manual.key}", data={"decision": "interested", "token": token})
    assert response.status_code == 303

    discovered = Business("Consulta Azul", "Eivissa", "salud", source="dataforseo", source_id="place")
    moved = Business("Consulta Azul", "Sant Antoni", "salud", source="dataforseo", source_id="place")
    queue.add([discovered])
    queue.add([moved])
    assert queue.summary()["discovered"] == 1
    assert queue.summary()["pending"] == 0
    assert queue.summary()["interested"] == 1
    assert b"Sant Antoni" in client.get("/?tab=interested").data
