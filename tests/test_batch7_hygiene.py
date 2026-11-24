"""Hygiene tests for the scripts/ directory after Batch 7 cleanup."""

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"

CRITICAL_SCRIPTS = (
    "patch_itms_services.py",
    "sync_catalogs.py",
    "compile_mo.py",
    "extract_strings.py",
    "manage_version.py",
    "package_metadata.py",
    "build_atbsys_bridge.py",
    "check_cloud_dependencies.py",
)


def test_no_obsolete_adhoc_scripts_remain() -> None:
    """Verify no ad-hoc fix*, patch* (except patch_itms_services.py), or test_* scripts exist."""
    entries = {p.name for p in SCRIPTS_DIR.iterdir()}

    obsolete_fix = sorted(name for name in entries if name.startswith("fix") and name.endswith(".py"))
    assert obsolete_fix == [], f"Unexpected ad-hoc fix scripts remain: {obsolete_fix}"

    obsolete_patch = sorted(
        name
        for name in entries
        if name.startswith("patch") and name.endswith(".py") and name != "patch_itms_services.py"
    )
    assert obsolete_patch == [], f"Unexpected ad-hoc patch scripts remain: {obsolete_patch}"

    obsolete_test = sorted(name for name in entries if name.startswith("test_") and name.endswith(".py"))
    assert obsolete_test == [], f"Unexpected ad-hoc test scripts remain: {obsolete_test}"


def test_critical_build_and_i18n_scripts_exist() -> None:
    """Verify all critical build, packaging, and i18n scripts are preserved."""
    missing = [name for name in CRITICAL_SCRIPTS if not (SCRIPTS_DIR / name).is_file()]
    assert missing == [], f"Missing critical scripts: {missing}"


def test_kept_scripts_have_valid_python_syntax() -> None:
    """Verify every kept Python file in scripts/ parses cleanly."""
    py_files = sorted(SCRIPTS_DIR.rglob("*.py"))
    assert py_files, "Expected kept Python files in scripts/"
    for py_file in py_files:
        source = py_file.read_text(encoding="utf-8")
        ast.parse(source, filename=str(py_file))
