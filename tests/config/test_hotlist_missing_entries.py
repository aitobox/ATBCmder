"""find_missing_hotlist_items: which Directory Hotlist entries point nowhere (#321)."""
from __future__ import annotations

from pathlib import Path

import pytest

from atbcmder.core.hotlist_config import find_missing_hotlist_items


def test_only_missing_local_folders_are_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOTLIST_TEST_DIR", str(tmp_path))
    existing = {"name": "here", "path": str(tmp_path)}
    via_env = {"name": "env", "path": "$HOTLIST_TEST_DIR"}
    missing = {"name": "gone", "path": str(tmp_path / "nope")}
    network = {"name": "server", "path": "vfs://sftp://host/dir"}
    unresolved = {"name": "dc", "path": "%COMMANDER_PATH%/plugins"}
    a_file = tmp_path / "file.txt"
    a_file.write_text("x")
    not_a_folder = {"name": "file", "path": str(a_file)}
    items = [existing, via_env, missing, network, unresolved, not_a_folder, {"name": "blank", "path": ""}, "junk"]
    assert find_missing_hotlist_items(items) == [missing, not_a_folder]


def test_empty_hotlist_has_nothing_missing() -> None:
    assert find_missing_hotlist_items([]) == []
