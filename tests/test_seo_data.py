"""Fase 2 con Codex: el bot pide a DataForSEO los datos de SEO antes del análisis (tools/seo_data.py)."""
import json

import httpx
import pytest

import autopilot
import common
import seo_data
from discovery import Business, DataForSEO

CONFIG = {
    "deep_analysis": {"max_dataforseo_calls_per_prospect": 12, "max_cost_eur_per_prospect": 1.0,
                      "max_target_keywords": 6},
    "dataforseo": {"location_code": 2724, "language_code": "es", "depth": 20},
}


@pytest.fixture(autouse=True)
def prospects(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "PROSPECTS", tmp_path / "prospects")
    return tmp_path / "prospects"


def business(**overrides):
    data = dict(name="Estudio Riera Arquitectura", town="Santa Eulària des Riu", sector="arquitectura",
                source="dataforseo", source_id="riera", reviews=24, rating=4.8, claimed=True, has_hours=True,
                photos=40, phone="+34 971 000 000", category="Arquitecto", category_ids=("architect",),
                url="https://www.riera.example")
    data.update(overrides)
    return Business(**data)


def ok(result, cost=0.01):
    return {"status_code": 20000, "status_message": "Ok.", "cost": cost,
            "tasks": [{"status_code": 20000, "status_message": "Ok.", "result": result}]}


def serp(*domains):
    return [{"items": [{"type": "local_pack", "domain": "maps.example"}]
             + [{"type": "organic", "domain": d, "rank_group": i + 1} for i, d in enumerate(domains)]}]


class FakeAPI:
    """DataForSEO de mentira: apunta cada petición y responde según el endpoint."""

    def __init__(self, backlinks_denied=False):
        self.calls = []
        self.backlinks_denied = backlinks_denied

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v3/")
        body = json.loads(request.content)[0]
        self.calls.append((path, body))
        if path.startswith("dataforseo_labs/google/keyword_overview"):
            return httpx.Response(200, json=ok([{"items": [{"keyword": k, "keyword_info": {"search_volume": 90},
                                                             "keyword_properties": {"keyword_difficulty": 12}}
                                                            for k in body["keywords"]]}]))
        if path.startswith("serp/google/organic"):
            if "ibiza" in body["keyword"]:
                return httpx.Response(200, json=ok(serp("es.tripadvisor.com", "www.competidor-a.es", "riera.example",
                                                        "competidor-b.com", "x.com"), 0.002))
            return httpx.Response(200, json=ok(serp("competidor-b.com", "www.competidor-a.es", "paginasamarillas.es",
                                                    "competidor-c.es"), 0.002))
        if path.startswith("backlinks/summary") and self.backlinks_denied:
            return httpx.Response(200, json={"status_code": 20000, "cost": 0, "tasks": [
                {"status_code": 40204, "status_message": "Access denied. Visit Plans and Subscriptions", "result": None}]})
        if path.startswith("backlinks/summary"):
            return httpx.Response(200, json=ok([{"target": body["target"], "referring_domains": 7}], 0.02))
        return httpx.Response(404)


def client(api, max_calls=12):
    http = httpx.Client(base_url="https://api.dataforseo.com/v3/", transport=httpx.MockTransport(api))
    return DataForSEO(http, max_calls)


def chooser(*words):
    seen = []

    def pick(prompt, schema, system):
        seen.append(prompt)
        return {"keywords": [{"keyword": w, "reason": f"motivo de {w}"} for w in words]}

    pick.seen = seen
    return pick


def test_prefetch_saves_each_call_in_raw_seo_with_spain_and_spanish(prospects):
    api = FakeAPI()
    pick = chooser("Arquitecto Santa Eulària", "arquitecto santa eulària", "arquitecto ibiza", "  ", "12")
    log = seo_data.prefetch("riera-example", business(), {"website": "https://www.riera.example"}, {},
                            client=client(api), chooser=pick, config=CONFIG)
    assert "Santa Eulària des Riu" in pick.seen[0] and "ignora" not in pick.seen[0].lower()
    assert [k["keyword"] for k in log["keywords"]] == ["arquitecto santa eulària", "arquitecto ibiza"]
    assert log["keywords_by"] == "revisor IA" and log["errors"] == []
    # Keywords y SERP siempre en España y en español.
    for path, body in api.calls:
        if not path.startswith("backlinks"):
            assert (body["location_code"], body["language_code"]) == (2724, "es")
    assert [b["depth"] for p, b in api.calls if p.startswith("serp")] == [20, 20]
    # Competidores: los que más se repiten y mejor colocados, sin el propio dominio ni portales.
    assert log["competitors"] == ["competidor-b.com", "competidor-a.es"]  # los dos en 2 SERP; b llega al n.º 1
    assert [b["target"] for p, b in api.calls if p.startswith("backlinks")] == [
        "riera.example", "competidor-b.com", "competidor-a.es"]
    assert log["calls"] == 6 and log["cost_usd"] == pytest.approx(0.01 + 0.004 + 0.06)
    folder = prospects / "riera-example" / "raw" / "seo"
    assert sorted(p.name for p in folder.iterdir()) == [
        "backlinks-competidor-a-es.json", "backlinks-competidor-b-com.json", "backlinks-riera-example.json",
        "fetch_log.json", "keyword-difficulty.json", "serp-arquitecto-ibiza.json", "serp-arquitecto-santa-eularia.json"]
    saved = json.loads((folder / "serp-arquitecto-ibiza.json").read_text(encoding="utf-8"))
    assert saved["endpoint"] == "serp/google/organic/live/advanced" and saved["result"][0]["items"]
    assert saved["source"].startswith("tools/seo_data.py") and saved["cost_usd"] == 0.002
    assert json.loads((folder / "fetch_log.json").read_text(encoding="utf-8"))["files"][0] == \
        "raw/seo/keyword-difficulty.json"
    assert seo_data.already_fetched("riera-example")


