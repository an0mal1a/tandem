import fetch


def test_pick_stylesheets_same_host_only():
    html = (
        '<link rel="stylesheet" href="/a.css"><link rel="stylesheet" href="https://cdn.otro.com/b.css">'
        '<link rel="icon" href="/x.ico"><link rel="stylesheet" href="https://www.ejemplo.com/c.css?v=2">'
        '<link rel="stylesheet" href="/a.css">'
    )
    got = fetch.pick_stylesheets(html, "https://ejemplo.com/", 5)
    assert got == ["https://ejemplo.com/a.css", "https://www.ejemplo.com/c.css?v=2"]
    assert fetch.pick_stylesheets(html, "https://ejemplo.com/", 1) == ["https://ejemplo.com/a.css"]
