"""Documentation accuracy tests for auth, proxy, and config examples."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from triggarr.models.config import Settings

PROJECT_ROOT = Path(__file__).resolve().parent.parent
README = PROJECT_ROOT / "README.md"
SECURITY = PROJECT_ROOT / "SECURITY.md"
TODO = PROJECT_ROOT / "TODO.md"
TRACKED_DOCS = (README, SECURITY, TODO)


def _read(path: Path) -> str:
    """Read a tracked repository documentation file."""
    relative = path.relative_to(PROJECT_ROOT)
    assert not relative.parts[0].startswith("."), f"docs test must not read ignored/local artifact: {relative}"
    return path.read_text(encoding="utf-8")


def _normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def test_external_auth_docs_require_upstream_authz_and_blocked_direct_access() -> None:
    """External auth docs must describe the upstream trust boundary, not just a bypass switch."""
    for path in (README, SECURITY):
        text = _normalized(_read(path))
        assert "external" in text, f"{path.name} must document External auth mode"
        assert "authentication" in text, f"{path.name} must require upstream authentication for External auth"
        assert "authorization" in text, f"{path.name} must require upstream authorization for External auth"
        assert "direct access" in text, f"{path.name} must warn about direct access to port 8484"
        assert "blocked" in text or "firewalled" in text, f"{path.name} must say direct access is blocked/firewalled"


def test_secure_cookie_docs_use_asgi_scheme_not_direct_forwarded_proto_trust() -> None:
    """Docs may mention X-Forwarded-Proto, but cookie trust must flow through Uvicorn/ASGI scheme."""
    security = _normalized(_read(SECURITY))
    readme = _normalized(_read(README))

    for path, text in ((SECURITY, security), (README, readme)):
        assert "x-forwarded-proto" in text, f"{path.name} should document the forwarded-proto proxy boundary"
        assert "asgi request scheme" in text, f"{path.name} should tie proxy proto handling to ASGI scheme"
        assert "uvicorn" in text, f"{path.name} should identify Uvicorn as the forwarded-header boundary"
        assert "trusted_proxy_ips" in text, f"{path.name} should document the trusted proxy allow-list"

    forbidden_claims = (
        "triggarr trusts the `x-forwarded-proto`",
        "triggarr trusts x-forwarded-proto",
        "carries `x-forwarded-proto: https`",
        "route-level `x-forwarded-proto`",
        "routes trust `x-forwarded-proto`",
        "app route code directly trusts",
        "directly trusts `x-forwarded-proto`",
    )
    combined = f"{security}\n{readme}"
    for claim in forbidden_claims:
        assert claim not in combined, f"docs must not describe direct app-layer forwarded-proto trust: {claim}"


def test_tracked_docs_do_not_reintroduce_stale_auth_or_config_dir_claims() -> None:
    """Known stale docs claims should stay retired."""
    combined = "\n".join(_normalized(_read(path)) for path in TRACKED_DOCS)
    stale_claims = (
        "triggarr has no built-in authentication",
        "no authentication is provided",
        "authentication is not implemented",
        "no authentication / authorization",
        "make config directory configurable",
        "config directory is not configurable",
        "todo: configurable config",
        "todo - configurable config",
        "searches all items for that queue (fail-open)",
        "logs a warning and searches all items",
    )
    for claim in stale_claims:
        assert claim not in combined, f"stale documentation claim is present: {claim}"


def test_readme_describes_tag_skip_behavior() -> None:
    """README describes skip-and-warn tag behavior, not the retired fail-open fallback (D-06)."""
    readme = _normalized(_read(README))
    assert "skips that queue" in readme
    assert "until the tag resolves" in readme


def test_readme_toml_examples_parse_and_validate_as_settings() -> None:
    """README TOML examples should be real Triggarr Settings-shaped TOML."""
    readme = _read(README)
    toml_blocks = re.findall(r"```toml\n(.*?)\n```", readme, flags=re.DOTALL)
    assert toml_blocks, "README should include at least one TOML configuration example"

    for index, block in enumerate(toml_blocks, start=1):
        try:
            data = tomllib.loads(block)
        except tomllib.TOMLDecodeError as exc:
            pytest.fail(f"README TOML block #{index} is invalid TOML: {exc}")

        try:
            Settings.model_validate(data)
        except ValidationError as exc:
            pytest.fail(f"README TOML block #{index} does not validate as Triggarr Settings: {exc}")


def test_readme_states_search_delivery_limits() -> None:
    """README states the search-delivery limits plainly and never claims exactly-once delivery (DELIV-07)."""
    readme = _normalized(_read(README)).lower()
    assert "search delivery limits" in readme
    assert "unlikely, not impossible" in readme
    assert "may or may not have run" in readme
    assert "does not resend" in readme
    assert "keeps watching for a download" in readme
    assert "unconfirmed" in readme
    for forbidden in ("exactly once", "exactly-once", "guaranteed delivery", "never duplicated"):
        assert forbidden not in readme


def test_readme_delivery_limits_section_sits_after_how_it_works() -> None:
    """The delivery-limits section lives inside How It Works, before Install (DELIV-07)."""
    readme = _read(README)
    assert "Search delivery limits" in readme
    assert readme.index("## How It Works") < readme.index("Search delivery limits") < readme.index("## Install")


def _paragraphs(path: Path) -> list[str]:
    """Normalized paragraphs (blank-line separated blocks) of a documentation file."""
    return [_normalized(block) for block in re.split(r"\n\s*\n", _read(path))]


def _paragraph_with(path: Path, *needles: str) -> bool:
    return any(all(needle in paragraph for needle in needles) for paragraph in _paragraphs(path))


def test_readme_explains_trusting_a_proxy_in_another_docker_container() -> None:
    """README tells operators how to find a containerized proxy's address and what an untrusted proxy costs."""
    readme = _normalized(_read(README))
    assert "docker network inspect" in readme
    assert "proxy in another docker container" in readme
    assert "subnet" in readme
    assert "untrusted_proxy_forwarded_headers" in readme
    assert "share one sign-in limit" in readme


