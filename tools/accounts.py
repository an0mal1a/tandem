"""Cuentas de la bandeja: registro, entrada, claves cifradas, opciones de la instalación y el espacio
de datos de cada una.

    pipeline/cuentas/
        cuentas.sqlite3   cuentas, claves (cifradas), opciones de la instalación e intentos de entrada
        .clave-datos      clave de cifrado si no se define TANDEM_DATA_KEY. Sin ella las claves
                          guardadas no se pueden leer: va en el mismo volumen que los datos
        .clave-sesion     firma las sesiones de la bandeja (así un reinicio no cierra ninguna)
        <id>/             espacio de cada cuenta: queue.sqlite3, captures/ y config/
                          (busqueda.yaml, outreach.yaml y profile.md, copiados de config/cuenta/)

Todo se configura en la bandeja. Cada cuenta, también la principal, pone en Ajustes sus claves de
DataForSEO, Anthropic u OpenAI y su correo, que se guardan cifrados (`set_secrets`). La bandeja se
los pasa a los procesos que lanza con los nombres de variable que leen discovery, llm y mailer (`env`,
`process_env`). Del entorno del servidor no se lee ninguna clave: lo que hubiera de antes (el .env) se
importa una sola vez a la cuenta principal (`import_env`) y desde entonces se ignora.

La cuenta principal (`owner`) usa pipeline/review/ y config/, tiene el análisis completo y siempre puede
usar claude-cli y codex-cli (su sesión de Claude Code o Codex). Se crea con el enlace de configuración
que la bandeja escribe en el registro al arrancar o con `prospecting_bot.py cuentas principal <email>`.

Las demás cuentas se registran solas y no ven nada de otra cuenta: cada una tiene su base de datos y sus
archivos. Solo usan claude-cli y codex-cli si la principal se lo permite en Cuentas (`set_cli`), porque
es gastar de su suscripción. Las opciones de toda la instalación (registro abierto o cerrado, tareas a la
vez) también se cambian en Cuentas (`option`).
"""
from __future__ import annotations

import os
import re
import secrets
import shutil
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from werkzeug.security import check_password_hash, generate_password_hash

import common
import mailer

EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}\Z")
MIN_PASSWORD = 10
TEMPLATES = common.CONFIG / "cuenta"
# El correo de un buzón y la variable que sustituye cada campo. El buzón 2 lleva _2 en los dos
# (smtp_host_2 → PROSPECTING_SMTP_HOST_2), y así hasta mailer.MAX_MAILBOXES.
MAILBOX_SECRETS = {
    "mail_from": "PROSPECTING_MAIL_FROM",
    "smtp_host": "PROSPECTING_SMTP_HOST",
    "smtp_port": "PROSPECTING_SMTP_PORT",
    "smtp_security": "PROSPECTING_SMTP_SECURITY",
    "smtp_user": "PROSPECTING_SMTP_USER",
    "smtp_password": "PROSPECTING_SMTP_PASSWORD",
    "imap_host": "PROSPECTING_IMAP_HOST",
    "imap_port": "PROSPECTING_IMAP_PORT",
    "imap_user": "PROSPECTING_IMAP_USER",
    "imap_password": "PROSPECTING_IMAP_PASSWORD",
    "imap_folder": "PROSPECTING_IMAP_FOLDER",
    "imap_sent_folder": "PROSPECTING_IMAP_SENT_FOLDER",
}
# Claves de cada cuenta y la variable que sustituyen (la que leen discovery, llm y mailer).
SECRETS = {
    "dataforseo_user": "DATAFORSEO_USERNAME",
    "dataforseo_password": "DATAFORSEO_PASSWORD",
    "anthropic_key": "ANTHROPIC_API_KEY",
    "openai_key": "OPENAI_API_KEY",
    "claude_token": "CLAUDE_CODE_OAUTH_TOKEN",
    **MAILBOX_SECRETS,
    "test_to": "PROSPECTING_MAIL_TEST_TO",
    **{f"{name}{mailer.suffix(n)}": f"{variable}{mailer.suffix(n)}"
       for n in range(2, mailer.MAX_MAILBOXES + 1) for name, variable in MAILBOX_SECRETS.items()},
}
# Las que nunca se vuelven a enseñar enteras (solo los cuatro últimos caracteres).
HIDDEN = frozenset({"dataforseo_password", "anthropic_key", "openai_key", "claude_token"}
                   | {f"{name}{mailer.suffix(n)}" for n in range(1, mailer.MAX_MAILBOXES + 1)
                      for name in ("smtp_password", "imap_password")})
