import json
from pathlib import Path

import pytest
import yaml

import assess
import common
import firstscreen
import legacy
import test_stack_and_score as base_tests

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parent.parent

MODERN_CSS = """
:root { --brand: #ff4d2e; }
.grid { display: grid; gap: 1rem; }
h1 { font-size: clamp(2rem, 4vw, 3rem); }
@media (max-width: 700px) { .grid { display: block; } }
"""
OLD_CSS = "body { width: 980px; } .col { float: left; }" + " .x { float: right; }" * 16


def _legacy(name, headers, css=()):
    html = (FIX / name).read_text(encoding="utf-8")
    stack = base_tests._analyze(name, headers)
    return legacy.analyze([html], list(css), stack)


def test_old_site_is_legacy_in_design_and_tech():
    r = _legacy("old_site.html", base_tests.OLD_HEADERS)
    ids = {s["id"] for s in r["design_signals"]}
    assert {"no_doctype", "no_viewport", "stale_copyright"} <= ids
    assert r["estimated_era"].startswith("anterior a 2013")
    tech = {s["id"] for s in r["tech_signals"]}
    assert {"php_old", "jquery_old", "universal_analytics", "apache_22", "no_https"} <= tech
    assert r["design_hint"] == 3 and r["tech_hint"] == 3


def test_modern_site_is_not_flagged():
    r = _legacy("modern_site.html", base_tests.MODERN_HEADERS)
    assert r["design_signals"] == [] and r["tech_signals"] == []
    assert r["estimated_era"].startswith("reciente") and r["design_hint"] == 0 and r["tech_hint"] == 0


def test_css_decides_modernity():
    old = _legacy("modern_site.html", base_tests.MODERN_HEADERS, css=[OLD_CSS])
    ids = {s["id"] for s in old["design_signals"]}
    assert {"no_media_queries", "no_flex_grid", "float_layout", "fixed_width"} <= ids
    new = _legacy("modern_site.html", base_tests.MODERN_HEADERS, css=[MODERN_CSS])
    assert new["design_signals"] == []
    assert {"media_queries", "flex_grid", "modern_css"} <= {s["id"] for s in new["modern_signals"]}


def test_layout_tables_and_legacy_markup():
    html = ('<html><body bgcolor="#fff"><center><table width="980"><tr><td><table cellpadding="0">'
            '<tr><td><font size="2">Hola</font></td></tr></table></td></tr></table></center></body></html>')
    stack = {"signals": {"viewport": False, "word_count": 5}, "technologies": [], "current_year": 2026}
    r = legacy.analyze([html], [], stack)
    ids = {s["id"] for s in r["design_signals"]}
    assert {"layout_tables", "font_tags", "center_tag", "no_doctype"} <= ids


def test_wordpress_and_php_versions():
    stack = {"signals": {"https": True}, "current_year": 2026, "technologies": [
        {"name": "WordPress", "version": "4.9.8", "category": "cms", "evidence": ""},
        {"name": "PHP", "version": "7.2.1", "category": "server", "evidence": ""},
    ]}
    ids = {s["id"]: s["weight"] for s in legacy.tech_signals(stack, "", 2026)}
    assert ids["wordpress_old"] == "strong" and ids["php_old"] == "strong"
    stack["technologies"][0]["version"] = "6.4.2"
    stack["technologies"][1]["version"] = "8.2.0"
    assert legacy.tech_signals(stack, "", 2026) == []


def test_firstscreen_extracts_what_a_visitor_sees():
    old = firstscreen.analyze((FIX / "old_site.html").read_text(encoding="utf-8"), [], 2026)
    assert old["generic_h1"] is True and old["ctas"] == []
    new = firstscreen.analyze((FIX / "modern_site.html").read_text(encoding="utf-8"), [], 2026)
    assert new["h1_texts"] == ["Dentista en Santa Eulària"] and not new["generic_h1"]
    assert "ibiza" in new["place_in_title_h1_hero"]


