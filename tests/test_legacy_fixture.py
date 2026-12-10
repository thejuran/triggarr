"""The committed settings file written by the released v2.14.0 image stays loadable and verifiable."""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path

import bcrypt

from tests.e2e.conftest import LEGACY_FIXTURE_PATH, LEGACY_PASSWORD, LEGACY_USERNAME


def _parsed() -> dict:
    return tomllib.loads(LEGACY_FIXTURE_PATH.read_text())


def test_fixture_exists_and_is_labelled() -> None:
    assert LEGACY_FIXTURE_PATH.is_file()
    header = "\n".join(LEGACY_FIXTURE_PATH.read_text().splitlines()[:6])
    assert "Disposable" in header
    assert "v2.14.0" in header


def test_account_matches_the_public_test_constants() -> None:
    auth = _parsed()["auth"]
    assert LEGACY_PASSWORD == "legacy-fixture-password-not-a-secret"
    assert auth["username"] == LEGACY_USERNAME == "legacy-admin"
    assert auth["method"] == "Forms"


def test_hash_is_bcrypt_cost_12_and_verifies() -> None:
    stored = _parsed()["auth"]["password_hash"]
    assert stored.startswith("$2b$12$")
    assert bcrypt.checkpw(LEGACY_PASSWORD.encode(), stored.encode())


def test_points_at_the_stub_arr_service() -> None:
    assert _parsed()["radarr"]["ci-stub"]["url"] == "http://arr-stub:9696"


def test_app_loader_accepts_a_copy(tmp_path: Path) -> None:
    from triggarr.config import load_settings

    copy = tmp_path / "triggarr.toml"
    shutil.copyfile(LEGACY_FIXTURE_PATH, copy)
    settings = load_settings(copy)
    assert settings.auth.username == LEGACY_USERNAME