# Solo las pone la cuenta principal: el token de su suscripción de Claude Code (para claude-cli en el
# servidor, `claude setup-token`). Las cuentas a las que permite claude-cli lo usan sin verlo.
OWNER_SECRETS = frozenset({"claude_token"})
# Lo que nunca pasa del entorno del servidor a un proceso de una cuenta: claves y correo (cada cuenta usa
# las suyas, de Ajustes), los modelos que antes se fijaban por entorno y lo que la bandeja pone a cada
# proceso (si puede usar las CLI, su carpeta de configuración, su tarea y su cuenta).
CREDENTIAL_ENV = re.compile(
    r"(ANTHROPIC_API_KEY|OPENAI_API_KEY|CLAUDE_CODE_OAUTH_TOKEN|DATAFORSEO_\w+|PROSPECTING_(SMTP|IMAP|MAIL)_\w+"
    r"|PROSPECTING_(REVIEWER|ANALYSIS|WRITER|VISION)_\w+"
    r"|TANDEM_(ALLOW_CLI|DATA_KEY|SECRET_KEY|CUENTA|CONFIG_DIR|TASK_ID|REGISTRO|MAX_TASKS))\Z")
# Las demás cuentas tampoco reciben nada del servidor que empiece por TANDEM_.
PRIVATE_ENV = re.compile(CREDENTIAL_ENV.pattern[:-3] + r"|TANDEM_\w+)\Z")
# Variable con la que un proceso lanzado por la bandeja sabe que ya lleva las claves de su cuenta.
ACCOUNT_ENV = "TANDEM_CUENTA"
# Opciones de toda la instalación (Cuentas) y su valor por defecto.
OPTIONS = {"registro": "abierto", "tareas": "2"}
# Variables con las que antes se elegían: se importan una vez (import_env) y ya no se leen.
OPTION_ENV = {"registro": "TANDEM_REGISTRO", "tareas": "TANDEM_MAX_TASKS"}
MAX_TASKS = 10  # tope de «tareas a la vez» que se puede poner
# Intentos de entrada y registros permitidos antes de pedir que se espere.
LOGIN_LIMIT, LOGIN_WINDOW = 8, 15 * 60
SIGNUP_LIMIT, SIGNUP_WINDOW = 5, 60 * 60
# Un hash cualquiera: con un email que no existe se comprueba igual, para no delatarlo por el tiempo.
_DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(16))

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL,
    password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', status TEXT NOT NULL DEFAULT 'active',
    owner INTEGER NOT NULL DEFAULT 0, session_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL, last_login_at TEXT, accepted_terms_at TEXT, cli INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS accounts_owner ON accounts(owner) WHERE owner = 1;
