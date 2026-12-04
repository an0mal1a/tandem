"""Piloto automático: perfil de cliente, puntuación, embudo y análisis completo."""
import json
import subprocess
from dataclasses import asdict

import httpx
import pytest

import autopilot
import common
import lead_score
import prospecting_bot
from discovery import Business, CategoryCache, DataForSEO, from_listing, load_settings, unknown_categories
from review_queue import ReviewQueue
from site_review import Review


@pytest.fixture
def settings():
    # Estas pruebas simulan Claude Code: no dependen de lo que diga autopilot.model en config/ibiza.yaml.
    loaded = load_settings()
    loaded.setdefault("autopilot", {})["model"] = "claude-cli/"
    return loaded


def business(**overrides):
    data = dict(name="Estudio Riera Arquitectura", town="Santa Eulària des Riu", sector="arquitectura",
                source="dataforseo", source_id="riera", reviews=24, rating=4.8, claimed=True, has_hours=True,
                photos=40, phone="+34 971 000 000", category="Arquitecto", category_ids=("architect",),
                url="https://riera.example")
    data.update(overrides)
    return Business(**data)


def test_listing_reads_work_time_and_skips_closed_forever():
    item = {"title": "Sa Punta Charter", "address_info": {"city": "Sant Antoni", "country_code": "ES"},
            "place_id": "p", "rating": {"votes_count": 120, "value": 4.7}, "is_claimed": True,
            "category": "Alquiler de barcos", "category_ids": ["boat_rental_service", "boat_tour_agency"],
            "phone": "+34 600 000 000", "total_photos": 85, "latitude": 38.98, "longitude": 1.30,
            "work_time": {"work_hours": {"current_status": "temporarily_closed", "timetable": {
                "monday": [{"open": {"hour": 9, "minute": 0}, "close": {"hour": 19, "minute": 30}}]}}}}
    found = from_listing(item, "Ibiza", "nautica")
    assert found.seasonal and found.has_hours and found.hours == "lunes 09:00-19:30"
    assert found.category_ids == ("boat_rental_service", "boat_tour_agency")
    assert found.rating == 4.7 and found.photos == 85 and found.phone
    closed = {**item, "work_time": {"work_hours": {"current_status": "closed_forever"}}}
    assert from_listing(closed, "Ibiza", "nautica") is None


def test_tapas_bar_is_out_of_profile_even_if_it_rents_the_venue(settings):
    bar = business(name="Bar Can Pep", sector="eventos", category="Bar de tapas",
                   category_ids=("tapas_bar", "event_venue"), reviews=900)
    lead = lead_score.prescreen(bar, settings)
    assert lead["band"] == "skip" and "fuera del perfil" in lead["skip_reason"]


def test_main_category_moves_the_lead_to_its_real_sector(settings):
    agency = business(sector="consultoras", category_ids=("marketing_agency", "consultant"))
    sector, data, reason = lead_score.classify(agency, settings)
    assert sector == "agencias" and data["tier"] == "A" and not reason


def test_inactive_listing_is_not_reviewed(settings):
    ghost = business(reviews=1, claimed=False, has_hours=False, photos=0)
    assert "actividad" in lead_score.prescreen(ghost, settings)["skip_reason"]


def test_weak_tier_c_listing_cannot_reach_warm_and_is_skipped(settings):
    settings["sectors"]["transporte"]["tier"] = "C"
    weak = business(sector="transporte", category_ids=("car_rental_agency",), reviews=3, rating=3.2,
                    claimed=False, has_hours=False, photos=0, phone="")
    lead = lead_score.prescreen(weak, settings)
    assert lead["skip_reason"].startswith("Aunque su web")
    busy = business(sector="transporte", category_ids=("car_rental_agency",), reviews=200, rating=4.6)
    assert not lead_score.prescreen(busy, settings)["skip_reason"]