def test_firstscreen_contact_and_trust():
    html = ('<html><head><title>X</title></head><body><header><a href="tel:+34971000000">Llámanos</a></header>'
            '<h1>Reformas en Ibiza</h1><a class="btn" href="/contacto">Pide presupuesto</a>'
            '<p>Escribe a info@reformas.es o a pepe@gmail.com. Calle Mar 3, 07800. Lunes a viernes 9:00-18:00. '
            'Opiniones de clientes. Desde 500 €.</p><a href="https://instagram.com/x">ig</a></body></html>')
    r = firstscreen.analyze(html, [], 2026)
    assert r["contact_in_header"] and r["contact"]["corporate_emails"] == ["info@reformas.es"]
    assert r["contact"]["personal_domain_emails_found"] == 1
    t = r["trust"]
    assert t["reviews_or_testimonials"] and t["address"] and t["opening_hours"] and t["prices_visible"]
    assert t["social_networks"] == ["instagram.com"]
    assert any(c["text"] == "Pide presupuesto" for c in r["ctas"])


# --------------------------------------------------------------------------- assess
@pytest.fixture
def prospect(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "PROSPECTS", tmp_path / "prospects")
    monkeypatch.setattr(common, "PIPELINE", tmp_path / "pipeline" / "index.csv")
    monkeypatch.setattr(common, "CONFIG", ROOT / "config")
    base = common.prospect_dir("hotel-mar")
    (base / "derived" / "text").mkdir(parents=True)
    (base / "raw" / "screens").mkdir(parents=True)
    (base / "raw" / "screens" / "desktop-fold.png").write_bytes(b"png")
    (base / "derived" / "text" / "home.txt").write_text("Bienvenidos al Hotel Mar", encoding="utf-8")
    common.save_meta("hotel-mar", {"slug": "hotel-mar"})
    return base


def _assessment(**overrides):
    dims = {d: {"score": 0, "evidence": []} for d in assess.load_config()["weights"]}
    dims["visual_design"] = {"score": 3, "evidence": ['[V: raw/screens/desktop-fold.png]']}
    data = {
        "business_summary": "Hotel pequeño.",
        "five_second_test": {"what_they_do": "partial", "for_whom": "no", "where": "no", "next_action": "no"},
        "dimensions": dims, "counter_signals": [],
        "top_reasons": [{"dimension": "visual_design", "pitch": "La web transmite menos calidad que vuestro servicio."}],
    }
    data.update(overrides)
    return data


def _problems(prospect, data, hints=None):
    return assess.validate(data, prospect, assess.load_config(), hints or {})


def test_valid_assessment_passes_and_scores(prospect):
    data = _assessment()
    assert _problems(prospect, data) == []
    r = assess.compute(data, assess.load_config())
    assert r["renewal_score"] == 18 and r["verdict"] == "nueva" and r["forced_by"] == ["visual_design>=3"]


def test_bands_without_force(prospect):
    cfg = assess.load_config()
    data = _assessment()
    data["dimensions"]["visual_design"]["score"] = 2
    data["dimensions"]["clarity"] = {"score": 2, "evidence": ["[D]"]}
    r = assess.compute(data, cfg)
    assert r["renewal_score"] == round((18 + 16) * 2 / 3) == 23 and r["verdict"] == "mantener"
    data["dimensions"]["mobile"] = {"score": 2, "evidence": ["[D]"]}
    data["dimensions"]["conversion"] = {"score": 2, "evidence": ["[D]"]}
    r = assess.compute(data, cfg)
    assert r["renewal_score"] == round((18 + 16 + 12 + 12) * 2 / 3) == 39 and r["verdict"] == "mejorar"


def test_weights_sum_to_100():
    assert sum(assess.load_config()["weights"].values()) == 100


def test_score_needs_evidence(prospect):
    data = _assessment()
    data["dimensions"]["visual_design"]["evidence"] = []
    assert any("sin evidencia" in p for p in _problems(prospect, data))
    data["dimensions"]["visual_design"]["evidence"] = ["[D]"]
    assert any("al menos una evidencia [V: ruta]" in p for p in _problems(prospect, data))


