"""Unit-level guards for the browser suite's secret handling (runs in the default job, no Docker or browser).

pytest prints a failing test's fixture arguments, so any fixture object that holds a credential must keep it
out of its repr. The capture-policy probe hands its parent only a fingerprint of a real-looking API key, so a
blank or malformed key can never pass the leak check unexamined.
"""

from __future__ import annotations

import secrets

import pytest

from tests.compat import flows
from tests.e2e.conftest import (
    RESET_TOKEN_LOG_MARKER,
    ApiKey,
    Credentials,
    SensitiveRegistry,
    api_key_handoff,
    redact_failed_report,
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


def _helper_that_fails(url: str, username: str, password: str) -> None:
    raise RuntimeError(f"synthetic failure signing in to {url} as {username}")


def test_failed_report_hides_a_registered_password_passed_as_a_plain_argument() -> None:
    """pytest prints the failing frames' arguments; the report hook must redact them (Codex 464f42a52d1b F001)."""
    from types import SimpleNamespace

    password = secrets.token_urlsafe(18)
    registry = SensitiveRegistry()
    registry.register(password)
    try:
        _helper_that_fails("http://example.invalid", "admin", password)
    except RuntimeError:
        longrepr = pytest.ExceptionInfo.from_current().getrepr(funcargs=True, showlocals=False, style="long")
    assert password in str(longrepr), "the forced failure must expose the password before redaction"
    report = SimpleNamespace(
        failed=True, longrepr=longrepr, sections=[("Captured stdout call", f"typed {password} into the form")]
    )
    redact_failed_report(report, registry)
    assert password not in str(report.longrepr)
    assert "synthetic failure signing in" in str(report.longrepr)
    assert all(password not in content for _, content in report.sections)


def test_skipped_report_is_left_alone() -> None:
    from types import SimpleNamespace

    registry = SensitiveRegistry()
    registry.register("value-to-hide")
    skip = ("tests/x.py", 3, "Skipped: value-to-hide")
    report = SimpleNamespace(failed=False, longrepr=skip, sections=[])
    redact_failed_report(report, registry)
    assert report.longrepr == skip


_PROBE = '''
import pytest

VALUE = "S3cr3t" + "q7Zp" * 80


@pytest.fixture
def secret_value(sensitive_registry):
    sensitive_registry.register(VALUE)
    yield VALUE
    print("teardown printed", VALUE)


def _helper(headers, password):
    raise RuntimeError("forced failure in helper")


def test_forced(secret_value):
    print("call printed", secret_value)
    _helper({"Cookie": "triggarr_session=" + secret_value}, secret_value)
'''


def _run_probe(tmp_path, probe, junit):
    """Run ``probe`` through real pytest in a clean environment: CI on, no colour, no inherited pytest options."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    repo = Path(__file__).resolve().parent.parent
    dropped = {"FORCE_COLOR", "PY_COLORS", "NO_COLOR", "PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DEBUG"}
    env = {name: value for name, value in os.environ.items() if name not in dropped}
    env.update({"CI": "true", "PYTHONPATH": str(repo)})
    return subprocess.run(
        [sys.executable, "-m", "pytest", str(probe), "-p", "tests.e2e.conftest", "-p", "no:cacheprovider",
         "-rf", "--color=no", "--tb=long", "--junitxml", str(junit), "--rootdir", str(tmp_path)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120, check=False,
    )


def test_real_pytest_run_redacts_terminal_and_junit(tmp_path) -> None:
    """A forced failure through real pytest (CI=true): no whole or cut value in the terminal or JUnit file, the
    teardown section is redacted too, and the summary line and JUnit message stay the real error (FIX7)."""
    from xml.etree import ElementTree

    probe = tmp_path / "test_probe_redaction.py"
    probe.write_text(_PROBE)
    junit = tmp_path / "probe.xml"
    result = _run_probe(tmp_path, probe, junit)
    assert result.returncode == 1, result.stdout[-2000:]
    terminal = result.stdout + result.stderr
    xml_text = junit.read_text()
    for output in (terminal, xml_text):
        assert "q7Zpq7Zp" not in output
        assert "S3cr3tq7Zp" not in output
    assert "teardown printed ***" in terminal
    summary = [line for line in terminal.splitlines() if line.startswith("FAILED ")]
    assert len(summary) == 1 and "forced failure in helper" in summary[0], summary
    failure = ElementTree.fromstring(xml_text).find(".//failure")
    assert failure is not None
    assert "forced failure in helper" in failure.get("message", "")


_DIFF_PROBE = '''
VALUE = "S3cr3t" + "q7Zp" * 80 + "TAILEND9"


def test_diff(sensitive_registry):
    sensitive_registry.register(VALUE)
    assert VALUE == "S3cr3t" + "q7Zp" * 80 + "OTHER123"
'''


def test_real_pytest_assertion_diff_does_not_show_the_end_of_a_value(tmp_path) -> None:
    """pytest's diff skips identical leading characters and prints the rest: the value's end must not survive."""
    probe = tmp_path / "test_probe_diff.py"
    probe.write_text(_DIFF_PROBE)
    junit = tmp_path / "diff.xml"
    result = _run_probe(tmp_path, probe, junit)
    assert result.returncode == 1, result.stdout[-2000:]
    for output in (result.stdout + result.stderr, junit.read_text()):
        assert "TAILEND9" not in output
        assert "pTAILEND" not in output
