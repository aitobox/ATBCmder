"""Guards the layout of the test suite itself (issue #253).

The suite is organised by functional domain (see ``tests/README.md``). These checks stop it
from sliding back into date- or issue-named buckets, flat root files and path hacks.
"""

from __future__ import annotations

import re

import pytest

from tests._paths import TESTS_ROOT

DOMAINS = frozenset({
    "core", "config", "panels", "vfs", "archive", "viewer", "search",
    "system_tools", "theme", "i18n", "platform", "tutorial", "packaging",
})

# Files allowed directly under tests/. Hidden entries (.gitignore, .DS_Store, .pytest_cache,
# .test_config), caches and the fixture scratch dir are ignored.
ROOT_FILES = frozenset({"__init__.py", "_paths.py", "_platform.py", "_strategies.py", "conftest.py", "README.md"})
IGNORED_ROOT_DIRS = frozenset({"__pycache__", "tmp"})


def _ignored_root_entry(name: str) -> bool:
    return name.startswith(".") or name in IGNORED_ROOT_DIRS

# Batch, issue, review and audit-bucket names (#253, #315). Name a test after its feature.
CATCH_ALL_NAME = re.compile(
    r"^test_(batch\d|issue_?\d|p\d_|fix|scratch|category\d|post_\d)"
    r"|^test_\w*(batch\d|_review_|option_[a-z]\b|option_[a-z]_)"
)

# A bare ``__file__`` (not ``some_module.__file__``) ties a test to its directory depth.
BARE_FILE = re.compile(r"(?<![\w.])__file__\b")
CROSS_TEST_IMPORT = re.compile(r"^\s*(?:from|import)\s+tests\.(?:\w+\.)?test_\w*", re.M)
_SELF = "packaging/test_test_suite_hygiene.py"  # mentions the patterns it forbids


def _test_files() -> list[str]:
    return sorted(
        p.relative_to(TESTS_ROOT).as_posix()
        for p in TESTS_ROOT.rglob("*.py")
        if "__pycache__" not in p.parts and not _ignored_root_entry(p.parts[len(TESTS_ROOT.parts)])
    )


def test_no_legacy_directories() -> None:
    for name in ("codereview", "ui"):
        assert not (TESTS_ROOT / name).exists(), f"tests/{name}/ was retired; use a domain package"


def test_root_contains_only_infrastructure() -> None:
    unexpected = sorted(
        p.name for p in TESTS_ROOT.iterdir()
        if p.name not in ROOT_FILES | DOMAINS and not _ignored_root_entry(p.name)
    )
    assert not unexpected, f"move these into a domain package: {unexpected}"


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_domain_is_a_package(domain: str) -> None:
    assert (TESTS_ROOT / domain / "__init__.py").is_file()


def test_every_test_module_lives_in_a_domain() -> None:
    misplaced = [
        rel for rel in _test_files()
        if rel.rsplit("/", 1)[-1].startswith("test_")
        and (rel.count("/") != 1 or rel.split("/")[0] not in DOMAINS)
    ]
    assert not misplaced, f"test modules must be tests/<domain>/test_*.py: {misplaced}"


def test_no_catch_all_files() -> None:
    catch_all = sorted(rel for rel in _test_files() if CATCH_ALL_NAME.match(rel.rsplit("/", 1)[-1]))
    assert not catch_all, f"name tests after the feature they cover, not a batch/issue/review: {catch_all}"


def test_no_file_relative_repo_paths() -> None:
    offenders = [
        rel for rel in _test_files()
        if rel not in {"_paths.py", _SELF} and BARE_FILE.search((TESTS_ROOT / rel).read_text(encoding="utf-8"))
    ]
    assert not offenders, f"use tests._paths constants instead of __file__: {offenders}"


def test_no_cross_test_module_imports() -> None:
    offenders = [
        rel for rel in _test_files()
        if CROSS_TEST_IMPORT.search((TESTS_ROOT / rel).read_text(encoding="utf-8"))
    ]
    assert not offenders, f"share fakes via a _helpers.py module, not test_*.py imports: {offenders}"
