import check_evidence


def _make(tmp_path, analysis):
    base = tmp_path / "foo-com"
    (base / "raw").mkdir(parents=True)
    (base / "derived" / "text").mkdir(parents=True)
    (base / "derived" / "text" / "home.txt").write_text("Dentista en Santa Eulària  desde 1998\n", "utf-8")
    (base / "analysis.md").write_text(analysis, "utf-8")
    return base


def test_valid_evidence(tmp_path):
    base = _make(tmp_path, '- Dentista local [V: derived/text/home.txt "dentista en santa eulària"]\n- Quizá crece [D]\n')
    r = check_evidence.check(base)
    assert r["problems"] == [] and r["counts"]["V"] == 1 and r["counts"]["D"] == 1


def test_missing_file_and_bad_quote(tmp_path):
    base = _make(tmp_path, '- A [V: raw/nope.html]\n- B [V: derived/text/home.txt "texto inexistente"]\n')
    r = check_evidence.check(base)
    assert len(r["problems"]) == 2


def test_path_escape_is_rejected(tmp_path):
    base = _make(tmp_path, "- A [V: ../../../etc/passwd]\n")
    r = check_evidence.check(base)
    assert r["problems"] and "sale de la carpeta" in r["problems"][0]


def test_untagged_claims_warn_but_do_not_fail(tmp_path):
    base = _make(tmp_path, "- Tiene 4.000 visitas al mes\n")
    r = check_evidence.check(base)
    assert r["problems"] == [] and len(r["untagged"]) == 1
