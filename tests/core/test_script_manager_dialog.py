"""Script Manager dialog and the Lua script commands (#324)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.cmd_registry import reset_registry
from atbcmder.core.session_manager import SessionManager
from atbcmder.scripting.lua_engine import LuaEngine
from atbcmder.scripting.script_manager import ScriptManager
from atbcmder.scripting.script_runner import ScriptRunner
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.script_manager_dialog import ScriptManagerDialog

needs_lupa = pytest.mark.skipif(not LuaEngine.is_available(), reason="lupa not installed")
DLG = "atbcmder.ui.script_manager_dialog"
CMDS = "atbcmder.ui.main_window_scripts"


@pytest.fixture
def scripts_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "scripts"
    folder.mkdir()
    monkeypatch.setattr(ScriptManager, "scripts_dir", property(lambda self: folder))
    return folder


@pytest.fixture
def window(qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(SessionManager, "load", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_check_for_updates_on_startup", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_update_global_hotkey_status", lambda *a, **kw: None)
    reset_registry()
    win = MainWindow()
    qtbot.addWidget(win)
    win._skip_app_quit = True
    win.left_panel.current_model().navigate_to(str(work))
    qtbot.waitUntil(lambda: not win.left_panel.current_model().is_loading, timeout=5000)
    win._set_active_panel(win.left_panel)
    yield win
    win._stop_script_runs()
    reset_registry()


def _wait_runs(qtbot, win: MainWindow) -> None:
    qtbot.waitUntil(lambda: not win.__dict__.get("_script_runs"), timeout=5000)


def test_script_commands_are_implemented(window: MainWindow) -> None:
    for cmd in ("cm_ScriptManager", "cm_RunScript", "cm_EditScript", "cm_ExecuteScript"):
        assert window.command_registry.get_info(cmd).status == "implemented", cmd


def test_dialog_lists_scripts_with_descriptions(qtbot, window: MainWindow, scripts_dir: Path) -> None:
    (scripts_dir / "b.lua").write_text("-- @description = Second\nreturn 1\n")
    (scripts_dir / "a.lua").write_text("-- @description = First\nreturn 1\n")
    (scripts_dir / "notes.txt").write_text("ignored")
    dlg = ScriptManagerDialog(window)
    qtbot.addWidget(dlg)
    rows = [(dlg.table.item(r, 0).text(), dlg.table.item(r, 1).text()) for r in range(dlg.table.rowCount())]
    assert rows == [("a", "First"), ("b", "Second")]
    assert dlg.selected_script().name == "a"
    assert dlg._empty.isHidden()


def test_empty_folder_shows_hint_and_disables_actions(qtbot, window: MainWindow, scripts_dir: Path) -> None:
    dlg = ScriptManagerDialog(window)
    qtbot.addWidget(dlg)
    assert not dlg._empty.isHidden()
    assert str(scripts_dir) in dlg._empty.text()
    assert not dlg.run_btn.isEnabled() and not dlg.edit_btn.isEnabled() and not dlg.delete_btn.isEnabled()


def test_new_script_creates_file_and_opens_editor(qtbot, window: MainWindow, scripts_dir: Path) -> None:
    dlg = ScriptManagerDialog(window)
    qtbot.addWidget(dlg)
    with (
        patch(f"{DLG}.QInputDialog.getText", return_value=("tidy.lua", True)),
        patch.object(MainWindow, "_open_editor") as open_editor,
    ):
        dlg._on_new()
    assert (scripts_dir / "tidy.lua").is_file()
    open_editor.assert_called_once_with(str((scripts_dir / "tidy.lua").resolve()))
    assert dlg.selected_script().name == "tidy"


def test_new_script_rejects_a_duplicate_or_bad_name(qtbot, window: MainWindow, scripts_dir: Path) -> None:
    (scripts_dir / "dup.lua").write_text("return 1")
    dlg = ScriptManagerDialog(window)
    qtbot.addWidget(dlg)
    for name in ("dup", "../evil"):
        with (
            patch(f"{DLG}.QInputDialog.getText", return_value=(name, True)),
            patch(f"{DLG}.QMessageBox.warning") as warning,
        ):
            dlg._on_new()
        warning.assert_called_once()
    assert not (scripts_dir.parent / "evil.lua").exists()


def test_delete_moves_the_script_to_the_trash_after_confirmation(qtbot, window: MainWindow, scripts_dir: Path) -> None:
    script = scripts_dir / "old.lua"
    script.write_text("return 1")
    dlg = ScriptManagerDialog(window)
    qtbot.addWidget(dlg)
    with (
        patch(f"{DLG}.QMessageBox.question", return_value=QMessageBox.StandardButton.No),
        patch("atbcmder.platform.macos.send_to_trash") as trash,
    ):
        dlg._on_delete()
    trash.assert_not_called()

    def fake_trash(path: str) -> None:
        Path(path).unlink()

    with (
        patch(f"{DLG}.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes),
        patch("atbcmder.platform.macos.send_to_trash", side_effect=fake_trash) as trash,
    ):
        dlg._on_delete()
    trash.assert_called_once_with(str(script))
    assert dlg.table.rowCount() == 0


def test_delete_reports_a_trash_failure(qtbot, window: MainWindow, scripts_dir: Path) -> None:
    (scripts_dir / "stuck.lua").write_text("return 1")
    dlg = ScriptManagerDialog(window)
    qtbot.addWidget(dlg)
    with (
        patch(f"{DLG}.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes),
        patch("atbcmder.platform.macos.send_to_trash", side_effect=OSError("busy")),
        patch(f"{DLG}.QMessageBox.warning") as warning,
    ):
        dlg._on_delete()
    assert "busy" in warning.call_args.args[2]
    assert dlg.table.rowCount() == 1


def test_execute_script_reports_a_missing_file(window: MainWindow, tmp_path: Path) -> None:
    with patch(f"{CMDS}.QMessageBox.warning") as warning, patch.object(MainWindow, "run_lua_script") as run:
        window.command_registry.execute("cm_ExecuteScript", str(tmp_path / "nope.lua"))
    run.assert_not_called()
    assert "nope.lua" in warning.call_args.args[2]


def test_execute_script_without_parameters_asks_for_a_file(window: MainWindow) -> None:
    with patch.object(MainWindow, "cmd_RunScript") as run_script:
        window.cmd_ExecuteScript()
    run_script.assert_called_once()


@needs_lupa
def test_script_sees_panel_and_arguments_and_shows_output(qtbot, window: MainWindow, tmp_path: Path) -> None:
    script = tmp_path / "hello.lua"
    script.write_text('DC.ShowMessage(DC.GetCurrentPath() .. "|" .. arg[1] .. "|" .. arg[2])\n')
    work = window.left_panel.current_model().current_path
    with patch(f"{DLG}.QMessageBox.information") as info:
        window.command_registry.execute("cm_ExecuteScript", str(script), "one", "two")
        _wait_runs(qtbot, window)
    assert info.call_args.args[2] == f"{work}|one|two"


@needs_lupa
def test_script_set_panel_navigates_the_active_panel(qtbot, window: MainWindow, tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    script = tmp_path / "go.lua"
    script.write_text(f'DC.SetPanel("{target}")\n')
    with patch.object(window.left_panel.current_model(), "navigate_to") as navigate_to:
        window.run_lua_script(str(script))
        _wait_runs(qtbot, window)
    navigate_to.assert_called_once_with(str(target))


@needs_lupa
def test_script_error_is_reported(qtbot, window: MainWindow, tmp_path: Path) -> None:
    script = tmp_path / "bad.lua"
    script.write_text('error("boom")\n')
    with patch(f"{DLG}.QMessageBox.warning") as warning:
        window.run_lua_script(str(script))
        _wait_runs(qtbot, window)
    assert "boom" in warning.call_args.args[2]


@needs_lupa
def test_stopping_a_long_script_cancels_it(qtbot, window: MainWindow, tmp_path: Path) -> None:
    script = tmp_path / "loop.lua"
    script.write_text("while true do end\n")
    with patch(f"{DLG}.QMessageBox.warning") as warning:
        run = window.run_lua_script(str(script))
        qtbot.waitUntil(lambda: run.is_running, timeout=5000)
        run.cancel()
        _wait_runs(qtbot, window)
    warning.assert_not_called()


def test_unreadable_script_is_reported(window: MainWindow, tmp_path: Path) -> None:
    with patch(f"{CMDS}.QMessageBox.warning") as warning:
        assert window.run_lua_script(str(tmp_path / "missing.lua")) is None
    warning.assert_called_once()


@needs_lupa
def test_runner_passes_arguments_as_the_arg_table(qtbot) -> None:
    runner = ScriptRunner("return #arg .. arg[1]", args=["x", "y"])
    with qtbot.waitSignal(runner.finished_ok, timeout=5000) as blocker:
        runner.start()
    runner.wait()
    assert blocker.args == ["2x"]