CREATE TABLE IF NOT EXISTS secrets (
    account_id TEXT NOT NULL REFERENCES accounts(id), name TEXT NOT NULL, value BLOB NOT NULL,
    updated_at TEXT NOT NULL, PRIMARY KEY (account_id, name)
);
CREATE TABLE IF NOT EXISTS attempts (key TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS attempts_key ON attempts(key, at);
CREATE TABLE IF NOT EXISTS options (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class AccountError(ValueError):
    """Un dato no vale (el mensaje se enseña tal cual en el formulario)."""


class Throttled(AccountError):
    pass


@dataclass(frozen=True)
class Account:
    id: str
    email: str
    name: str
    role: str
    status: str
    owner: bool
    session_version: int
    created_at: str
    last_login_at: str | None
    cli: bool = False   # la cuenta principal le deja usar claude-cli y codex-cli

    @property
    def admin(self) -> bool:
        return self.role == "admin"

    @property
    def cli_access(self) -> bool:
        """Si puede usar claude-cli y codex-cli: la principal siempre; las demás, si se lo permite."""
        return self.owner or self.cli

    @property
    def active(self) -> bool:
        return self.status == "active"


@dataclass(frozen=True)
class Workspace:
    """Dónde guarda sus datos y su configuración una cuenta."""
    root: Path          # queue.sqlite3, captures/, registros...
    search: Path        # zonas, sectores, lotes y revisor (config/ibiza.yaml en la cuenta principal)
    outreach: Path      # envío, firma y objetivos
    profile: Path       # quién es y qué vende (lo leen «Redactar con IA» y «Sugerir respuesta»)
    config_dir: Path | None = None  # TANDEM_CONFIG_DIR de sus procesos (None: config/ del repo)


def check_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise AccountError("Ese email no parece válido.")
    return email


def check_name(raw: str) -> str:
    name = " ".join((raw or "").split())
    if not 2 <= len(name) <= 80:
        raise AccountError("Pon tu nombre (de 2 a 80 caracteres).")
    return name


def check_password(password: str, email: str = "") -> str:
    if len(password or "") < MIN_PASSWORD:
        raise AccountError(f"La contraseña necesita al menos {MIN_PASSWORD} caracteres.")
    if len(password) > 200:
        raise AccountError("La contraseña no puede pasar de 200 caracteres.")
    if len(set(password)) < 4 or (email and password.lower() in email.lower()):
        raise AccountError("Esa contraseña es demasiado fácil de adivinar.")
    return password


def masked(value: str) -> str:
    return "••••" + value[-4:] if len(value) > 8 else "••••"


class Accounts:
    def __init__(self, root: Path, owner_data: Path | None = None, owner_search: Path | None = None):
        """`root` es pipeline/cuentas/. `owner_data` y `owner_search` son los datos y la configuración de
        la cuenta principal (por defecto pipeline/review/ y config/ibiza.yaml)."""
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.owner_data = Path(owner_data or common.ROOT / "pipeline" / "review").resolve()
        self.owner_search = Path(owner_search or common.CONFIG / "ibiza.yaml")
        self._fernet = Fernet(self._data_key())
        with closing(self.connect()) as conn, conn:
            conn.executescript(SCHEMA)
            if "cli" not in {row[1] for row in conn.execute("PRAGMA table_info(accounts)")}:
                conn.execute("ALTER TABLE accounts ADD COLUMN cli INTEGER NOT NULL DEFAULT 0")

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.root / "cuentas.sqlite3", timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _data_key(self) -> bytes:
        """TANDEM_DATA_KEY o, si no está, una clave propia guardada junto a las cuentas (solo la lee el
        usuario que corre la bandeja)."""
        given = os.environ.get("TANDEM_DATA_KEY", "").strip()
        if given:
            try:
                Fernet(given.encode())
            except ValueError as exc:
                raise RuntimeError("TANDEM_DATA_KEY no es una clave válida. Genera una con "
                                   "`prospecting_bot.py cuentas clave`.") from exc
            return given.encode()
        return self._key_file(".clave-datos", Fernet.generate_key)

    def session_key(self) -> bytes:
        """La clave que firma las sesiones de la bandeja. Se guarda junto a las cuentas: un reinicio no
        cierra ninguna sesión."""
        return self._key_file(".clave-sesion", lambda: secrets.token_urlsafe(48).encode())

    def _key_file(self, name: str, make) -> bytes:
        """Una clave guardada en un archivo de la carpeta de cuentas (solo la lee el usuario que corre la
        bandeja), creándola la primera vez."""
        path = self.root / name
        if not path.exists():
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:  # otro proceso la acaba de crear
                pass
            else:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(make())
        return path.read_bytes().strip()

    # --- cuentas ----------------------------------------------------------------------

    @staticmethod
    def _account(row: sqlite3.Row | None) -> Account | None:
        if row is None:
            return None
        return Account(row["id"], row["email"], row["name"], row["role"], row["status"], bool(row["owner"]),
                       row["session_version"], row["created_at"], row["last_login_at"], bool(row["cli"]))

    def get(self, account_id: str) -> Account | None:
        with closing(self.connect()) as conn:
            return self._account(conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone())

    def by_email(self, email: str) -> Account | None:
        with closing(self.connect()) as conn:
            return self._account(conn.execute("SELECT * FROM accounts WHERE email = ?",
                                              ((email or "").strip().lower(),)).fetchone())

    def owner(self) -> Account | None:
        with closing(self.connect()) as conn:
            return self._account(conn.execute("SELECT * FROM accounts WHERE owner = 1").fetchone())

    def all(self) -> list[Account]:
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT * FROM accounts ORDER BY owner DESC, created_at").fetchall()
        return [self._account(row) for row in rows]

    def create(self, email: str, name: str, password: str, owner: bool = False, accepted_terms: bool = False) -> Account:
        email, name = check_email(email), check_name(name)
        check_password(password, email)
        account_id = secrets.token_hex(8)
        now = common.now_iso()
        try:
            with closing(self.connect()) as conn, conn:
                if owner and conn.execute("SELECT 1 FROM accounts WHERE owner = 1").fetchone():
                    raise AccountError("Ya existe la cuenta principal.")
                conn.execute("""INSERT INTO accounts(id, email, name, password_hash, role, owner, created_at,
                                                     accepted_terms_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                             (account_id, email, name, generate_password_hash(password), "admin" if owner else "user",
                              int(owner), now, now if accepted_terms else None))
        except sqlite3.IntegrityError as exc:
            raise AccountError("Ya hay una cuenta con ese email.") from exc
        account = self.get(account_id)
        if not owner:
            try:
                self._prepare(account)
            except Exception:
                with closing(self.connect()) as conn, conn:
                    conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
                shutil.rmtree(self.root / account_id, ignore_errors=True)
                raise
        return account

    def _prepare(self, account: Account) -> None:
        """Carpeta de la cuenta con su configuración inicial (config/cuenta/), firmada con su nombre."""
        import settings_store

        space = self.workspace(account)
        space.config_dir.mkdir(parents=True, exist_ok=True)
        for source, target in (("busqueda.yaml", space.search), ("outreach.yaml", space.outreach),
                               ("profile.md", space.profile)):
            if not target.exists():
                shutil.copyfile(TEMPLATES / source, target)
        store = settings_store.Store(space.search, space.outreach)
        doc = store.load("outreach")
        settings_store.set_value(doc, ("sender", "name"), account.name)
        settings_store.set_value(doc, ("sender", "signature"), account.name)
        settings_store.set_value(doc, ("sender", "short_signature"), account.name.split(" ")[0])
        store.save("outreach", doc)

    def authenticate(self, email: str, password: str, ip: str = "") -> Account:
        """La cuenta si el email y la contraseña coinciden y está activa. Lanza AccountError si no."""
        email = (email or "").strip().lower()
        keys = [f"login-ip:{ip}", f"login-email:{email}"]
        self.check_rate(keys, LOGIN_LIMIT, LOGIN_WINDOW)
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
        ok = check_password_hash(row["password_hash"] if row else _DUMMY_HASH, password or "")
        if not (row and ok):
            self.attempt(keys)
            raise AccountError("Email o contraseña incorrectos.")
        if row["status"] != "active":
            raise AccountError("Esta cuenta está desactivada. Escribe a quien administra Tándem.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE accounts SET last_login_at = ? WHERE id = ?", (common.now_iso(), row["id"]))
            conn.execute("DELETE FROM attempts WHERE key = ?", (f"login-email:{email}",))
        return self.get(row["id"])

    def update(self, account_id: str, name: str, email: str) -> Account:
        name, email = check_name(name), check_email(email)
        try:
            with closing(self.connect()) as conn, conn:
                conn.execute("UPDATE accounts SET name = ?, email = ? WHERE id = ?", (name, email, account_id))
        except sqlite3.IntegrityError as exc:
            raise AccountError("Ya hay una cuenta con ese email.") from exc
        return self.get(account_id)

    def change_password(self, account_id: str, current: str, new: str) -> Account:
        """Cambia la contraseña y cierra las demás sesiones abiertas de la cuenta."""
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None or not check_password_hash(row["password_hash"], current or ""):
            raise AccountError("La contraseña actual no es esa.")
        check_password(new, row["email"])
        return self.set_password(account_id, new)

    def set_password(self, account_id: str, new: str) -> Account:
        account = self.get(account_id)
        if account is None:
            raise AccountError("Esa cuenta no existe.")
        check_password(new, account.email)
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE accounts SET password_hash = ?, session_version = session_version + 1 WHERE id = ?",
                         (generate_password_hash(new), account_id))
        return self.get(account_id)

    def set_status(self, account_id: str, active: bool) -> None:
        account = self.get(account_id)
        if account is None or account.owner:
            raise AccountError("La cuenta principal no se puede desactivar.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE accounts SET status = ?, session_version = session_version + 1 WHERE id = ?",
                         ("active" if active else "disabled", account_id))

    def set_role(self, account_id: str, admin: bool) -> None:
        account = self.get(account_id)
        if account is None or account.owner:
            raise AccountError("La cuenta principal siempre administra.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE accounts SET role = ? WHERE id = ?", ("admin" if admin else "user", account_id))

    def set_cli(self, account_id: str, allowed: bool) -> None:
        """Deja (o no) que una cuenta use claude-cli y codex-cli, es decir, la suscripción de la principal."""
        account = self.get(account_id)
        if account is None or account.owner:
            raise AccountError("La cuenta principal siempre puede usar claude-cli y codex-cli.")
        with closing(self.connect()) as conn, conn:
            conn.execute("UPDATE accounts SET cli = ? WHERE id = ?", (int(allowed), account_id))

    # --- opciones de la instalación ---------------------------------------------------

    def option(self, key: str) -> str:
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT value FROM options WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else OPTIONS.get(key, "")

    def set_option(self, key: str, value: str) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO options(key, value) VALUES (?, ?)", (key, str(value)))

    def signup_open(self) -> bool:
        """Si cualquiera puede crear una cuenta (nunca antes de que exista la principal)."""
        return self.option("registro") != "cerrado" and self.owner() is not None

    def max_tasks(self) -> int:
        """Lotes y revisiones a la vez de las cuentas que no son la principal, en todo el servidor."""
        raw = self.option("tareas")
        return max(1, min(MAX_TASKS, int(raw))) if raw.isdigit() else int(OPTIONS["tareas"])

    # --- límite de intentos -----------------------------------------------------------

    def check_rate(self, keys: list[str], limit: int, window: int) -> None:
        since = time.time() - window
        with closing(self.connect()) as conn, conn:
            conn.execute("DELETE FROM attempts WHERE at < ?", (time.time() - 24 * 3600,))
            for key in keys:
                count = conn.execute("SELECT COUNT(*) FROM attempts WHERE key = ? AND at >= ?", (key, since)).fetchone()[0]
                if count >= limit:
                    raise Throttled(f"Demasiados intentos. Espera {window // 60} minutos y vuelve a probar.")

    def attempt(self, keys: list[str]) -> None:
        with closing(self.connect()) as conn, conn:
            conn.executemany("INSERT INTO attempts(key, at) VALUES (?, ?)", [(key, time.time()) for key in keys])

    def register(self, email: str, name: str, password: str, accepted_terms: bool, ip: str = "") -> Account:
        """Registro abierto, con un tope de altas por dirección IP."""
        if not accepted_terms:
            raise AccountError("Tienes que aceptar que respondes de lo que envías desde tu cuenta.")
        keys = [f"signup-ip:{ip}"]
        self.check_rate(keys, SIGNUP_LIMIT, SIGNUP_WINDOW)
        self.attempt(keys)
        return self.create(email, name, password, accepted_terms=True)

    # --- claves -----------------------------------------------------------------------

    def set_secrets(self, account_id: str, values: dict[str, str]) -> list[str]:
        """Guarda las claves con valor y borra las que llegan vacías. Devuelve los nombres cambiados."""
        changed = []
        current = self.secrets(account_id)
        now = common.now_iso()
        with closing(self.connect()) as conn, conn:
            for name, value in values.items():
                if name not in SECRETS:
                    raise AccountError(f"Clave desconocida: {name}.")
                value = (value or "").strip()
                if value == current.get(name, ""):
                    continue
                if value:
                    conn.execute("INSERT OR REPLACE INTO secrets(account_id, name, value, updated_at) VALUES (?, ?, ?, ?)",
                                 (account_id, name, self._fernet.encrypt(value.encode()), now))
                else:
                    conn.execute("DELETE FROM secrets WHERE account_id = ? AND name = ?", (account_id, name))
                changed.append(name)
        return changed

    def secret_names(self) -> dict[str, set[str]]:
        """Qué claves tiene puestas cada cuenta (sin descifrarlas), para la página de administración."""
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT account_id, name FROM secrets").fetchall()
        out: dict[str, set[str]] = {}
        for row in rows:
            out.setdefault(row["account_id"], set()).add(row["name"])
        return out

    def secrets(self, account_id: str) -> dict[str, str]:
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT name, value FROM secrets WHERE account_id = ?", (account_id,)).fetchall()
        out = {}
        for row in rows:
            try:
                out[row["name"]] = self._fernet.decrypt(bytes(row["value"])).decode()
            except InvalidToken:
                # Otra clave de cifrado: la clave guardada no se puede leer y hay que volver a ponerla.
                continue
        return out

    def env(self, account: Account) -> dict[str, str]:
        """Las claves de la cuenta (las de Ajustes, nunca las del entorno del servidor) como las variables
        que leen discovery, llm y mailer, y si puede usar claude-cli y codex-cli (TANDEM_ALLOW_CLI). Una
        cuenta a la que la principal se lo permite usa también su token de Claude Code, si lo ha puesto."""
        values = {SECRETS[name]: value for name, value in self.secrets(account.id).items()
                  if value and (account.owner or name not in OWNER_SECRETS)}
        values["TANDEM_ALLOW_CLI"] = "1" if account.cli_access else "0"
        if account.cli_access and not account.owner:
            owner = self.owner()
            token = self.secrets(owner.id).get("claude_token", "") if owner else ""
            if token:
                values[SECRETS["claude_token"]] = token
        return values

    def process_env(self, account: Account) -> dict[str, str]:
        """Entorno de un proceso lanzado para la cuenta: el del servidor sin claves ni correo (a las demás
        cuentas tampoco les llega nada de TANDEM_), más lo de esta cuenta, su carpeta de configuración y la
        marca de que ya lo lleva (ACCOUNT_ENV)."""
        hidden = CREDENTIAL_ENV if account.owner else PRIVATE_ENV
        base = {key: value for key, value in os.environ.items() if not hidden.fullmatch(key)}
        base.update(self.env(account))
        if not account.owner:
            base["TANDEM_CONFIG_DIR"] = str(self.workspace(account).config_dir)
        base[ACCOUNT_ENV] = account.id
        return base

    def import_env(self, environ=None) -> list[str]:
        """Una sola vez, con la cuenta principal ya creada: lo que tenía en el entorno (el .env de antes) pasa
        a sus claves guardadas sin pisar ninguna, y TANDEM_REGISTRO y TANDEM_MAX_TASKS a las opciones de la
        instalación. Después el entorno no se vuelve a mirar (si quitas una clave en Ajustes, no vuelve).
        Devuelve los nombres de lo importado."""
        environ = os.environ if environ is None else environ
        owner = self.owner()
        if owner is None or self.option("entorno_importado"):
            return []
        stored = self.secrets(owner.id)

        def given(variable: str) -> str:
            value = str(environ.get(variable) or "").strip()
            return "" if any(ch in value for ch in "\r\n\0") else value

        found = {name: given(variable) for name, variable in SECRETS.items() if not stored.get(name)}
        if not found.get("dataforseo_user") and not stored.get("dataforseo_user"):
            found["dataforseo_user"] = given("DATAFORSEO_LOGIN")
        found = {name: value for name, value in found.items() if value}
        if found:
            self.set_secrets(owner.id, found)
        imported = sorted(found)
        for key, variable in OPTION_ENV.items():
            value = given(variable).lower()
            if (key == "registro" and value == "cerrado") or (key == "tareas" and value.isdigit()):
                self.set_option(key, value)
                imported.append(variable)
        self.set_option("entorno_importado", common.now_iso())
        return imported

    # --- espacio de datos -------------------------------------------------------------

    def workspace(self, account: Account) -> Workspace:
        if account.owner:
            return Workspace(self.owner_data, self.owner_search, common.CONFIG / "outreach.yaml",
                             common.CONFIG / "profile.md")
        base = self.root / account.id
        config = base / "config"
        return Workspace(base, config / "busqueda.yaml", config / "outreach.yaml", config / "profile.md", config)
