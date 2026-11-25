import pytest

import common


@pytest.mark.parametrize(
    "value, expected",
    [
        ("https://www.physiumibz.com/wp-admin/setup-config.php", "physiumibz-com"),
        ("physiumibz.com", "physiumibz-com"),
        ("http://127.0.0.1:8765", "127-0-0-1"),
        ("Clínica Dental Sol", "clinica-dental-sol"),
        ("  ", "prospecto"),
    ],
)
def test_slugify(value, expected):
    assert common.slugify(value) == expected


def test_normalize_url():
    assert common.normalize_url("ejemplo.com") == "https://ejemplo.com"
    assert common.normalize_url("http://a.com") == "http://a.com"


def test_pipeline_upsert_and_validation(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "PIPELINE", tmp_path / "index.csv")
    row = common.upsert_pipeline("foo-com", name="Foo", url="https://foo.com")
    assert row["status"] == "new" and row["created"]
    row = common.upsert_pipeline("foo-com", status="triaged", potential="medio", opportunity_score=42)
    assert row["status"] == "triaged" and row["opportunity_score"] == "42"
    assert len(common.read_pipeline()) == 1
    with pytest.raises(ValueError):
        common.upsert_pipeline("foo-com", status="inventado")
    with pytest.raises(ValueError):
        common.upsert_pipeline("foo-com", potential="altísimo")
    with pytest.raises(ValueError):
        common.upsert_pipeline("foo-com", created="2020-01-01")
