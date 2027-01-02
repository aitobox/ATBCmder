"""The ATBOffice engine is bundled without the parts ATBCmder never uses."""
from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

from tests._paths import REPO_ROOT

BUILD_SCRIPTS = (
    "scripts/build_app_nuitka.sh",
    "scripts/build_app_nuitka_for_store.sh",
    "scripts/build_app_dmg.sh",
    "scripts/ci/build_target.sh",
    "scripts/linux/build_nuitka_linux.sh",
)
PRUNE_SCRIPTS = ("scripts/prune_bundle.sh", "scripts/linux/prune_linux_bundle.sh")
EXCLUDES = (
    "atboffice.mcp", "atboffice.ui.shell", "atboffice.ui.dialogs", "atboffice.ui.panes", "atboffice.core.updater",
    "atboffice.modules.writer.dialogs", "atboffice.modules.writer.panes",
    "atboffice.modules.spreadsheet.dialogs", "atboffice.modules.spreadsheet.panes",
    "atboffice.modules.presentation.dialogs", "atboffice.modules.presentation.panes",
    "mcp", "uvicorn", "starlette", "pydantic", "pydantic_core", "rpds",
)
UNWANTED = ("fonts/cjk", "dict", "locale")


def _flags(script: str, option: str) -> set[str]:
    """Values of *option* in the Nuitka command, ignoring comments."""
    lines = (REPO_ROOT / script).read_text(encoding="utf-8").splitlines()
    code = "\n".join(line for line in lines if not line.lstrip().startswith("#"))
    return {value.strip('"') for value in re.findall(rf"{option}=([^\s\\]+)", code)}


def test_every_nuitka_build_is_covered() -> None:
    scripts = {
        str(path.relative_to(REPO_ROOT))
        for path in (REPO_ROOT / "scripts").rglob("*.sh")
        if "-m nuitka \\" in path.read_text(encoding="utf-8")
    }
    assert scripts == set(BUILD_SCRIPTS)


def test_exclude_list_matches_the_engine() -> None:
    embed = pytest.importorskip("atboffice.embed")
    assert embed.NUITKA_EXCLUDES == EXCLUDES


@pytest.mark.parametrize("script", BUILD_SCRIPTS)
def test_build_includes_and_excludes(script: str) -> None:
    assert {"atboffice.embed", "msoffcrypto", "olefile"} <= _flags(script, "--include-package")
    assert "atboffice" not in _flags(script, "--include-package-data")
    excluded = _flags(script, "--nofollow-import-to")
    assert set(EXCLUDES) <= excluded
    # The engine records its undo steps with these.
    assert not {f"atboffice.modules.{kind}.commands" for kind in ("writer", "spreadsheet", "presentation")} & excluded


@pytest.mark.parametrize("script", BUILD_SCRIPTS)
def test_exclusions_spare_the_modules_the_engine_needs(script: str) -> None:
    """An exclusion such as "*.tests" also hits the engine's module for T.TEST."""
    spec = importlib.util.find_spec("atboffice")
    if spec is None or not spec.submodule_search_locations:
        pytest.skip("needs atboffice")
    root = Path(spec.submodule_search_locations[0])
    modules = {
        ".".join(("atboffice", *path.relative_to(root).with_suffix("").parts)).removesuffix(".__init__")
        for path in root.rglob("*.py")
    }
    patterns = _flags(script, "--nofollow-import-to") - set(EXCLUDES)
    hit = {m for m in modules if any(fnmatchcase(m, p) for p in patterns)}
    assert not hit, f"left out of the build: {sorted(hit)}"
    for package in ("numpy.tests", "pandas.core.testing", "anyio.tests"):
        assert any(fnmatchcase(package, p) for p in patterns), package


@pytest.mark.parametrize("script", BUILD_SCRIPTS)
def test_build_takes_the_latin_fonts_only(script: str) -> None:
    text = (REPO_ROOT / script).read_text(encoding="utf-8")
    assert 'for font in "$OFFICE_FONT_DIR"/*.ttf "$OFFICE_FONT_DIR/OFL.txt"; do' in text
    assert '"--include-data-files=$font=atboffice/resources/fonts/$(basename "$font")"' in text
    assert '"${OFFICE_ARGS[@]}"' in text


@pytest.mark.parametrize("script", BUILD_SCRIPTS)
def test_build_preflight_checks_office_dependencies(script: str) -> None:
    text = (REPO_ROOT / script).read_text(encoding="utf-8")
    for dep in ("'atboffice.embed'", "'msoffcrypto'", "'olefile'"):
        assert dep in text, f"{script} missing preflight check for {dep}"


@pytest.mark.parametrize("script", PRUNE_SCRIPTS)
def test_prune_scripts_delete_and_verify(script: str) -> None:
    text = (REPO_ROOT / script).read_text(encoding="utf-8")
    for name in UNWANTED:
        assert f'"$OFFICE_RESOURCES/{name}"' in text
    assert "for unwanted in fonts/cjk dict locale; do" in text
    assert '[ ! -f "$OFFICE_RESOURCES/fonts/Carlito-Regular.ttf" ]' in text


@pytest.fixture(params=PRUNE_SCRIPTS)
def bundle(request: pytest.FixtureRequest, tmp_path: Path) -> tuple[list[str], Path]:
    """A fake bundle with everything ATBOffice ships: (prune command, resources folder)."""
    script = request.param
    if "linux" in script:
        if sys.platform != "linux" or shutil.which("readelf") is None:
            pytest.skip("needs GNU tools")
        root = base = tmp_path / "atbcmder.dist"
        base.mkdir()
        (base / "ATBCmder").write_text("#!/bin/sh\n")
        (base / "ATBCmder").chmod(0o755)
    else:
        root = tmp_path / "ATBCmder.app"
        base = root / "Contents" / "MacOS"
    resources = base / "atboffice" / "resources"
    for name in ("fonts/cjk/Noto.ttf", "dict/en.dic", "locale/de.json", "fonts/Carlito-Regular.ttf"):
        path = resources / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    return ["bash", str(REPO_ROOT / script), str(root)], resources


def test_prune_removes_the_unused_resources(bundle: tuple[list[str], Path]) -> None:
    command, resources = bundle
    subprocess.run(command, check=True, capture_output=True)
    assert not any((resources / name).exists() for name in UNWANTED)
    assert (resources / "fonts" / "Carlito-Regular.ttf").exists()


def test_prune_fails_without_the_latin_fonts(bundle: tuple[list[str], Path]) -> None:
    command, resources = bundle
    (resources / "fonts" / "Carlito-Regular.ttf").unlink()
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0 and "Carlito-Regular.ttf" in result.stderr


def test_dependency_is_pinned_without_the_mcp_extra() -> None:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"atboffice @ git+https://github.com/aitobox/ATBOffice.git@v1.9.0"' in text
    assert "atboffice[" not in text
    for kept in ("python-docx", "python-pptx", "openpyxl"):
        assert f'"{kept}>=' in text