def test_final_score_bands_and_breakdown(settings):
    lead = lead_score.score(business(), {"status": "redesign", "renewal_score": 62}, settings)
    parts = {part["key"]: part for part in lead["parts"]}
    assert sum(part["max"] for part in lead["parts"]) == 100
    assert parts["sector"]["points"] == 35 and parts["gap"]["points"] == 30
    assert "renovación 62/100" in parts["gap"]["detail"]
    assert lead["score"] >= 80 and lead["band"] == "hot"
    kept = lead_score.score(business(), {"status": "keep"}, settings)
    assert kept["band"] != "hot" and kept["score"] < lead["score"]


def test_good_website_still_counts_for_software_sectors(settings):
    consultancy = business(sector="consultoras", category_ids=("consultant",))
    clinic = business(sector="salud", category_ids=("dentist",))
    gap = lambda b: next(p for p in lead_score.score(b, {"status": "keep"}, settings)["parts"] if p["key"] == "gap")
    assert gap(consultancy)["points"] > gap(clinic)["points"]
    assert "software" in gap(consultancy)["detail"]


def test_chain_loses_independence_points(settings):
    alone = lead_score.score(business(), {"status": "improve"}, settings)
    chain = lead_score.score(business(), {"status": "improve"}, settings, chain=True)
    assert alone["score"] - chain["score"] == 3
    assert any("cadena" in note for note in chain["notes"])


def test_categories_endpoint_is_cached_and_validated(tmp_path, settings):
    calls = []

    def handler(request):
        calls.append(request.method)
        assert request.url.path == "/v3/business_data/business_listings/categories"
        return httpx.Response(200, json={"status_code": 20000, "cost": 0, "tasks": [{"status_code": 20000, "result": [
            {"category_name": "architect", "business_count": 900}, {"category_name": "dentist", "business_count": 50}]}]})

    with httpx.Client(base_url="https://api.dataforseo.com/v3/", transport=httpx.MockTransport(handler)) as client:
        provider = DataForSEO(client, 1)
        cache = CategoryCache(tmp_path / "categories.json")
        known = cache.load(provider)
        assert cache.load(provider) == known
    assert calls == ["GET"] and provider.calls == 0
    missing = unknown_categories(settings, known)
    assert "interior_designer" in missing["arquitectura"] and "architect" not in missing["arquitectura"]


def test_funnel_skips_out_of_profile_without_touching_the_web(tmp_path, settings):
    queue = ReviewQueue(tmp_path)
    bar = business(name="Bar Can Pep", source_id="bar", category_ids=("bar",))
    good = business()
    queue.add([bar, good])

    class Reviewer:
        reviewed = []

        def review(self, lead_id, item, provider, settings):
            self.reviewed.append(item.name)
            return Review("redesign", "alta", "", ["La captura móvil muestra una página más ancha que la pantalla."],
                          website=item.url, renewal_score=70)

    reviewer = Reviewer()
    counts = prospecting_bot.evaluate(queue, reviewer, None, settings, "dataforseo", 10, False)
    assert reviewer.reviewed == [good.name]
    assert counts["skipped"] == 1 and counts["hot"] == 1
    cards, _ = queue.cards("pending")
    assert [card["business"]["name"] for card in cards] == [good.name]
    assert cards[0]["review"]["lead"]["band"] == "hot"
    assert cards[0]["review"]["opportunity"].startswith("Portfolio")
    every, _ = queue.cards("all")
    assert {card["review"]["status"] for card in every} == {"redesign", "skipped"}


def hot_queue(tmp_path, settings):
    queue = ReviewQueue(tmp_path / "review")
    lead = business()
    queue.add([lead])
    review = asdict(Review("redesign", "alta", "", [], website=lead.url, renewal_score=70))
    review["lead"] = lead_score.score(lead, review, settings)
    review["priority"] = review["lead"]["score"]
    queue.assess(lead.key, review)
    return queue, lead


