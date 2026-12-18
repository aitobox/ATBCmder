"""Repository documentation hygiene checks for open-source readiness."""

from __future__ import annotations

import re
from pathlib import Path

from tests._paths import REPO_ROOT

REQUIRED_DOCS = (
    "LICENSE",
    "README.md",
    "AGENTS.md",
    "docs/build.md",
    "docs/LICENSE-COMMERCIAL.md",
    "docs/CONTRIBUTING.md",
)

REMOVED_PATHS = (
    "BUILD.md",
    "docs/build_and_release.md",
    "packaging/linux/EULA.txt",
    "docs/superpowers",
    "docs/reviews",
    "docs/tasks",
    "docs/codereview",
    "docs/wiki",
    "docs/adr",
    "docs/feature_gap_analysis.md",
    ".codex",
    "opencode.json",
    "environment.yml",
    "certs/ATBCmder_MAC_Profile.provisionprofile",
)

ENGLISH_ONLY_DOCS = (
    "README.md",
    "AGENTS.md",
    "docs/build.md",
    "docs/LICENSE-COMMERCIAL.md",
    "docs/CONTRIBUTING.md",
)

LINK_CHECK_DOCS = (
    "README.md",
    "docs/build.md",
    "docs/LICENSE-COMMERCIAL.md",
    "docs/CONTRIBUTING.md",
)

DOUBLECMD_RE = re.compile(r"double\s*cmd|double\s*commander", re.IGNORECASE)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)\)")


def test_required_open_source_docs_exist() -> None:
    """Verify core dual-license, build, and contributor docs are present."""
    missing = [rel for rel in REQUIRED_DOCS if not (REPO_ROOT / rel).is_file()]
    assert missing == [], f"Missing required open-source docs: {missing}"


def test_removed_internal_and_duplicate_docs_do_not_exist() -> None:
    """Verify superseded build docs, EULA draft, and internal process dirs are removed."""
    present = [rel for rel in REMOVED_PATHS if (REPO_ROOT / rel).exists()]
    assert present == [], f"Unexpected legacy paths still present: {present}"


def test_no_doublecmd_brand_references_in_docs_or_release_notes() -> None:
    """Ensure public docs, AGENTS.md, and release notes carry no legacy brand mentions."""
    guide_root = REPO_ROOT / "docs" / "guide"
    candidates: list[Path] = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "AGENTS.md",
        *(
            path
            for path in sorted((REPO_ROOT / "docs").rglob("*.md"))
            if not path.is_relative_to(guide_root)
        ),
        *sorted((REPO_ROOT / "src" / "atbcmder" / "resources" / "release").glob("ReleaseNote_*.md")),
    ]
    offenders: list[str] = []
    for path in candidates:
        text = path.read_text(encoding="utf-8", errors="ignore")
        if DOUBLECMD_RE.search(text):
            offenders.append(path.relative_to(REPO_ROOT).as_posix())
    assert offenders == [], f"Legacy brand reference found in: {offenders}"


def test_core_docs_are_english_only() -> None:
    """Verify core repository docs contain no CJK text."""
    offenders: list[str] = []
    for rel in ENGLISH_ONLY_DOCS:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        if CJK_RE.search(text):
            offenders.append(rel)
    assert offenders == [], f"Unexpected CJK characters found in: {offenders}"


def test_relative_markdown_links_resolve_to_existing_targets() -> None:
    """Verify every relative link in core docs points to an existing file or directory."""
    broken: list[str] = []
    for rel in LINK_CHECK_DOCS:
        doc_path = REPO_ROOT / rel
        text = doc_path.read_text(encoding="utf-8")
        for match in MARKDOWN_LINK_RE.finditer(text):
            target = match.group(1)
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_path = target.split("#", 1)[0]
            if not target_path:
                continue
            resolved = (doc_path.parent / target_path).resolve()
            if not resolved.exists():
                broken.append(f"{rel} -> {target}")
    assert broken == [], f"Broken relative Markdown links: {broken}"
