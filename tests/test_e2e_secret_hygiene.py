"""Unit-level guards for the browser suite's secret handling (runs in the default job, no Docker or browser).

pytest prints a failing test's fixture arguments, so any fixture object that holds a credential must keep it
out of its repr. The capture-policy probe hands its parent only a fingerprint of a real-looking API key, so a
blank or malformed key can never pass the leak check unexamined.
"""

from __future__ import annotations

import secrets

from tests.compat import flows
from tests.e2e.conftest import (
    RESET_TOKEN_LOG_MARKER,
    ApiKey,
    Credentials,
    SensitiveRegistry,
    api_key_handoff,
    secret_fingerprint,
)


def test_sensitive_registry_repr_hides_registered_values() -> None:
    registry = SensitiveRegistry()
    value = secrets.token_hex(16)
    registry.register(value)
    assert value not in repr(registry)


def test_credentials_repr_hides_password() -> None:
    password = secrets.token_urlsafe(18)
    assert password not in repr(Credentials(username="e2e-admin", password=password))


def test_api_key_handoff_refuses_blank_and_malformed_keys() -> None:
    salt_hex = secrets.token_hex(16)
    for not_a_key in ("", "   ", "abc", secrets.token_hex(16).upper(), secrets.token_hex(17)):
        assert api_key_handoff(not_a_key, salt_hex) is None


def test_api_key_handoff_fingerprints_a_real_key() -> None:
    salt_hex = secrets.token_hex(16)
    key = secrets.token_hex(16)
    assert api_key_handoff(key, salt_hex) == secret_fingerprint(key, salt_hex)


def test_api_key_repr_hides_the_key() -> None:
    """The compat API-key fixture hands tests this wrapper, so a failing test's arguments never show the key."""
    key = secrets.token_hex(16)
    assert key not in repr(ApiKey(key))


def test_wrong_api_key_differs_and_hides_both_keys() -> None:
    for key in ("0" + secrets.token_hex(16)[1:], "a" + secrets.token_hex(16)[1:], "0" * 32):
        wrong = flows.wrong_api_key(ApiKey(key))
        assert wrong.value != key
        assert len(wrong.value) == 32
        assert key not in repr(wrong)


def test_reset_token_log_line_is_withheld_without_registration() -> None:
    """If reading reset-token.txt fails, the token was never registered; its log line must still not survive."""
    token = secrets.token_urlsafe(32)
    log = (
        "earlier line\n"
        '{"text": "' + RESET_TOKEN_LOG_MARKER + " Read from 'docker logs' or reset-token.txt: " + token + '"}\n'
        "later line"
    )
    redacted = SensitiveRegistry().redact(log)
    assert token not in redacted
    assert "earlier line" in redacted
    assert "later line" in redacted


def test_reset_token_log_marker_matches_the_application() -> None:
    """The withheld-line marker must stay the application's real wording, or the scrub silently stops working."""
    from pathlib import Path

    routes = (Path(__file__).resolve().parent.parent / "triggarr" / "web" / "routes.py").read_text()
    assert f'"{RESET_TOKEN_LOG_MARKER} Read from' in routes
