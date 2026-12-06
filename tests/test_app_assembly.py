"""The web app is assembled in one place, so production and tests cannot drift (95-REVIEW WR-02)."""

from __future__ import annotations

import ast
from pathlib import Path

from fastapi import FastAPI

from tests.realserver import build_production_app
from triggarr.web.app import build_app, install_routes

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSEMBLY_MODULE = REPO_ROOT / "triggarr" / "web" / "app.py"


def _include_router_calls(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "include_router"
    ]


def test_routes_are_included_only_by_the_assembly_module():
    offenders = []
    for path in sorted([*REPO_ROOT.joinpath("triggarr").rglob("*.py"), *REPO_ROOT.joinpath("tests").rglob("*.py")]):
        if path == ASSEMBLY_MODULE:
            continue
        offenders += [f"{path.relative_to(REPO_ROOT)}:{line}" for line in _include_router_calls(path)]
    assert offenders == [], f"build the app with triggarr.web.app.install_routes/build_app instead: {offenders}"


def test_production_entry_point_uses_build_app():
    tree = ast.parse((REPO_ROOT / "triggarr" / "__main__.py").read_text(encoding="utf-8"))
    called = {
        node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "build_app" in called


def _has_same_origin_slash_redirect(app: FastAPI) -> bool:
    return getattr(app.router, "_same_origin_slash_redirect", False) is True and app.router.redirect_slashes is False


def test_build_app_and_install_routes_install_the_same_origin_slash_redirect():
    assert _has_same_origin_slash_redirect(build_app())
    bare = FastAPI()
    install_routes(bare)
    assert _has_same_origin_slash_redirect(bare)
    assert _has_same_origin_slash_redirect(build_production_app())