def test_analysis_runs_claude_with_narrow_permissions(monkeypatch, tmp_path, settings):
    monkeypatch.setattr(common, "PROSPECTS", tmp_path / "prospects")
    monkeypatch.setattr(common, "ROOT", tmp_path)
    monkeypatch.setattr(common, "PIPELINE", tmp_path / "index.csv")
    monkeypatch.setattr(autopilot.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secreto")
    monkeypatch.setenv("OPENAI_API_KEY", "secreto")
    queue, lead = hot_queue(tmp_path, settings)
    seen = {}

    def fake_run(cmd, input, cwd, env, **kwargs):
        seen.update(cmd=cmd, input=input, env=env)
        slug = common.slugify(lead.url)
        (tmp_path / "prospects" / slug / "outreach").mkdir(parents=True)
        (tmp_path / "prospects" / slug / "analysis.md").write_text("# Análisis\n", encoding="utf-8")
        (tmp_path / "prospects" / slug / "outreach" / "email-2026-11-27.md").write_text("Hola", encoding="utf-8")
        common.upsert_pipeline(slug, name=lead.name, url=lead.url, potential="alto", renewal="nueva")
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": "Hecho", "total_cost_usd": 0.4}), "")

    monkeypatch.setattr(autopilot.subprocess, "run", fake_run)
    results = autopilot.analyze_hot(queue, settings)
    assert results[0]["status"] == "done" and results[0]["potential"] == "alto"
    assert results[0]["drafts"] == ["email-2026-11-27.md"]
    tools = seen["cmd"][seen["cmd"].index("--allowedTools") + 1]
    assert "Write(prospects/**)" in tools and "WebFetch" not in tools and "Bash(uv run python tools/*)" in tools
    assert seen["cmd"][seen["cmd"].index("--permission-mode") + 1] == "dontAsk"
    assert "ANTHROPIC_API_KEY" not in seen["env"]
    assert "OPENAI_API_KEY" not in seen["env"]
    assert seen["input"].startswith(f"/analyze {lead.url} --gbp review/gbp/")
    gbp = (tmp_path / "review" / "gbp" / f"{lead.key}.md").read_text(encoding="utf-8")
    assert "Número de reseñas: 24" in gbp and "DataForSEO" in gbp
    assert autopilot.analyze_hot(queue, settings) == []
    card, = queue.cards("pending")[0]
    assert card["analysis"]["status"] == "done"


def test_analysis_dry_run_changes_nothing(monkeypatch, tmp_path, settings):
    monkeypatch.setattr(common, "PROSPECTS", tmp_path / "prospects")
    monkeypatch.setattr(common, "ROOT", tmp_path)
    monkeypatch.setattr(autopilot.shutil, "which", lambda name: "/usr/bin/claude")
    queue, lead = hot_queue(tmp_path, settings)
    result, = autopilot.analyze_hot(queue, settings, dry_run=True)
    assert result["status"] == "dry_run" and result["prompt"].startswith("/analyze")
    assert not (tmp_path / "review" / "gbp").exists()
    assert len(queue.for_analysis(80, 5)) == 1


def test_failed_analysis_can_be_retried(monkeypatch, tmp_path, settings):
    monkeypatch.setattr(common, "PROSPECTS", tmp_path / "prospects")
    monkeypatch.setattr(common, "ROOT", tmp_path)
    monkeypatch.setattr(common, "PIPELINE", tmp_path / "index.csv")
    monkeypatch.setattr(autopilot.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setattr(autopilot.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 1, json.dumps({"is_error": True, "result": "Límite alcanzado"}), ""))
    queue, lead = hot_queue(tmp_path, settings)
    result, = autopilot.analyze_hot(queue, settings)
    assert result["status"] == "failed" and "Límite" in result["error"]
    assert queue.for_analysis(80, 5) == []
    assert queue.forget_analysis(lead.key)
    assert len(queue.for_analysis(80, 5)) == 1
