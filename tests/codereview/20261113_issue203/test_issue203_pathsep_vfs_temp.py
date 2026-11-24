"""Regression tests for issue #203: worker PYTHONPATH separator and new-VFS-file temp dir."""

from __future__ import annotations

from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core import transfer_dispatcher as td
from atbcmder.ui import main_window as mw


def _spawn_env(monkeypatch: pytest.MonkeyPatch, pathsep: str, existing: str | None) -> dict[str, str]:
    """Run ProcessTransferWorker.run() far enough to capture the env passed to Popen."""
    monkeypatch.setattr(td.os, "pathsep", pathsep)
    if existing is None:
        monkeypatch.delenv("PYTHONPATH", raising=False)
    else:
        monkeypatch.setenv("PYTHONPATH", existing)
    captured: dict[str, dict[str, str]] = {}

    def fake_popen(*_args: object, **kwargs: object) -> None:
        captured["env"] = kwargs["env"]  # type: ignore[assignment]
        raise OSError("stop after env capture")

    worker = td.ProcessTransferWorker(sources=["/fake/a"], dest_dir="/fake/dest")
    with patch.object(td.subprocess, "Popen", side_effect=fake_popen):
        worker.run()
    return captured["env"]


@pytest.mark.parametrize("pathsep", [";", ":"])
def test_worker_pythonpath_uses_os_pathsep(monkeypatch: pytest.MonkeyPatch, pathsep: str) -> None:
    env = _spawn_env(monkeypatch, pathsep, existing="EXISTING_DIR")
    parts = env["PYTHONPATH"].split(pathsep)
    assert parts[-1] == "EXISTING_DIR"
    assert len(parts) == 2
    assert Path(parts[0], "atbcmder").is_dir()


def test_worker_pythonpath_without_existing_has_no_separator(monkeypatch: pytest.MonkeyPatch) -> None:
    env = _spawn_env(monkeypatch, ";", existing=None)
    assert ";" not in env["PYTHONPATH"]
    assert Path(env["PYTHONPATH"], "atbcmder").is_dir()


def test_new_vfs_file_temp_is_created_under_vfs_temp_dir(tmp_path: Path) -> None:
    fake_self = SimpleNamespace(
        _show_editor=MagicMock(),
        _upload_vfs_temp=MagicMock(),
        _on_editor_file_saved=MagicMock(),
    )
    fake_self._wire_vfs_editor_temp_lifecycle = MethodType(
        mw.MainWindow._wire_vfs_editor_temp_lifecycle, fake_self
    )
    editor_cls = MagicMock()
    with patch.object(mw, "vfs_temp_dir", return_value=tmp_path), patch.object(mw, "EditorDialog", editor_cls):
        mw.MainWindow._open_new_vfs_editor(fake_self, "vfs://mock://host/dir/new.txt", "new.txt")
    tmp_file = Path(editor_cls.call_args.args[0])
    assert tmp_file.parent == tmp_path
    assert tmp_file.suffix == ".txt"
    assert tmp_file.exists()
