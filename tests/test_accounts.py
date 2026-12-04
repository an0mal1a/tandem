"""Cuentas: entrar, registrarse, aislamiento entre cuentas, claves cifradas y límites de las cuentas
que no son la principal."""
import sqlite3
from dataclasses import asdict

import pytest
from cryptography.fernet import Fernet

import accounts as accounts_module
import review_web
from accounts import AccountError, Accounts
from discovery import Business, from_listing, load_settings, zone_area
from review_queue import ReviewQueue
from site_review import Review
from test_crm import OUTREACH, Outbox
from web_helpers import PASSWORD, account_for, signed_in, token_of


def add_lead(queue: ReviewQueue, name: str = "Sa Punta") -> str:
    business = Business(name, "Eivissa", "restauracion", source="dataforseo", source_id=name.lower(),
                        url="https://sapunta.es", category="Restaurante", reviews=40)
    queue.add([business])
    review = asdict(Review("redesign", "media", "Web vieja.", ["La carta es un PDF."], 70))
    review.update(website="https://sapunta.es", lead={"score": 70, "band": "warm", "parts": [], "notes": []})
    queue.assess(business.key, review)
    return business.key


@pytest.fixture
def app_and_queue(tmp_path, monkeypatch):
    for name in list(accounts_module.SECRETS.values()) + ["TANDEM_DATA_KEY", "TANDEM_REGISTRO"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(review_web, "public_host", lambda host: True)
    queue = ReviewQueue(tmp_path / "review")
    spawned = []
    app = review_web.create_app(queue, load_settings(), transport=Outbox(), outreach=OUTREACH,
                                spawner=spawned.append)
    app.config["spawned"] = spawned
    return app, queue


def user(app, email="ana@estudio.es", name="Ana Prueba"):
    return account_for(app, email=email, name=name, owner=False)


# --- entrar, salir y crear la cuenta principal -----------------------------------------

def test_everything_but_login_needs_a_session(app_and_queue):
    app, _ = app_and_queue
    client = app.test_client()
    assert client.get("/healthz").data == b"ok"
    assert client.get("/review-static/crm.css").status_code == 200
    away = client.get("/prospectos?todo=1")
    assert away.status_code == 302 and "/entrar?next=" in away.headers["Location"]
    assert client.post("/lotes/lanzar", data={"tipo": "lote"}).headers["Location"].endswith("/entrar")
    assert client.get("/admin").status_code == 302


def test_setup_link_creates_the_owner_once(app_and_queue):
    app, _ = app_and_queue
    secret = app.config["SETUP_TOKEN"]
    assert secret
    client = app.test_client()
    assert client.get("/configurar?clave=otra").status_code == 404
    assert client.get(f"/configurar?clave={secret}").status_code == 200
    form = {"token": token_of(client), "clave": secret, "name": "Pablo", "email": "pablo@impablo.dev",
            "password": PASSWORD, "repite": PASSWORD}
    response = client.post("/configurar", data=form)
    assert response.status_code == 303
    owner = app.extensions["tandem_accounts"].owner()
    assert owner.email == "pablo@impablo.dev" and owner.admin
    assert client.get("/").status_code == 200
    assert app.test_client().get(f"/configurar?clave={secret}").status_code == 404


def test_login_logout_and_csrf(app_and_queue):
    app, _ = app_and_queue
    account_for(app)
    client = app.test_client()
    page = client.get("/entrar")
    assert page.status_code == 200 and b"Entrar" in page.data
    assert client.post("/entrar", data={"email": "pablo@impablo.dev", "password": PASSWORD}).status_code == 403
    bad = client.post("/entrar", data={"token": token_of(client), "email": "pablo@impablo.dev", "password": "no"})
    assert bad.status_code == 400 and "Email o contraseña incorrectos".encode() in bad.data
    good = client.post("/entrar", data={"token": token_of(client), "email": "PABLO@impablo.dev ",
                                        "password": PASSWORD, "next": "//evil.example/x"})
    assert good.status_code == 303 and good.headers["Location"] == "/"
    assert client.get("/").status_code == 200
    assert client.post("/salir", data={"token": token_of(client)}).status_code == 303
    assert client.get("/").status_code == 302


def test_login_is_rate_limited(app_and_queue):
    app, _ = app_and_queue
    account_for(app)
    client = app.test_client()
    client.get("/entrar")
    for _ in range(accounts_module.LOGIN_LIMIT):
        client.post("/entrar", data={"token": token_of(client), "email": "pablo@impablo.dev", "password": "mala"})
    blocked = client.post("/entrar", data={"token": token_of(client), "email": "pablo@impablo.dev",
                                           "password": PASSWORD})
    assert blocked.status_code == 429


def test_register_needs_an_owner_and_the_terms(app_and_queue):
    app, _ = app_and_queue
    client = app.test_client()
    assert "registro está cerrado".encode() in client.get("/registro").data
    account_for(app)
    form = {"token": token_of(client), "name": "Ana Prueba", "email": "ana@estudio.es", "password": PASSWORD,
            "repite": PASSWORD}
    refused = client.post("/registro", data=form)
    assert refused.status_code == 400 and "aceptar".encode() in refused.data
    created = client.post("/registro", data={**form, "acepto": "1"})
    assert created.status_code == 303 and created.headers["Location"].endswith("/ajustes/claves")
    accounts = app.extensions["tandem_accounts"]
    ana = accounts.by_email("ana@estudio.es")
    assert ana and not ana.owner and not ana.admin
    place = accounts.workspace(ana)
    assert "Ana Prueba" in place.outreach.read_text(encoding="utf-8")
    assert place.search.exists() and place.profile.exists()
    assert accounts.by_email("ANA@estudio.es").id == ana.id
    with pytest.raises(AccountError, match="Ya hay una cuenta"):
        accounts.create("ana@estudio.es", "Otra", PASSWORD)


# --- aislamiento ---------------------------------------------------------------------

def test_accounts_only_see_their_own_leads(app_and_queue):
    app, queue = app_and_queue
    owner_lead = add_lead(queue, "Can Xumeu")
    ana = user(app)
    own_queue = ReviewQueue(app.extensions["tandem_accounts"].workspace(ana).root)
    ana_lead = add_lead(own_queue, "Estudio Ana")
    owner_client, ana_client = signed_in(app), signed_in(app, ana)
    assert b"Can Xumeu" in owner_client.get("/prospectos?todo=1").data
    assert b"Estudio Ana" not in owner_client.get("/prospectos?todo=1").data
    page = ana_client.get("/prospectos?todo=1").data
    assert b"Estudio Ana" in page and b"Can Xumeu" not in page
    assert ana_client.get(f"/lead/{owner_lead}").status_code == 404
    assert owner_client.get(f"/lead/{ana_lead}").status_code == 404
    assert ana_client.get(f"/lead/{ana_lead}").status_code == 200


def test_non_owner_has_no_full_analysis_and_needs_its_own_keys(app_and_queue):
    app, _ = app_and_queue
    ana = user(app)
    accounts = app.extensions["tandem_accounts"]
    lead = add_lead(ReviewQueue(accounts.workspace(ana).root))
    client = signed_in(app, ana)
    token = token_of(client)
    spawned = app.config["spawned"]
    page = client.post(f"/lead/{lead}/analizar", data={"token": token}, follow_redirects=True).data.decode()
    assert "solo está en la cuenta principal" in page and spawned == []
    page = client.post("/lotes/lanzar", data={"token": token, "tipo": "lote"}, follow_redirects=True).data.decode()
    assert "DataForSEO" in page and spawned == []
    page = client.post(f"/lead/{lead}/revisar", data={"token": token}, follow_redirects=True).data.decode()
    assert "clave de Anthropic u OpenAI" in page and spawned == []
    lotes = client.get("/lotes").data.decode()
    assert "Ver la cola" not in lotes and "Análisis completo de lo aprobado" not in lotes


def test_non_owner_processes_never_queue_analyses(app_and_queue):
    app, _ = app_and_queue
    ana = user(app)
    accounts = app.extensions["tandem_accounts"]
    lead = add_lead(ReviewQueue(accounts.workspace(ana).root))
    accounts.set_secrets(ana.id, {"dataforseo_user": "ana@estudio.es", "dataforseo_password": "dfs-secreto",
                                  "anthropic_key": "sk-ant-ana-1234567890"})
    search = accounts.workspace(ana).search
    search.write_text(search.read_text(encoding="utf-8").replace("zones: {}", "zones:\n  valencia: 39.47,-0.38,10"),
                      encoding="utf-8")
    client = signed_in(app, ana)
    client.post("/lotes/lanzar", data={"token": token_of(client), "tipo": "lote"})
    client.post(f"/lead/{lead}/revisar", data={"token": token_of(client)})
    spawned = app.config["spawned"]
    assert spawned[0][0] == "run" and "--no-analyze" in spawned[0]
    assert spawned[1][0] == "review" and "--no-enqueue" in spawned[1]


def test_non_owner_cannot_choose_the_owners_cli(app_and_queue):
    app, _ = app_and_queue
    client = signed_in(app, user(app))
    page = client.get("/ajustes/lotes").data.decode()
    assert "Análisis completo" not in page and "claude-cli/haiku" not in page
    form = {"token": token_of(client), "rev_model": "claude-cli/haiku"}
    refused = client.post("/ajustes/lotes", data=form)
    assert refused.status_code == 400 and "Aquí no se puede usar claude-cli" in refused.data.decode()


# --- claves y correo -----------------------------------------------------------------

def test_keys_are_encrypted_masked_and_kept(app_and_queue):
    app, _ = app_and_queue
    ana = user(app)
    client = signed_in(app, ana)
    form = {"token": token_of(client), "anthropic_key": "sk-ant-secreto-abcd1234", "mail_from": "Ana <ana@estudio.es>",
            "smtp_host": "smtp.estudio.es", "smtp_security": "ssl", "smtp_password": "clave-smtp-9876"}
    assert client.post("/ajustes/claves", data=form).status_code == 303
    accounts = app.extensions["tandem_accounts"]
    assert accounts.secrets(ana.id)["anthropic_key"] == "sk-ant-secreto-abcd1234"
    with sqlite3.connect(accounts.root / "cuentas.sqlite3") as conn:
        raw = b"".join(bytes(row[0]) for row in conn.execute("SELECT value FROM secrets"))
    assert b"secreto" not in raw and b"clave-smtp" not in raw
    page = client.get("/ajustes/claves").data.decode()
    assert "sk-ant-secreto" not in page and "1234" in page and "clave-smtp" not in page
    assert "ana@estudio.es" in client.get("/").data.decode()  # el correo ya está listo para enviar
    # Vacío deja la clave; «Quitar» la borra.
    client.post("/ajustes/claves", data={**form, "anthropic_key": "", "smtp_password": ""})
    assert accounts.secrets(ana.id)["smtp_password"] == "clave-smtp-9876"
    client.post("/ajustes/claves", data={**form, "anthropic_key": "", "quitar_anthropic_key": "1"})
    assert "anthropic_key" not in accounts.secrets(ana.id)


def test_mail_servers_must_be_public_hostnames(monkeypatch):
    monkeypatch.setattr(review_web, "public_host", lambda host: host == "smtp.estudio.es")
    _, errors = review_web.check_keys({"smtp_host": "127.0.0.1", "mail_from": "ana@estudio.es"}, {})
    assert "smtp_host" in errors
    _, errors = review_web.check_keys({"smtp_host": "smtp.estudio.es", "mail_from": "ana@estudio.es",
                                       "smtp_port": "6379"}, {})
    assert "smtp_port" in errors
    values, errors = review_web.check_keys({"smtp_host": "SMTP.estudio.es.", "mail_from": "Ana <ana@estudio.es>"}, {})
    assert not errors and values["smtp_host"] == "smtp.estudio.es" and values["smtp_security"] == "ssl"


def test_account_processes_never_get_the_owners_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave-del-dueño")
    monkeypatch.setenv("DATAFORSEO_PASSWORD", "dfs-del-dueño")
    monkeypatch.setenv("PROSPECTING_SMTP_PASSWORD", "smtp-del-dueño")
    monkeypatch.setenv("PROSPECTING_WRITER_MODEL", "opus")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sesion-del-dueño")
    monkeypatch.delenv("TANDEM_DATA_KEY", raising=False)
    accounts = Accounts(tmp_path / "cuentas", owner_data=tmp_path / "review")
    accounts.create("pablo@impablo.dev", "Pablo", PASSWORD, owner=True)
    ana = accounts.create("ana@estudio.es", "Ana Prueba", PASSWORD)
    accounts.set_secrets(ana.id, {"openai_key": "sk-de-ana"})
    env = accounts.process_env(ana)
    assert "ANTHROPIC_API_KEY" not in env and "DATAFORSEO_PASSWORD" not in env
    assert "PROSPECTING_SMTP_PASSWORD" not in env and "PROSPECTING_WRITER_MODEL" not in env
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in env
    assert env["OPENAI_API_KEY"] == "sk-de-ana" and env["TANDEM_ALLOW_CLI"] == "0"
    assert env["TANDEM_CONFIG_DIR"] == str(accounts.workspace(ana).config_dir)
    assert accounts.process_env(accounts.owner())["ANTHROPIC_API_KEY"] == "clave-del-dueño"
    # Con otra clave de datos lo guardado no se puede leer (y no rompe nada); una clave mal escrita, no arranca.
    monkeypatch.setenv("TANDEM_DATA_KEY", Fernet.generate_key().decode())
    assert Accounts(tmp_path / "cuentas").secrets(ana.id) == {}
    monkeypatch.setenv("TANDEM_DATA_KEY", "no-es-una-clave")
    with pytest.raises(RuntimeError, match="TANDEM_DATA_KEY"):
        Accounts(tmp_path / "cuentas")


# --- administración ------------------------------------------------------------------

def test_admin_can_disable_and_the_session_ends(app_and_queue):
    app, _ = app_and_queue
    ana = user(app)
    ana_client = signed_in(app, ana)
    assert ana_client.get("/").status_code == 200
    assert ana_client.get("/admin").status_code == 404
    owner_client = signed_in(app)
    page = owner_client.get("/admin").data.decode()
    assert "Ana Prueba" in page and "ana@estudio.es" in page
    owner = app.extensions["tandem_accounts"].owner()
    assert owner_client.post(f"/admin/{owner.id}", data={"token": token_of(owner_client), "accion": "desactivar"},
                             follow_redirects=True).status_code == 200
    assert app.extensions["tandem_accounts"].owner().active
    owner_client.post(f"/admin/{ana.id}", data={"token": token_of(owner_client), "accion": "desactivar"})
    assert ana_client.get("/").status_code == 302
    login = app.test_client()
    login.get("/entrar")
    refused = login.post("/entrar", data={"token": token_of(login), "email": "ana@estudio.es", "password": PASSWORD})
    assert "desactivada".encode() in refused.data


def test_password_change_closes_other_sessions(app_and_queue):
    app, _ = app_and_queue
    ana = user(app)
    here, elsewhere = signed_in(app, ana), signed_in(app, ana)
    new = "otra-contraseña-larga"
    response = here.post("/ajustes/cuenta", data={"token": token_of(here), "accion": "clave", "actual": PASSWORD,
                                                  "nueva": new, "repite": new})
    assert response.status_code == 303
    assert here.get("/").status_code == 200
    assert elsewhere.get("/").status_code == 302


# --- zonas de búsqueda de cualquier sitio ---------------------------------------------

def test_listings_outside_the_zone_or_excluded_are_dropped():
    area = zone_area("39.47,-0.38,10")  # Valencia
    near = {"title": "Clínica Ruzafa", "address": "Calle Sueca 1, Valencia", "latitude": 39.46, "longitude": -0.37}
    far = {"title": "Clínica Madrid", "address": "Gran Vía 1, Madrid", "latitude": 40.42, "longitude": -3.70}
    assert from_listing(near, "Valencia", "salud", area) is not None
    assert from_listing(far, "Valencia", "salud", area) is None
    assert from_listing(near, "Valencia", "salud", area, exclude=("ruzafa", "sueca")) is None
    assert from_listing(far, "Valencia", "salud") is not None  # sin zona no se filtra por distancia
