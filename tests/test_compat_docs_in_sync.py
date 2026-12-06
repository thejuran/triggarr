"""The proxy documentation stays tied to the example files the compatibility matrix loads.

No Docker is needed: the tests read README.md, docs/reverse-proxy/ and tests/compat/proxies.py as text.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.compat.proxies import ALL_IMAGES, CONFIG_DIR, ROW_LAYOUT

PROJECT_ROOT = Path(__file__).resolve().parent.parent
README = PROJECT_ROOT / "README.md"
GUIDE = CONFIG_DIR / "README.md"
OWNER_DECISIONS_PATTERN = ".planning/phases/*-compatibility-verification/95-OWNER-DECISIONS.md"

SECTION_TITLES = (
    "Proxy in another Docker container",
    "Proxy on the Docker host",
    "Example: subpath behind a reverse proxy",
)


def _example_file_names() -> set[str]:
    return {name for layout in ROW_LAYOUT.values() for name, _ in layout.files}


def _readme_section() -> str:
    text = README.read_text(encoding="utf-8")
    start = text.index("### Reverse Proxy")
    end = text.find("\n### ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def _sentences(text: str) -> list[str]:
    """Split on sentence ends and blank lines; a markdown line break inside a sentence is joined."""
    sentences: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        joined = " ".join(paragraph.split())
        sentences.extend(re.split(r"(?<=[.!?])\s+", joined))
    return sentences


def _all_doc_texts() -> dict[str, str]:
    texts = {"README.md": README.read_text(encoding="utf-8")}
    for path in sorted(CONFIG_DIR.iterdir()):
        texts[f"docs/reverse-proxy/{path.name}"] = path.read_text(encoding="utf-8")
    return texts


def test_every_example_file_is_tested_and_every_tested_file_exists() -> None:
    tested = _example_file_names()
    shipped = {path.name for path in CONFIG_DIR.iterdir() if path.is_file() and path.name != "README.md"}
    assert tested - shipped == set(), f"matrix loads files that are not shipped: {sorted(tested - shipped)}"
    assert shipped - tested == set(), f"shipped files the matrix does not load: {sorted(shipped - tested)}"


def test_guide_names_every_file_and_tested_version() -> None:
    guide = GUIDE.read_text(encoding="utf-8")
    missing_files = sorted(name for name in _example_file_names() if name not in guide)
    assert missing_files == [], f"guide does not name: {missing_files}"
    missing_versions = sorted(image.name for image in ALL_IMAGES if image.version not in guide)
    assert missing_versions == [], f"guide does not give the tested version of: {missing_versions}"
    assert "tests/compat/proxies.py" in guide
    assert "Refreshing the pinned proxy images" in guide


def test_readme_section_links_and_states_required_settings() -> None:
    section = _readme_section()
    assert "docs/reverse-proxy/" in section
    for image in ALL_IMAGES:
        assert image.version in section, f"README section does not name {image.name} {image.version}"
    for needle in ("$http_host", "X-Forwarded-Proto", "ROOT_PATH", "TRUSTED_PROXY_IPS"):
        assert needle in section, f"README section does not mention {needle}"
    for title in SECTION_TITLES:
        assert title in section, f"README section lost the subsection {title!r}"


def test_trust_everything_only_appears_as_a_warning() -> None:
    offenders = [
        f"{name}: {line.strip()}"
        for name, text in _all_doc_texts().items()
        for line in text.splitlines()
        if "TRUSTED_PROXY_IPS=*" in line and not re.search(r"\bnot\b", line, re.IGNORECASE)
    ]
    assert offenders == []


def test_example_files_add_no_trust_settings() -> None:
    offenders = []
    for name in sorted(_example_file_names()):
        for line in (CONFIG_DIR / name).read_text(encoding="utf-8").splitlines():
            code = line.split("#", 1)[0].lower()
            if any(word in code for word in ("insecure", "trusted_proxies", "trustedips")):
                offenders.append(f"{name}: {line.strip()}")
    assert offenders == []


def test_docs_never_suggest_trusting_a_forwarded_host() -> None:
    offenders = []
    for label, text in (("README.md section", _readme_section()), ("docs/reverse-proxy/README.md", _guide_text())):
        for sentence in _sentences(text):
            if "X-Forwarded-Host" in sentence and "ignores" not in sentence and "not trusted" not in sentence:
                offenders.append(f"{label}: {sentence}")
    assert offenders == []


def _guide_text() -> str:
    return GUIDE.read_text(encoding="utf-8")


def _host_rewrite_is_a_documented_setting() -> bool:
    matches = sorted(PROJECT_ROOT.glob(OWNER_DECISIONS_PATTERN))
    if not matches:
        return False
    return "HOST_REWRITE_DEFAULT: document-setting" in matches[0].read_text(encoding="utf-8")


@pytest.mark.parametrize("label", ["README.md section", "docs/reverse-proxy/README.md"])
def test_forbidden_symptom_is_explained_when_confirmed(label: str) -> None:
    if not _host_rewrite_is_a_documented_setting():
        pytest.skip("the owner decision record is not in the tree or does not confirm a documented Host setting")
    text = _readme_section() if label == "README.md section" else _guide_text()
    assert any("Forbidden" in s and "Host" in s for s in _sentences(text)), (
        f"{label} has no sentence naming both 'Forbidden' and the Host header"
    )
