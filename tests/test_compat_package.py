"""Rules for the tests/compat package that need neither Docker nor a browser."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from tests.compat import proxies

_REPO_ROOT = Path(__file__).resolve().parent.parent

_EXPECTED_ROWS = {
    "direct",
    "nginx",
    "nginx-host-rewrite",
    "swag-style",
    "swag-style-custom-port",
    "traefik",
    "caddy",
    "subpath-nginx",
    "subpath-traefik",
    "subpath-caddy",
}


def test_proxy_image_refs_are_pinned_by_digest() -> None:
    assert len(proxies.ALL_IMAGES) == 3
    for image in proxies.ALL_IMAGES:
        assert re.fullmatch(r"[a-z]+@sha256:[0-9a-f]{64}", image.ref), image.ref
        assert image.version
        assert image.source_tag


def test_rows_are_the_ten_documented_rows() -> None:
    assert set(proxies.ROWS) == _EXPECTED_ROWS
    assert len(proxies.ROWS) == 10
    assert set(proxies.ROW_LAYOUT) == _EXPECTED_ROWS - {"direct"}


def test_row_layout_container_paths_are_absolute() -> None:
    for row, layout in proxies.ROW_LAYOUT.items():
        assert layout.files, row
        for file_name, container_path in layout.files:
            assert "/" not in file_name, (row, file_name)
            assert container_path.startswith("/"), (row, container_path)
        assert layout.image in proxies.ALL_IMAGES


def test_subpath_rows_carry_the_prefix_and_others_do_not() -> None:
    for row, layout in proxies.ROW_LAYOUT.items():
        expected = proxies.SUBPATH_PREFIX if row.startswith("subpath-") else ""
        assert layout.prefix == expected, row


def test_refs_command_prints_exactly_the_three_references() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "tests.compat.proxies", "--refs"],
        capture_output=True,
        text=True,
        cwd=_REPO_ROOT,
        timeout=30,
        check=True,
    )
    assert result.stdout.split() == [image.ref for image in proxies.ALL_IMAGES]


def _collect_ignore(image: str | None) -> list[str]:
    env = {k: v for k, v in os.environ.items() if k != "TRIGGARR_E2E_IMAGE"}
    if image is not None:
        env["TRIGGARR_E2E_IMAGE"] = image
    result = subprocess.run(
        [sys.executable, "-c", "import json, tests.conftest as c; print(json.dumps(c.collect_ignore))"],
        capture_output=True,
        text=True,
        cwd=_REPO_ROOT,
        env=env,
        timeout=60,
        check=True,
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_compat_is_excluded_from_collection_without_the_image_variable() -> None:
    assert "compat" in _collect_ignore(None)


def test_compat_is_collected_when_the_image_variable_is_set() -> None:
    assert "compat" not in _collect_ignore("probe")


def _function_source(path: Path, name: str) -> str:
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(path.read_text(), node) or ""
    raise AssertionError(f"{name} not found in {path}")


def test_compat_conftest_reuses_the_browser_suite_capture_safety() -> None:
    source = (_REPO_ROOT / "tests" / "compat" / "conftest.py").read_text()
    assert "from tests.e2e.conftest import" in source
    assert "def scrub" not in source
    assert "class SensitiveRegistry" not in source


def _flows():
    from tests.compat import flows

    return flows


def _play(plan, limit: int, *, shared: bool) -> list[int]:
    """Play a plan in order against a reference counter; a refused attempt is not counted."""
    used: dict[str, int] = {}
    observed: list[int] = []
    for party, expected in (("first", plan.client_first), ("runner", plan.runner), ("last", plan.client_last)):
        bucket = "all" if shared else party
        for _ in expected:
            if used.get(bucket, 0) >= limit:
                observed.append(429)
            else:
                used[bucket] = used.get(bucket, 0) + 1
                observed.append(200)
    return observed


def test_expected_sequence_for_separate_allowances() -> None:
    plan = _flows().expected_limiter_sequence(expect_shared=False)
    assert plan.client_first == (200,)
    assert plan.runner == (200,) * 10 + (429,)
    assert plan.client_last == (200,)


def test_expected_sequence_for_a_shared_allowance() -> None:
    plan = _flows().expected_limiter_sequence(expect_shared=True)
    assert plan.client_first == (200,)
    assert plan.runner == (200,) * 9 + (429,)
    assert plan.client_last == (429,)


def test_expected_sequences_match_a_reference_counter() -> None:
    flows = _flows()
    for limit in (3, 10):
        for shared in (False, True):
            plan = flows.expected_limiter_sequence(shared, limit)
            expected = [*plan.client_first, *plan.runner, *plan.client_last]
            assert _play(plan, limit, shared=shared) == expected, (limit, shared)


def test_shared_plan_spends_exactly_the_limit() -> None:
    flows = _flows()
    for limit in (3, 10):
        plan = flows.expected_limiter_sequence(True, limit)
        answers = [*plan.client_first, *plan.runner, *plan.client_last]
        assert answers.count(200) == limit
    assert flows.SIGN_IN_LIMIT == 10


def _collect_compat(*capture_args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "TRIGGARR_E2E_IMAGE": "probe"}
    command = [sys.executable, "-m", "pytest", "tests/compat", "--collect-only", "-q", "-p", "no:cacheprovider"]
    return subprocess.run(
        [*command, *capture_args],
        capture_output=True,
        text=True,
        cwd=_REPO_ROOT,
        env=env,
        timeout=120,
    )


def test_capture_guard_rejects_capture_for_the_compat_package() -> None:
    result = _collect_compat("--tracing", "on")
    assert result.returncode == 4, result.stdout + result.stderr
    assert "capture is disabled for credential pages" in result.stdout + result.stderr


def test_compat_package_collects_with_capture_off() -> None:
    result = _collect_compat("--tracing", "off", "--screenshot", "off", "--video", "off")
    assert result.returncode == 0, result.stdout + result.stderr


def test_no_session_wide_network_or_stand_in_media_app() -> None:
    compat_stack = _function_source(_REPO_ROOT / "tests" / "compat" / "conftest.py", "compat_stack")
    assert compat_stack
    assert "create_network" not in compat_stack
    assert "start_stub" not in compat_stack
    assert "_record_session(" in compat_stack
    assert "assert_no_live_environments(" in compat_stack
    for name in ("conftest.py", "envs.py"):
        tree = ast.parse((_REPO_ROOT / "tests" / "compat" / name).read_text())
        for node in tree.body:
            if isinstance(node, ast.Assign | ast.AnnAssign):
                text = ast.unparse(node)
                assert "create_network" not in text and "start_stub" not in text, (name, text)


def test_browser_failure_quotes_the_chromium_error_page_and_the_request_trail() -> None:
    flows = _flows()
    trace = [f"GET /x{i} -> 200" for i in range(10)] + ["POST /login failed: net::ERR_HTTP2_PROTOCOL_ERROR"]
    message = flows.describe_browser_failure(
        "chrome-error://chromewebdata/", "This site can't be reached\n\nERR_HTTP2_PROTOCOL_ERROR", trace
    )
    assert "browser ended on chrome-error://chromewebdata/" in message
    assert "error page: This site can't be reached ERR_HTTP2_PROTOCOL_ERROR" in message
    assert "POST /login failed: net::ERR_HTTP2_PROTOCOL_ERROR" in message
    assert "GET /x2 -> 200" not in message  # only the most recent requests are kept


def test_browser_failure_never_quotes_an_application_page_or_a_query() -> None:
    flows = _flows()
    message = flows.describe_browser_failure("https://127.0.0.1:1/login?next=%2Fsettings", None, [])
    assert message == "browser ended on https://127.0.0.1:1/login | last requests: none"
