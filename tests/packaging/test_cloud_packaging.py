"""Cloud SDK packaging and build-interpreter preflight regressions."""

from __future__ import annotations

import importlib
import gettext
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest


BUILD_SCRIPTS = (
    "scripts/build_app_nuitka.sh",
    "scripts/build_app_nuitka_for_store.sh",
    "scripts/build_app_dmg.sh",
    "scripts/ci/build_target.sh",
)


@pytest.mark.parametrize("script", BUILD_SCRIPTS)
def test_cloud_packages_in_every_build(script: str) -> None:
    source = Path(script).read_text()
    for package in (
        "dropbox", "stone", "googleapiclient", "google.auth",
        "google_auth_oauthlib", "google_auth_httplib2",
    ):
        assert f"--include-package={package} " in source
    assert "--include-package-data=googleapiclient" in source
    assert "--nofollow-import-to=stone" not in source
    assert source.index("check_cloud_dependencies.py") < source.index("-m nuitka")
    if script.endswith("build_app_nuitka.sh"):
        assert 'conda run -n ATBCmder --no-capture-output python "$PROJECT_ROOT/scripts/check_cloud_dependencies.py" --install' in source
    else:
        interpreter = "PYTHON_BIN" if "/ci/" in script else "VENV_PYTHON"
        assert f'"${interpreter}" "$PROJECT_ROOT/scripts/check_cloud_dependencies.py" --install' in source


def test_preflight_detects_missing_transitive_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    preflight = importlib.import_module("scripts.check_cloud_dependencies")

    def import_module(name: str) -> object:
        if name == "stone.backends.python_rsrc":
            raise ImportError("missing stone runtime")
        return object()

    monkeypatch.setattr(preflight.importlib, "import_module", import_module)
    assert preflight.missing_dependencies() == ["stone"]


@pytest.mark.parametrize("install", [False, True])
def test_healthy_preflight_does_not_install(monkeypatch: pytest.MonkeyPatch, install: bool) -> None:
    preflight = importlib.import_module("scripts.check_cloud_dependencies")
    monkeypatch.setattr(preflight, "missing_dependencies", lambda: [])
    run = Mock()
    monkeypatch.setattr(preflight.subprocess, "run", run)
    assert preflight.main(["--install"] if install else []) == 0
    run.assert_not_called()


def test_check_only_reports_failure_without_installing(monkeypatch: pytest.MonkeyPatch) -> None:
    preflight = importlib.import_module("scripts.check_cloud_dependencies")
    monkeypatch.setattr(preflight, "missing_dependencies", lambda: ["dropbox>=11.36.0"])
    run = Mock()
    monkeypatch.setattr(preflight.subprocess, "run", run)
    assert preflight.main([]) != 0
    run.assert_not_called()


@pytest.mark.parametrize("install_code,check_code,expected,calls", [(1, 0, 1, 1), (0, 1, 1, 2), (0, 0, 0, 2)])
def test_install_and_fresh_verification(
    monkeypatch: pytest.MonkeyPatch, install_code: int, check_code: int,
    expected: int, calls: int,
) -> None:
    preflight = importlib.import_module("scripts.check_cloud_dependencies")
    monkeypatch.setattr(preflight, "missing_dependencies", lambda: ["stone"])
    monkeypatch.setattr(preflight.sys, "executable", "/build env/bin/python")
    run = Mock(side_effect=[subprocess.CompletedProcess([], install_code), subprocess.CompletedProcess([], check_code)])
    monkeypatch.setattr(preflight.subprocess, "run", run)
    assert preflight.main(["--install"]) == expected
    assert run.call_count == calls
    assert run.call_args_list[0].args[0] == ["/build env/bin/python", "-m", "pip", "install", "stone"]
    if calls == 2:
        assert run.call_args_list[1].args[0] == ["/build env/bin/python", str(Path(preflight.__file__).resolve())]


def test_preflight_handles_installer_launch_error(monkeypatch: pytest.MonkeyPatch) -> None:
    preflight = importlib.import_module("scripts.check_cloud_dependencies")
    monkeypatch.setattr(preflight, "missing_dependencies", lambda: ["stone"])
    monkeypatch.setattr(preflight.subprocess, "run", Mock(side_effect=OSError("permission denied")))
    assert preflight.main(["--install"]) != 0


def test_installation_guidance_translated_in_every_locale() -> None:
    locale_dir = Path("src/atbcmder/locale")
    message = "Dropbox support is unavailable in this installation. Please update or reinstall ATBCmder."
    for catalog in locale_dir.glob("*/LC_MESSAGES/atbcmder.mo"):
        with catalog.open("rb") as source:
            translated = gettext.GNUTranslations(source).gettext(message)
        assert translated != message, catalog
        assert "pip install" not in translated, catalog
