"""Which credential admitted a request, and whether it is still current (Greptile 4764909822).

``AuthMiddleware`` admits a request with the credentials that are current at that moment and records
which one it used. A route that issues or changes credentials (a new API key, the sign-in method) runs
its change under ``search_lock``, which a password change, reset or settings save also holds while it
replaces the credentials. A request admitted just before such a change can be queued on the lock and run
after it. Without a second check it would then act on behalf of a credential that has been revoked, and
what it does there (a fresh API key, sign-in moved to an external proxy) outlives the revocation.

Such a route calls ``still_current`` once it holds the lock and answers ``refused`` when it returns
False. Only the credential the request used is compared, so an unrelated change (a new API key while a
Basic request waits) does not refuse it. A request with no recorded basis is treated as not current:
every non-exempt request passes through the middleware, so a missing record means the route was reached
some other way and must not change credentials.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Literal

from loguru import logger
from pydantic import SecretStr
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from triggarr.models.config import AuthConfig

BasisKind = Literal["disabled", "external", "session", "api_key", "basic"]

_CHALLENGE = 'Basic realm="Triggarr"'


@dataclass(frozen=True)
class CredentialBasis:
    """The credential kind that admitted the request and the auth config it was checked against."""

    kind: BasisKind
    auth: AuthConfig


def record(request: Request, kind: BasisKind, auth: AuthConfig) -> None:
    """Remember, on the request, which credential admitted it (called by the auth middleware)."""
    request.state.credential_basis = CredentialBasis(kind=kind, auth=auth)


def _same_secret(a: SecretStr, b: SecretStr) -> bool:
    return secrets.compare_digest(a.get_secret_value().encode(), b.get_secret_value().encode())


def same_basic_credentials(verified: AuthConfig, current: AuthConfig) -> bool:
    """True when the live config still uses Basic with the username and password hash that were verified."""
    if current.method != "Basic":
        return False
    if not secrets.compare_digest(verified.username.encode(), current.username.encode()):
        return False
    return _same_secret(verified.password_hash, current.password_hash)


def same_sign_in(verified: AuthConfig, current: AuthConfig) -> bool:
    """True when the live config keeps the username, password hash and session secret a sign-in was checked against.

    A form sign-in checks the password against the config current on arrival; a password change or reset can
    replace all three while that check runs. A cookie signed with the old secret is already invalid
    (Phase 95 Codex F001).
    """
    if not secrets.compare_digest(verified.username.encode(), current.username.encode()):
        return False
    return _same_secret(verified.password_hash, current.password_hash) and _same_secret(
        verified.session_secret, current.session_secret
    )


def still_current(request: Request) -> bool:
    """True when the credential that admitted ``request`` is still accepted by the live config."""
    basis = getattr(request.state, "credential_basis", None)
    if not isinstance(basis, CredentialBasis):
        return False
    current: AuthConfig = request.app.state.settings.auth
    if current.needs_setup:
        return False
    if basis.kind == "disabled":
        return current.is_disabled
    if basis.kind == "external":
        return current.method == "External"
    if current.is_disabled or current.method == "External":
        return False
    if basis.kind == "session":
        return _same_secret(basis.auth.session_secret, current.session_secret)
    if basis.kind == "api_key":
        stored = current.api_key.get_secret_value()
        return bool(stored) and _same_secret(basis.auth.api_key, current.api_key)
    return same_basic_credentials(basis.auth, current)


def refused(request: Request) -> Response:
    """The answer for a request whose credential was replaced while it waited: sign in again.

    Logs fixed text and the peer address only, never a credential.
    """
    basis = getattr(request.state, "credential_basis", None)
    kind = basis.kind if isinstance(basis, CredentialBasis) else "none"
    client_ip = request.client.host if request.client else "unknown"
    logger.warning(
        "credential_change_refused reason=credentials_changed basis={kind} client_ip={ip}", kind=kind, ip=client_ip
    )
    headers = {"WWW-Authenticate": _CHALLENGE} if kind == "basic" else None
    return PlainTextResponse(
        "Your sign-in details changed while this request was waiting. Sign in again.", status_code=401, headers=headers
    )
