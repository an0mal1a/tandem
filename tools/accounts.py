"""Cuentas de la bandeja: registro, entrada, claves cifradas y el espacio de datos de cada una.

    pipeline/cuentas/
        cuentas.sqlite3   cuentas, claves (cifradas) e intentos de entrada
        .clave-datos      clave de cifrado si no se define TANDEM_DATA_KEY. Sin ella las claves
                          guardadas no se pueden leer: va en el mismo volumen que los datos
        <id>/             espacio de cada cuenta: queue.sqlite3, captures/ y config/
                          (busqueda.yaml, outreach.yaml y profile.md, copiados de config/cuenta/)

La cuenta principal (`owner`) es la de siempre: usa pipeline/review/, config/ y las variables de
entorno, puede usar claude-cli y codex-cli (su sesión) y tiene el análisis completo. Se crea con
el enlace de configuración que la bandeja escribe en el registro al arrancar o con
`prospecting_bot.py cuentas principal <email>`.

Las demás cuentas se registran solas y ponen en Ajustes sus claves de DataForSEO, Anthropic u
OpenAI y su correo. Nunca usan claude-cli ni codex-cli (sería compartir la suscripción de la cuenta
principal) ni ven nada de otra cuenta: cada una tiene su base de datos y sus archivos.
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
# Claves de cada cuenta y la variable de entorno que sustituyen (la que leen discovery, llm y mailer).
SECRETS = {
    "dataforseo_user": "DATAFORSEO_USERNAME",
    "dataforseo_password": "DATAFORSEO_PASSWORD",
    "anthropic_key": "ANTHROPIC_API_KEY",
    "openai_key": "OPENAI_API_KEY",
    **MAILBOX_SECRETS,
    "test_to": "PROSPECTING_MAIL_TEST_TO",
    **{f"{name}{mailer.suffix(n)}": f"{variable}{mailer.suffix(n)}"
       for n in range(2, mailer.MAX_MAILBOXES + 1) for name, variable in MAILBOX_SECRETS.items()},
}
# Las que nunca se vuelven a enseñar enteras (solo los cuatro últimos caracteres).
HIDDEN = frozenset({"dataforseo_password", "anthropic_key", "openai_key"}
                   | {f"{name}{mailer.suffix(n)}" for n in range(1, mailer.MAX_MAILBOXES + 1)
                      for name in ("smtp_password", "imap_password")})
# Variables de la cuenta principal que no pueden llegar a los procesos de otra cuenta: sus claves, su
# correo y los modelos que fija por entorno (que mandarían sobre la configuración de la otra cuenta).
PRIVATE_ENV = re.compile(
    r"(ANTHROPIC_API_KEY|OPENAI_API_KEY|CLAUDE_CODE_OAUTH_TOKEN|DATAFORSEO_\w+|PROSPECTING_(SMTP|IMAP|MAIL)_\w+"
    r"|PROSPECTING_(REVIEWER|ANALYSIS|WRITER|VISION)_\w+|TANDEM_\w+)\Z")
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
    created_at TEXT NOT NULL, last_login_at TEXT, accepted_terms_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS accounts_owner ON accounts(owner) WHERE owner = 1;
CREATE TABLE IF NOT EXISTS secrets (
    account_id TEXT NOT NULL REFERENCES accounts(id), name TEXT NOT NULL, value BLOB NOT NULL,
    updated_at TEXT NOT NULL, PRIMARY KEY (account_id, name)
);
CREATE TABLE IF NOT EXISTS attempts (key TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS attempts_key ON attempts(key, at);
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

    @property
    def admin(self) -> bool:
        return self.role == "admin"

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
        path = self.root / ".clave-datos"
        if not path.exists():
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(Fernet.generate_key())
        return path.read_bytes().strip()

    # --- cuentas ----------------------------------------------------------------------

    @staticmethod
    def _account(row: sqlite3.Row | None) -> Account | None:
        if row is None:
            return None
        return Account(row["id"], row["email"], row["name"], row["role"], row["status"], bool(row["owner"]),
                       row["session_version"], row["created_at"], row["last_login_at"])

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
        """Las claves de la cuenta como las variables de entorno que leen discovery, llm y mailer, sin
        claude-cli ni codex-cli. La cuenta principal usa el entorno del proceso más los buzones que haya
        añadido en Ajustes (ver owner_env)."""
        if account.owner:
            return self.owner_env(account)
        values = {SECRETS[name]: value for name, value in self.secrets(account.id).items() if value}
        values["TANDEM_ALLOW_CLI"] = "0"
        return values

    def owner_env(self, account: Account) -> dict[str, str]:
        """El entorno del proceso con los buzones que la cuenta principal guardó en Ajustes, cada uno en un
        hueco (1 a mailer.MAX_MAILBOXES) que no ocupe el entorno. Un buzón del entorno manda y nunca se
        mezcla con uno guardado: en los huecos libres se quitan las variables sueltas del entorno."""
        values = dict(os.environ)
        stored = self.secrets(account.id)
        for number in range(1, mailer.MAX_MAILBOXES + 1):
            if mailer.has_mailbox(os.environ, number):
                continue
            tail = mailer.suffix(number)
            for name, variable in MAILBOX_SECRETS.items():
                values.pop(variable + tail, None)
                if stored.get(name + tail):
                    values[variable + tail] = stored[name + tail]
        return values

    def process_env(self, account: Account) -> dict[str, str]:
        """Entorno de un proceso lanzado para la cuenta: el del servidor sin nada privado de la cuenta
        principal, más las claves de esta cuenta y su carpeta de configuración."""
        if account.owner:
            return dict(os.environ)
        base = {key: value for key, value in os.environ.items() if not PRIVATE_ENV.fullmatch(key)}
        base.update(self.env(account))
        base["TANDEM_CONFIG_DIR"] = str(self.workspace(account).config_dir)
        return base

    # --- espacio de datos -------------------------------------------------------------

    def workspace(self, account: Account) -> Workspace:
        if account.owner:
            return Workspace(self.owner_data, self.owner_search, common.CONFIG / "outreach.yaml",
                             common.CONFIG / "profile.md")
        base = self.root / account.id
        config = base / "config"
        return Workspace(base, config / "busqueda.yaml", config / "outreach.yaml", config / "profile.md", config)
