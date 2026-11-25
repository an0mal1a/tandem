from pathlib import Path

import score
import stack

FIX = Path(__file__).parent / "fixtures"

MODERN_HEADERS = {
    "final_url": "https://example.com/",
    "status": 200,
    "headers": {
        "server": "nginx",
        "x-powered-by": "PHP/8.2.10",
        "strict-transport-security": "max-age=31536000",
        "x-content-type-options": "nosniff",
        "referrer-policy": "strict-origin",
        "x-frame-options": "SAMEORIGIN",
    },
    "set_cookie": [],
    "redirects": [],
}
OLD_HEADERS = {
    "final_url": "http://example.com/",
    "status": 200,
    "headers": {"server": "Apache/2.2.15", "x-powered-by": "PHP/5.3.3"},
    "set_cookie": [],
    "redirects": [],
}
INSTALLER_HEADERS = {
    "final_url": "https://example.com/wp-admin/setup-config.php",
    "status": 200,
    "headers": {},
    "set_cookie": [],
    "redirects": [{"status": 302, "url": "https://example.com/"}],
}


def _analyze(name, headers):
    html = (FIX / name).read_text(encoding="utf-8")
    result = stack.analyze(html, headers)
    result["current_year"] = 2026
    return result


def _names(result):
    return {t["name"]: t for t in result["technologies"]}


def test_modern_site_detection():
    r = _analyze("modern_site.html", MODERN_HEADERS)
    techs = _names(r)
    assert techs["WordPress"]["version"] == "6.4.2"
    assert "Elementor" in techs and "Google Analytics 4" in techs and "OneTrust" in techs
    assert techs["PHP"]["version"] == "8.2.10" and "nginx" in techs
    s = r["signals"]
    assert s["https"] and s["viewport"] and s["h1_count"] == 1
    assert "Dentist" in s["schema_types"] and s["hreflang"] == ["en"]
    assert s["has_tel"] and s["has_form"] and s["has_privacy_link"] and s["copyright_year"] == 2026
    assert [f for f in r["security_findings"] if f["severity"] != "info"] == []


def test_modern_site_scores_low():
    r = _analyze("modern_site.html", MODERN_HEADERS)
    config = score.load_config()
    r["signals"]["sitemap"] = True
    result = score.score(r, config)
    assert result["technical_band"] == "bajo"
    assert result["opportunity_score"] < config["bands"]["medio_min"]
    assert not result["has_serious_security_finding"]


def test_old_site_scores_high_and_flags_findings():
    r = _analyze("old_site.html", OLD_HEADERS)
    techs = _names(r)
    assert techs["jQuery"]["version"] == "1.8.3"
    assert "Universal Analytics (obsoleto)" in techs
    ids = {f["id"] for f in r["security_findings"]}
    assert {"no_https", "server_version_exposed", "php_eol"} <= ids
    result = score.score(r, score.load_config())
    rules = {b["rule"] for b in result["breakdown"]}
    assert {"no_https", "not_responsive", "stale_copyright", "h1_issue", "old_jquery",
            "images_without_alt", "missing_meta_description"} <= rules
    assert result["technical_band"] == "alto"


def test_wp_installer_is_security_finding_not_sales_points():
    r = _analyze("wp_installer.html", INSTALLER_HEADERS)
    finding = next(f for f in r["security_findings"] if f["id"] == "wp_installer_exposed")
    assert finding["severity"] == "high"
    result = score.score(r, score.load_config())
    assert result["has_serious_security_finding"]
    assert all("installer" not in b["rule"] for b in result["breakdown"])


def test_tls_error_is_high_severity():
    headers = dict(MODERN_HEADERS, tls_error="SSLError: certificate has expired")
    html = (FIX / "modern_site.html").read_text(encoding="utf-8")
    r = stack.analyze(html, headers)
    assert any(f["id"] == "tls_invalid" and f["severity"] == "high" for f in r["security_findings"])
