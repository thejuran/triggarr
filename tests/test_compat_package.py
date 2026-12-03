"""Rules for the tests/compat package that need neither Docker nor a browser."""

from __future__ import annotations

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