def test_readme_untrusted_proxy_warning_does_not_invite_trusting_an_unknown_address() -> None:
    """WR-02: any direct client can trigger the warning, so the README must not tell operators to trust its address."""
    assert _paragraph_with(
        README,
        "untrusted_proxy_forwarded_headers",
        "only if it is your own reverse proxy",
        "a client is sending forwarded headers directly",
        "nothing should change",
    )
    assert "consider adding" not in _normalized(_read(README))


def test_trusting_every_address_is_warned_against_in_both_docs() -> None:
    """A paragraph that mentions `*` must say clients can fake their address and evade the sign-in limit."""
    for path in (README, SECURITY):
        assert _paragraph_with(path, "`*`", "fake", "sign-in limit") or _paragraph_with(
            path, "`*`", "fake", "rate limit"
        ), f"{path.name} must warn that trusting every address lets clients evade the sign-in limit"


def test_readme_compose_examples_do_not_present_a_gateway_as_the_proxy_address() -> None:
    """Each compose line that sets TRUSTED_PROXY_IPS names the proxy container, the subnet or the host case."""
    lines = [line for line in _read(README).splitlines() if "TRUSTED_PROXY_IPS=1" in line]
    assert lines, "README should keep its compose examples"
    for line in lines:
        lowered = line.lower()
        assert "proxy" in lowered or "subnet" in lowered or "host" in lowered, line
        assert "gateway" not in lowered, line


def test_security_states_the_cross_site_rule_and_its_limitation() -> None:
    security = _normalized(_read(SECURITY))
    assert "sec-fetch-site" in security
    assert _paragraph_with(SECURITY, "sec-fetch-site", "known limitation", "not proof")
    assert _paragraph_with(SECURITY, "sec-fetch-site", "https", "localhost")