def test_prefetch_stops_at_the_call_cap_and_says_so(prospects):
    api = FakeAPI()
    log = seo_data.prefetch("riera-example", business(), {}, {}, client=client(api, max_calls=3),
                            chooser=chooser("arquitecto ibiza", "arquitecto santa eulària"), config=CONFIG)
    assert [p.split("/")[0] for p, _ in api.calls] == ["dataforseo_labs", "serp", "serp"]
    assert log["calls"] == 3 and any("límite de 3" in e for e in log["errors"])
    assert not list((prospects / "riera-example" / "raw" / "seo").glob("backlinks-*"))


def test_prefetch_stops_at_the_cost_cap(prospects):
    api = FakeAPI()
    config = {**CONFIG, "deep_analysis": {**CONFIG["deep_analysis"], "max_cost_eur_per_prospect": 0.012}}
    log = seo_data.prefetch("riera-example", business(), {}, {}, client=client(api),
                            chooser=chooser("arquitecto ibiza", "arquitecto santa eulària"), config=config)
    assert log["calls"] == 2 and any("tope de gasto" in e for e in log["errors"])


def test_a_denied_endpoint_is_noted_and_the_rest_is_kept(prospects):
    log = seo_data.prefetch("riera-example", business(), {}, {}, client=client(FakeAPI(backlinks_denied=True)),
                            chooser=chooser("arquitecto ibiza"), config=CONFIG)
    assert any("backlinks-riera-example.json" in e and "40204" in e for e in log["errors"])
    assert "raw/seo/keyword-difficulty.json" in log["files"] and not any("backlinks" in f for f in log["files"])


def test_without_credentials_nothing_is_spent(prospects):
    pick = chooser("arquitecto ibiza")
    log = seo_data.prefetch("riera-example", business(), {}, {}, chooser=pick, config=CONFIG, env={})
    assert pick.seen == [] and log["calls"] == 0 and "Ajustes › DataForSEO" in log["errors"][0]
    assert not seo_data.already_fetched("riera-example")  # solo el registro: un reintento vuelve a probar


def test_if_the_model_fails_the_keywords_come_from_the_listing(prospects):
    def broken(prompt, schema, system):
        raise RuntimeError("Codex no respondió")

    log = seo_data.prefetch("riera-example", business(), {}, {}, client=client(FakeAPI()), chooser=broken,
                            config=CONFIG)
    assert [k["keyword"] for k in log["keywords"]] == ["arquitecto santa eulària des riu", "arquitecto ibiza"]
    assert log["keywords_by"].startswith("regla fija") and "Codex no respondió" in log["errors"][0]


def test_seo_phase_runs_once_and_can_be_switched_off(prospects, monkeypatch):
    runs = []
    monkeypatch.setattr(seo_data, "prefetch", lambda *a, **k: runs.append(a) or {"calls": 0, "cost_usd": 0,
                                                                                "files": [], "errors": []})
    monkeypatch.setattr(seo_data, "llm_chooser", lambda settings: None)
    monkeypatch.setattr(seo_data, "scoring", lambda: {"deep_analysis": {"prefetch_with_codex": False}})
    assert autopilot.seo_phase("riera-example", business(), {}, {}) is None and runs == []
    monkeypatch.setattr(seo_data, "scoring", lambda: CONFIG)
    autopilot.seo_phase("riera-example", business(), {}, {})
    folder = prospects / "riera-example" / "raw" / "seo"
    folder.mkdir(parents=True)
    (folder / "keyword-difficulty.json").write_text("{}", encoding="utf-8")
    assert autopilot.seo_phase("riera-example", business(), {}, {}) is None and len(runs) == 1


def test_codex_prompt_points_to_the_prefetched_data():
    text = autopilot.prompt("https://riera.example", None, {"lead": {"score": 90}}, provider="codex-cli")
    assert "raw/seo/" in text and "fetch_log.json" in text and "deep-analysis" in text
    assert "no hagas la fase 2" not in text