def test_evidence_paths_and_quotes_are_checked(prospect):
    data = _assessment()
    data["dimensions"]["visual_design"]["evidence"] = ['[V: raw/screens/no-existe.png]']
    assert any("no existe" in p for p in _problems(prospect, data))
    data["dimensions"]["visual_design"]["evidence"] = ['[V: derived/text/home.txt "frase inventada"]']
    assert any("no aparece" in p for p in _problems(prospect, data))
    data["dimensions"]["visual_design"]["evidence"] = ['[V: ../../../etc/passwd]']
    assert any("no existe" in p for p in _problems(prospect, data))
    data["dimensions"]["visual_design"]["evidence"] = ['[V: derived/text/home.txt "bienvenidos al hotel mar"]']
    assert _problems(prospect, data) == []


def test_hint_gap_requires_note(prospect):
    data = _assessment()
    hints = {"visual_design": {"hint": 0, "basis": "x"}}
    assert any("difiere de la pista" in p for p in _problems(prospect, data, hints))
    data["dimensions"]["visual_design"]["note"] = "En la captura se ve moderna pese a las señales."
    assert _problems(prospect, data, hints) == []


def test_security_is_not_a_commercial_reason(prospect):
    data = _assessment(top_reasons=[{"dimension": "visual_design", "pitch": "Tenéis una vulnerabilidad."}])
    assert any("seguridad" in p for p in _problems(prospect, data))


def test_structure_errors(prospect):
    data = _assessment()
    del data["dimensions"]["trust"]
    data["dimensions"]["visual_design"]["score"] = 5
    data["five_second_test"]["where"] = "maybe"
    del data["counter_signals"]
    problems = "\n".join(_problems(prospect, data))
    assert "falta la dimensión 'trust'" in problems and "entero de 0 a 3" in problems
    assert "five_second_test.where" in problems and "counter_signals" in problems


def test_clarity_from_five_second_test():
    t = {"what_they_do": "yes", "for_whom": "yes", "where": "yes", "next_action": "yes"}
    assert assess.clarity_from_test(t) == 0
    t["next_action"] = "no"
    assert assess.clarity_from_test(t) == 1
    assert assess.clarity_from_test({"what_they_do": "no", "for_whom": "no", "where": "no", "next_action": "partial"}) == 3
    assert assess.clarity_from_test({"what_they_do": "x"}) is None


def test_hints_from_render_and_signals(prospect):
    (prospect / "raw" / "render.json").write_text(json.dumps({
        "mobile": {"ok": True, "scaled_down_desktop_layout": True, "probe": {}},
        "desktop": {"ok": True, "requests": {"total_bytes": 7 * 1_048_576, "images_over_300kb": 4}, "vitals": {"lcp_ms": 5000}},
    }), encoding="utf-8")
    h = assess.hints(prospect)
    assert h["mobile"]["hint"] == 3 and h["performance"]["hint"] == 3
    assert h["visual_design"]["hint"] is None and h["clarity"]["hint"] is None


def test_assess_cli_writes_pipeline(prospect, capsys):
    (prospect / "derived" / "assessment.json").write_text(json.dumps(_assessment()), encoding="utf-8")
    assert assess.main(["hotel-mar"]) == 0
    row = common.read_pipeline()[0]
    assert row["renewal"] == "nueva" and row["renewal_score"] == "18"
    assert json.loads((prospect / "derived" / "renewal.json").read_text())["verdict"] == "nueva"
    assert common.load_meta("hotel-mar")["renewal"] == "nueva"


def test_pipeline_rejects_bad_renewal(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "PIPELINE", tmp_path / "index.csv")
    assert common.upsert_pipeline("a", renewal="mejorar")["renewal"] == "mejorar"
    with pytest.raises(ValueError):
        common.upsert_pipeline("a", renewal="quizá")


def test_scoring_yaml_force_rules_reference_known_dimensions():
    cfg = yaml.safe_load((ROOT / "config" / "scoring.yaml").read_text(encoding="utf-8"))["renewal"]
    for rule in cfg["force_nueva_if"]:
        assert rule["dimension"] in cfg["weights"]