def test_security_says_the_scheme_is_not_compared() -> None:
    """Owner decision OD-1: host and port are compared, http versus https is not."""
    sentences = re.split(r"(?<=[.!?])\s+", _normalized(_read(SECURITY)))
    assert any("scheme" in s and "not compared" in s for s in sentences)


def test_security_states_username_timing_and_its_revisit_condition() -> None:
    security = _normalized(_read(SECURITY))
    assert "response timing can reveal whether a username is valid" in security
    assert "password being secret" in security
    assert "multi-user" in security
    assert _paragraph_with(
        SECURITY,
        "response timing can reveal whether a username is valid",
        "expect: 100-continue",
        "100 continue",
        "failed-attempt unit",
        "same owner decision",
    )


def test_security_states_the_basic_limit_and_separate_counting() -> None:
    assert _paragraph_with(SECURITY, "10 failed attempts", "5 minutes", "429", "retry-after")
    assert _paragraph_with(SECURITY, "login form", "basic", "counted separately")
    assert _paragraph_with(SECURITY, "wrong usernames count")


def test_security_describes_the_reset_confirmation_limit_as_separate() -> None:
    assert _paragraph_with(SECURITY, "password-reset confirmation", "separate", "sign-in limit")


def test_security_states_the_basic_disconnect_exception() -> None:
    """CR-01 (2026-12-01) supersedes OD-4 for Basic: a chunked body or a body over 64 KiB is refused with 413."""
    assert _paragraph_with(SECURITY, "64 kib", "chunked", "413", "not counted", "od-4")
    assert not _paragraph_with(SECURITY, "64 kib", "chunked", "accepted exception", "not checked")


def test_readme_states_the_basic_body_limit() -> None:
    """CR-01: README tells Basic users about the 64 KiB / chunked refusal."""
    readme = _normalized(_read(README))
    assert "64 kib" in readme
    assert "chunked body gets 413" in readme


def test_security_states_the_limiter_table_residual() -> None:
    """Owner decision OD-5: the least-loaded record goes first, and a table of exhausted records still loses one."""
    assert _paragraph_with(
        SECURITY, "fewest failed attempts", "every tracked address has used all its attempts", "10,000"
    )


def test_readme_sub_path_note_names_prefix_stripping() -> None:
    readme = _normalized(_read(README))
    assert "root_path" in readme
    assert _paragraph_with(README, "root_path", "prefix", "removed")


def test_x_forwarded_host_is_only_mentioned_as_not_trusted() -> None:
    for path in (README, SECURITY):
        for sentence in re.split(r"(?<=[.!?])\s+", _normalized(_read(path))):
            if "x-forwarded-host" in sentence:
                assert "not trusted" in sentence or "never trusted" in sentence, sentence


def test_security_header_claim_follows_the_verdict_table() -> None:
    """SECURITY.md may say headers are on every response only when rows R6b and R6c are fixed."""
    from tests.test_boundary_verdicts import _rows

    rows = _rows()
    security = _normalized(_read(SECURITY))
    both_fixed = all(rows[r]["resolution"].startswith("fixed") for r in ("R6b", "R6c"))
    if "every response" in security:
        assert both_fixed, "SECURITY.md claims headers on every response but R6b or R6c is not fixed"
    if both_fixed:
        assert "every response" in security, "rows R6b and R6c are fixed, so the docs should say so"


def test_security_lockout_warning_states_both_throttle_limits() -> None:
    """IN-02: SECURITY.md states the per-address interval and the overall cap that WarningThrottle enforces."""
    from triggarr.web.rate_limit import basic_lockout_warnings

    assert basic_lockout_warnings.interval_seconds == 300.0
    assert basic_lockout_warnings.max_per_interval == 20
    assert _paragraph_with(
        SECURITY,
        "basic_auth_locked_out",
        "at most once per address every five minutes",
        "at most 20 of these warnings in any five minutes across all addresses",
    )
