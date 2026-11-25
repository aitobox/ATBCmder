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
ROOT_FILES = frozenset({"__init__.py", "_paths.py", "conftest.py", "README.md"})
IGNORED_ROOT_DIRS = frozenset({"__pycache__", "tmp"})


def _ignored_root_entry(name: str) -> bool:
    return name.startswith(".") or name in IGNORED_ROOT_DIRS

# Catch-all review/batch files that predate the domain layout. Phase 3 of #253 splits them
# into feature tests; this list may only shrink. Never add a new entry.
LEGACY_CATCH_ALL = frozenset({
    "core/test_batch1_local_transfer.py",
    "core/test_batch3_core_misc.py",
    "core/test_batch3_core_ops.py",
    "core/test_batch7_core_hygiene.py",
    "core/test_batch8_option_a.py",
    "core/test_issue201_small_fixes.py",
    "core/test_issue234_robustness.py",
    "core/test_p0_file_ops_and_threads.py",
    "core/test_p1_core_i18n_ui.py",
    "core/test_post_2_3_9_review_fixes.py",
    "config/test_batch1_sec_config.py",
    "config/test_batch5_opts_net.py",
    "panels/test_batch5_dialogs.py",
    "panels/test_batch5_main_cmds.py",
    "panels/test_batch5_main_core.py",
    "panels/test_batch6_cmds.py",
    "panels/test_issue_165_post_split_polish.py",
    "vfs/test_batch1_vfs_stream.py",
    "vfs/test_batch3_vfs_conn.py",
    "vfs/test_batch3_vfs_proto.py",
    "vfs/test_p0_security_and_vfs.py",
    "archive/test_batch2_fs_7z.py",
    "archive/test_batch2_split_qv.py",
    "viewer/test_batch2_viewer.py",
    "viewer/test_batch4_editors.py",
    "viewer/test_batch4_viewer_media.py",
    "viewer/test_batch4_viewer_text.py",
    "viewer/test_batch9_perf_viewer.py",
    "system_tools/test_batch4_sys_tools.py",
    "system_tools/test_batch7_qt_warnings.py",
    "i18n/test_batch10_ui_i18n.py",
    "i18n/test_batch6_i18n_catalogs.py",
    "i18n/test_batch6_i18n_src.py",
    "packaging/test_batch6_ci_pkg.py",
    "packaging/test_batch7_hygiene.py",
})
CATCH_ALL_NAME = re.compile(r"^test_(batch\d|issue_?\d|p\d_|fix|scratch|category\d|post_\d)")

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


def test_no_new_catch_all_files() -> None:
    catch_all = {rel for rel in _test_files() if CATCH_ALL_NAME.match(rel.rsplit("/", 1)[-1])}
    new = sorted(catch_all - LEGACY_CATCH_ALL)
    assert not new, f"name tests after the feature they cover, not a batch/issue/review: {new}"


def test_legacy_catch_all_list_is_current() -> None:
    gone = sorted(rel for rel in LEGACY_CATCH_ALL if not (TESTS_ROOT / rel).is_file())
    assert not gone, f"remove split/deleted files from LEGACY_CATCH_ALL: {gone}"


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