# --------------------------------------------------------------------------- líneas de negocio e identidad
def test_usability_is_a_dimension():
    assert "usability" in assess.load_config()["weights"]


def test_business_lines_validation(prospect):
    data = _assessment(business_lines=[
        {"name": "Restaurante", "source": "web", "visible": "no", "evidence": ["[V: raw/screens/desktop-fold.png]"]}])
    assert _problems(prospect, data) == []
    data["business_lines"][0]["evidence"] = []
    assert any("sin evidencia" in p for p in _problems(prospect, data))
    data["business_lines"][0]["evidence"] = ["[D]"]
    assert any("al menos una evidencia [V: ruta]" in p for p in _problems(prospect, data))
    data["business_lines"][0].update(visible="quizá", evidence=[])
    assert any("visible debe ser" in p for p in _problems(prospect, data))
    data["business_lines"][0].update(visible="yes", source="otra")
    assert any("source debe ser" in p for p in _problems(prospect, data))


def test_google_lines_need_gbp_file(prospect):
    line = {"name": "Restaurante", "source": "google", "visible": "no", "evidence": ["[V: raw/screens/desktop-fold.png]"]}
    data = _assessment(business_lines=[line])
    assert any("raw/gbp.md" in p for p in _problems(prospect, data))
    (prospect / "raw" / "gbp.md").write_text("Categoría: Restaurante. Foto: Carta restaurante", encoding="utf-8")
    assert any("identity_check: obligatorio" in p for p in _problems(prospect, data))
    data["identity_check"] = {"web_says": "Eventos y talleres", "google_says": "Restaurante", "match": "partial",
                              "evidence": ['[V: raw/gbp.md "Carta restaurante"]']}
    assert _problems(prospect, data) == []
    data["identity_check"]["evidence"] = ['[V: raw/gbp.md "Menú del día"]']
    assert any("no aparece" in p for p in _problems(prospect, data))
    data["identity_check"].update(match="no", evidence=["[D]"])
    assert any("al menos una evidencia [V: ruta]" in p for p in _problems(prospect, data))


def test_identity_raises_clarity_hint(prospect):
    data = _assessment(
        business_lines=[{"name": "Restaurante", "source": "web", "visible": "no", "evidence": ["[V: raw/screens/desktop-fold.png]"]}])
    (prospect / "derived" / "assessment.json").write_text(json.dumps(data), encoding="utf-8")
    (prospect / "derived" / "first_screen.json").write_text(json.dumps({
        "no_h1": False, "generic_h1": False, "hero_words": 80, "ctas": [{"text": "Reservar"}], "nav_labels": ["A", "B"],
        "contact_in_header": True,
        "trust": {"reviews_or_testimonials": True, "about_or_team": True, "address": True, "opening_hours": True,
                  "social_networks": ["instagram.com"]},
        "content_flags": {"placeholder_text": False, "words_in_home": 400}, "freshness": {"latest_dated_year": 2026},
    }), encoding="utf-8")
    h = assess.hints(prospect, data)
    assert h["clarity"]["hint"] >= 2 and "Restaurante" in h["clarity"]["basis"]
    data["identity_check"] = {"match": "no"}
    assert assess._identity_floor(data)[0] == 2


def test_usability_hint_from_menu_and_first_screen(prospect):
    (prospect / "derived" / "first_screen.json").write_text(json.dumps({
        "no_h1": False, "generic_h1": False, "hero_words": 5, "ctas": [], "nav_labels": [str(i) for i in range(12)],
        "contact_in_header": False,
        "trust": {"reviews_or_testimonials": False, "about_or_team": False, "address": False, "opening_hours": False,
                  "social_networks": []},
        "content_flags": {"placeholder_text": False, "words_in_home": 400}, "freshness": {"latest_dated_year": None},
    }), encoding="utf-8")
    h = assess.hints(prospect)
    assert h["usability"]["hint"] == 3 and "12 entradas" in h["usability"]["basis"]
