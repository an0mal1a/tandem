"""Bandeja con la sesión iniciada (las pruebas de la bandeja no pasan por /entrar)."""
import secrets

PASSWORD = "una-contraseña-larga"


def account_for(app, email: str = "pablo@impablo.dev", name: str = "Pablo", owner: bool = True):
    """La cuenta principal (o una cuenta normal con ese email), creándola si no existe."""
    accounts = app.extensions["tandem_accounts"]
    account = accounts.owner() if owner else accounts.by_email(email)
    if account is None:
        account = accounts.create(email, name, PASSWORD, owner=owner)
    return account


def signed_in(app, account=None):
    """Cliente con sesión en `account` (por defecto, la cuenta principal)."""
    account = account or account_for(app)
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(uid=account.id, ver=account.session_version, token=secrets.token_urlsafe(32))
    return client


def token_of(client) -> str:
    with client.session_transaction() as session:
        return session["token"]
