"""Tests for scripts/ci/build_target.sh argument validation and syntax."""
import subprocess
import os
import pytest

SCRIPT_PATH = os.path.abspath("scripts/ci/build_target.sh")

def test_build_target_syntax():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", "-n", SCRIPT_PATH], capture_output=True, text=True)
    assert result.returncode == 0, f"Bash syntax check failed: {result.stderr}"

def test_build_target_missing_args():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Usage:" in result.stderr or "Usage:" in result.stdout

def test_build_target_invalid_type():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH, "invalid_type", "arm64"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Invalid build type" in result.stderr or "Invalid build type" in result.stdout

def test_build_target_invalid_arch():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH, "dmg", "invalid_arch"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Invalid architecture" in result.stderr or "Invalid architecture" in result.stdout


def test_all_build_scripts_include_atbcmder_package():
    """Verify all Nuitka build scripts specify --include-package=atbcmder.
    
    This ensures dynamically/lazily loaded UI dialogs (such as copy_dialog, search_dlg,
    sync_dirs_dlg) and plugin modules are compiled into the standalone app bundle.
    """
    scripts = [
        "scripts/ci/build_target.sh",
        "scripts/build_app_dmg.sh",
        "scripts/build_app_nuitka.sh",
        "scripts/build_app_nuitka_for_store.sh",
    ]
    for script_rel in scripts:
        script_full = os.path.abspath(script_rel)
        assert os.path.exists(script_full), f"Script missing: {script_rel}"
        with open(script_full, "r", encoding="utf-8") as f:
            content = f.read()
        assert "--include-package=atbcmder" in content, (
            f"{script_rel} is missing '--include-package=atbcmder'! "
            "Without it, lazily loaded dialogs like CopyDialog will crash at runtime."
        )
        assert "--include-package=docx" in content, (
            f"{script_rel} is missing '--include-package=docx'! "
            "Without it, Word document viewer will fail in packaged app."
        )
        assert "--include-package=pptx" in content, (
            f"{script_rel} is missing '--include-package=pptx'! "
            "Without it, PowerPoint viewer will fail in packaged app."
        )


def test_macos_build_scripts_lto_and_safe_exclusions() -> None:
    """Verify macOS Nuitka scripts default LTO off, exclude unused heavy modules, and never exclude unittest."""
    scripts = (
        "scripts/ci/build_target.sh",
        "scripts/build_app_nuitka.sh",
        "scripts/build_app_dmg.sh",
        "scripts/build_app_nuitka_for_store.sh",
    )
    expected_flags = (
        '--lto="${NUITKA_LTO:-no}"',
        "--nofollow-import-to=PySide6.QtQml",
        "--nofollow-import-to=PySide6.QtQuick",
        "--nofollow-import-to=PySide6.QtQuickWidgets",
        "--nofollow-import-to=PySide6.Qt3DCore",
        "--nofollow-import-to=PySide6.Qt3DRender",
        "--nofollow-import-to=PySide6.QtCharts",
        "--nofollow-import-to=PySide6.QtDesigner",
        "--nofollow-import-to=PySide6.QtSql",
        "--nofollow-import-to=PySide6.QtTest",
        "--nofollow-import-to=tkinter",
        "--nofollow-import-to=_tkinter",
        "--nofollow-import-to=PIL.ImageTk",
        "--nofollow-import-to=PIL._tkinter_finder",
        "--nofollow-import-to=hypothesis",
        "--nofollow-import-to=ruff",
        "--nofollow-import-to=pyright",
    )
    for script_rel in scripts:
        content = open(os.path.abspath(script_rel), "r", encoding="utf-8").read()
        for flag in expected_flags:
            assert flag in content, f"{script_rel} missing {flag}"
        assert "--nofollow-import-to=unittest" not in content, (
            f"{script_rel} must NEVER exclude unittest"
        )


