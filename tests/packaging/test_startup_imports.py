"""Guardrails for startup cost: heavy optional dependencies must load lazily."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from atbcmder.core.semantic_templates import SemanticTemplateCatalog
from atbcmder.utils import drive_utils
from atbcmder.vfs import registry
from tests._paths import REPO_ROOT


SRC_DIR = REPO_ROOT / "src"

# Each of these costs tens of MB of RSS and/or >0.1 s when imported.
LAZY_MODULES = ("pynput", "dropbox", "googleapiclient", "paramiko", "keyring", "pygments")


def test_main_window_import_does_not_load_heavy_dependencies(tmp_path: Path) -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_DIR)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["ATBCMDER_CONFIG_PATH"] = str(tmp_path / "cfg")
    code = (
        "import json, sys\n"
        "import atbcmder.ui.main_window\n"
        f"print(json.dumps([m for m in {LAZY_MODULES!r} if m in sys.modules]))\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120,
    )
    assert out.returncode == 0, out.stderr
    loaded = json.loads(out.stdout.strip().splitlines()[-1])
    assert loaded == []


def test_registry_lists_builtin_schemes_without_importing() -> None:
    schemes = registry.list_schemes()
    for scheme in ("sftp", "ftp", "ftps", "smb", "webdav", "webdavs", "gdrive", "dropbox"):
        assert scheme in schemes


def test_registry_loads_driver_on_first_request() -> None:
    from atbcmder.vfs.sftp_vfs import SFTPVFS

    assert registry.get_driver("SFTP") is SFTPVFS
    assert registry.get_driver("sftp") is SFTPVFS


def test_registry_unknown_scheme_returns_none() -> None:
    assert registry.get_driver("gopher") is None


def test_registry_explicit_registration_takes_priority() -> None:
    class _Fake:  # minimal stand-in; registry stores classes opaquely
        pass

    original = registry.get_driver("webdav")
    try:
        registry.register_driver("webdav", _Fake)  # type: ignore[arg-type]
        assert registry.get_driver("webdav") is _Fake
    finally:
        registry.register_driver("webdav", original)  # type: ignore[arg-type]


def test_deferred_catalog_loads_on_first_use() -> None:
    catalog = SemanticTemplateCatalog(watch=False, defer_load=True)
    assert catalog.definitions == {}

    assert catalog.action_for_text("请选择所有大于1MB的文件") == "selection.replace"
    assert len(catalog.definitions) >= 90
    # Parsed gettext catalogs are released once the indexes are built.
    assert catalog._translations == {}


def test_volume_display_name_is_memoized_and_clearable(monkeypatch) -> None:
    calls: list[str] = []

    class _FakeManager:
        def displayNameAtPath_(self, path: str) -> str:
            calls.append(path)
            return "Disk"

    class _FakeNSFileManager:
        @staticmethod
        def defaultManager() -> _FakeManager:
            return _FakeManager()

    fake_foundation = type(sys)("Foundation")
    fake_foundation.NSFileManager = _FakeNSFileManager  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "Foundation", fake_foundation)
    drive_utils.clear_drive_cache()

    assert drive_utils._cocoa_display_name("/Volumes/X") == "Disk"
    assert drive_utils._cocoa_display_name("/Volumes/X") == "Disk"
    assert calls == ["/Volumes/X"]

    drive_utils.clear_drive_cache()
    drive_utils._cocoa_display_name("/Volumes/X")
    assert calls == ["/Volumes/X", "/Volumes/X"]

    # Entries expire after the TTL.
    monkeypatch.setattr(drive_utils, "_DISPLAY_NAME_TTL", -1.0)
    drive_utils._cocoa_display_name("/Volumes/X")
    assert len(calls) == 3
    drive_utils.clear_drive_cache()
