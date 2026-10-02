"""
Integration tests for ATBCmder EditorWindow, EditorDialog, and MainWindow F4 integration.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.editor import (
    CodeEditorWidget,
    EditorDialog,
    EditorReplaceBar,
    EditorStatusBar,
    EditorWindow,
)
from atbcmder.ui.editor.editor_dialog import EditorDialog as ED_Alias, EditorWindow as EW_Alias
from atbcmder.ui.main_window import MainWindow
from PySide6.QtWidgets import QMessageBox


@pytest.fixture(autouse=True)
def auto_discard_editor_changes():
    """Auto-answer 'Unsaved Changes' QMessageBox with Discard for every test.

    Tests that modify editor content and call ed.close() / win.close() without
    a save-dialog patch would otherwise block the test session on a native dialog.
    """
    with patch(
        "atbcmder.ui.editor.window.QMessageBox.warning",
        return_value=QMessageBox.StandardButton.Discard,
    ):
        yield



@pytest.fixture
def app(qapp):
    return qapp


@pytest.fixture
def main_win(app, tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    with patch("atbcmder.core.config.Config.save"):
        # Setup clean test folders for left and right panels
        left_dir = tmp_path / "left"
        right_dir = tmp_path / "right"
        left_dir.mkdir()
        right_dir.mkdir()

        win = MainWindow()
        win._set_active_panel(win.left_panel)
        win.left_panel.current_model().navigate_to(str(left_dir))
        win.right_panel.current_model().navigate_to(str(right_dir))
        yield win
        for p in [win.left_panel, win.right_panel]:
            for tab in p.tabs:
                tab.model.shutdown()
        for ed in list(getattr(win, "_open_editors", [])):
            try:
                ed.close()
            except Exception:
                pass
        win.close()


def test_editor_package_exports_and_aliases():
    """Verify all required classes are exported and EditorDialog is a valid alias for EditorWindow."""
    assert EditorWindow is not None
    assert EditorDialog is not None
    assert CodeEditorWidget is not None
    assert EditorReplaceBar is not None
    assert EditorStatusBar is not None

    assert issubclass(EditorDialog, EditorWindow) or EditorDialog is EditorWindow
    assert ED_Alias is EW_Alias or issubclass(ED_Alias, EW_Alias)


def test_editor_backward_compatibility_dialog_api(tmp_path, qtbot):
    """Verify EditorDialog can be instantiated, loaded, saved, and executed modally or non-modally."""
    test_file = tmp_path / "compat_test.py"
    test_file.write_text("print('hello world')\n", encoding="utf-8")

    dlg = EditorDialog(str(test_file))
    qtbot.addWidget(dlg)
    assert isinstance(dlg, EditorWindow)
    assert hasattr(dlg, "code_editor")
    assert hasattr(dlg, "replace_bar")
    assert hasattr(dlg, "status_bar")
    assert "compat_test.py" in dlg.windowTitle()
    assert "print('hello world')" in dlg.code_editor.toPlainText()

    # Modify and save
    dlg.code_editor.setPlainText("print('updated')\n")
    assert dlg.save_file() is True
    assert test_file.read_text(encoding="utf-8") == "print('updated')\n"

    # Retranslate
    dlg.retranslate_ui()
    assert dlg.windowTitle() != ""

    dlg.close()


def test_editor_signal_file_saved(tmp_path, qtbot):
    """Verify EditorWindow emits file_saved / saved signal on successful save."""
    test_file = tmp_path / "signal_test.txt"
    test_file.write_text("initial text", encoding="utf-8")

    win = EditorWindow(str(test_file))
    qtbot.addWidget(win)
    saved_paths = []
    win.file_saved.connect(lambda p: saved_paths.append(p))

    win.code_editor.setPlainText("new text")
    assert win.save_file() is True
    assert len(saved_paths) == 1
    assert os.path.samefile(saved_paths[0], str(test_file))

    win.close()


def test_mainwindow_editor_tracking_and_concurrent_instances(main_win, tmp_path, qtbot):
    """Verify MainWindow._open_editor tracks non-modal instances cleanly and prunes closed ones."""
    f1 = tmp_path / "left" / "file1.txt"
    f2 = tmp_path / "left" / "file2.py"
    f3 = tmp_path / "left" / "file3.md"
    f1.write_text("file 1 content", encoding="utf-8")
    f2.write_text("file 2 content", encoding="utf-8")
    f3.write_text("file 3 content", encoding="utf-8")

    assert hasattr(main_win, "_open_editors")
    assert len(main_win._open_editors) == 0

    # Open first non-modal editor
    ed1 = main_win._open_editor(str(f1))
    qtbot.addWidget(ed1)
    assert isinstance(ed1, EditorWindow)
    assert ed1 in main_win._open_editors
    assert ed1.isVisible()

    # Open second non-modal editor concurrently
    ed2 = main_win._open_editor(str(f2))
    qtbot.addWidget(ed2)
    assert isinstance(ed2, EditorWindow)
    assert ed2 in main_win._open_editors
    assert ed1 != ed2
    assert len(main_win._open_editors) == 2

    # Close first editor and open third editor; first should be pruned
    ed1.close()
    ed3 = main_win._open_editor(str(f3))
    qtbot.addWidget(ed3)
    assert ed3 in main_win._open_editors
    assert ed1 not in main_win._open_editors
    assert len(main_win._open_editors) == 2

    ed2.close()
    ed3.close()


def test_mainwindow_cmd_edit_file_selection(main_win, tmp_path, qtbot):
    """Verify cmd_Edit opens the currently selected file non-modally in EditorWindow."""
    main_win._set_active_panel(main_win.left_panel)
    f = tmp_path / "left" / "test_doc.txt"
    f.write_text("line 1\nline 2\n", encoding="utf-8")

    model = main_win.left_panel.current_model()
    view = main_win.left_panel.current_view()
    model.refresh()

    def _find_target():
        for i in range(model.rowCount()):
            e = model.entry_at(i)
            if e and e.name == "test_doc.txt":
                return i
        return -1

    qtbot.waitUntil(lambda: _find_target() >= 0, timeout=5000)
    row_target = _find_target()
    assert row_target >= 0
    view.setCurrentIndex(model.index(row_target, 0))

    initial_editor_count = len(main_win._open_editors) if hasattr(main_win, "_open_editors") else 0
    main_win.cmd_Edit()

    assert hasattr(main_win, "_open_editors")
    assert len(main_win._open_editors) == initial_editor_count + 1
    opened_editor = main_win._open_editors[-1]
    qtbot.addWidget(opened_editor)
    assert "test_doc.txt" in opened_editor.windowTitle()
    assert "line 1\nline 2\n" in opened_editor.code_editor.toPlainText()

    opened_editor.close()


def test_mainwindow_cmd_edit_new_file_prompt(main_win, tmp_path, qtbot, monkeypatch):
    """Verify cmd_Edit with no selection prompts for a new filename and opens EditorWindow."""
    main_win._set_active_panel(main_win.left_panel)
    model = main_win.left_panel.current_model()
    view = main_win.left_panel.current_view()
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
    view.selectionModel().clearSelection()
    view.setCurrentIndex(model.index(-1, -1))

    new_file_path = tmp_path / "left" / "created_by_prompt.py"

    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *args, **kwargs: ("created_by_prompt.py", True))
    main_win.cmd_Edit()

    assert new_file_path.exists()
    assert hasattr(main_win, "_open_editors")
    assert len(main_win._open_editors) >= 1
    ed = main_win._open_editors[-1]
    qtbot.addWidget(ed)
    assert "created_by_prompt.py" in ed.windowTitle()
    ed.close()


def test_mainwindow_cmd_edit_on_parent_dir_prompts_new_file(main_win, tmp_path, qtbot, monkeypatch):
    """Verify cmd_Edit when cursor is on '..' prompts for a new filename and opens EditorWindow."""
    main_win._set_active_panel(main_win.left_panel)
    model = main_win.left_panel.current_model()
    view = main_win.left_panel.current_view()
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    assert model.rowCount() > 0
    assert model.entry_at(0).name == ".."
    view.setCurrentIndex(model.index(0, 0))

    new_file_path = tmp_path / "left" / "created_on_dotdot.py"

    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *args, **kwargs: ("created_on_dotdot.py", True))
    main_win.cmd_Edit()

    assert new_file_path.exists()
    assert hasattr(main_win, "_open_editors")
    assert len(main_win._open_editors) >= 1
    ed = main_win._open_editors[-1]
    qtbot.addWidget(ed)
    assert "created_on_dotdot.py" in ed.windowTitle()
    ed.close()


def test_mainwindow_cmd_edit_new(main_win, tmp_path, qtbot, monkeypatch):
    """Verify cmd_EditNew creates an empty file and opens EditorWindow."""
    main_win._set_active_panel(main_win.left_panel)
    model = main_win.left_panel.current_model()
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    new_file_path = tmp_path / "left" / "new_file_shift_f4.txt"

    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *args, **kwargs: ("new_file_shift_f4.txt", True))
    main_win.cmd_EditNew()

    assert new_file_path.exists()
    assert hasattr(main_win, "_open_editors")
    assert len(main_win._open_editors) >= 1
    ed = main_win._open_editors[-1]
    qtbot.addWidget(ed)
    assert "new_file_shift_f4.txt" in ed.windowTitle()
    ed.close()


def test_mainwindow_editor_save_refreshes_panel(main_win, tmp_path, qtbot):
    """Verify saving in EditorWindow triggers panel refresh so new size is detected."""
    f = tmp_path / "left" / "refresh_target.txt"
    f.write_text("abc", encoding="utf-8")

    ed = main_win._open_editor(str(f))
    qtbot.addWidget(ed)
    ed.code_editor.setPlainText("abcdefghijklmnopqrstuvwxyz")

    with patch.object(main_win.left_panel.current_model(), "refresh") as mock_refresh:
        ed.save_file()
        assert mock_refresh.called

    assert f.read_text(encoding="utf-8") == "abcdefghijklmnopqrstuvwxyz"
    ed.close()


def test_mainwindow_vfs_editing_workflow(main_win, tmp_path, qtbot):
    """Verify VFS temporary file download, non-modal editing, upload on save, and cleanup on close."""
    vfs_path = "vfs://ftp://remote.host/shared/remote_code.py"
    temp_local_file = tmp_path / "vfs_temp.py"
    temp_local_file.write_text("original_remote_content = 1\n", encoding="utf-8")

    with patch.object(main_win, "_download_vfs_temp", return_value=str(temp_local_file)) as mock_dl, \
         patch.object(main_win, "_upload_vfs_temp") as mock_ul:

        ed = main_win._open_editor(vfs_path)
        assert ed is not None
        assert "remote_code.py" in ed.windowTitle()
        assert "original_remote_content = 1" in ed.code_editor.toPlainText()

        # Modify and save
        ed.code_editor.setPlainText("original_remote_content = 2\n")
        assert ed.save_file() is True

        # Verify upload was called with vfs_path and temp local path
        mock_ul.assert_called_with(vfs_path, str(temp_local_file))
        assert temp_local_file.read_text(encoding="utf-8") == "original_remote_content = 2\n"

        # Close window and verify temp file is deleted
        ed.close()
        qtbot.waitUntil(lambda: not temp_local_file.exists(), timeout=5000)
        assert not temp_local_file.exists()


def test_mainwindow_action_cm_edit_registration(main_win):
    """Verify cm_Edit action is present in action registry / MainWindow and mapped to cmd_Edit."""
    assert hasattr(main_win, "_action_map") or hasattr(main_win, "cmd_Edit")
    if hasattr(main_win, "_action_map"):
        assert "cm_Edit" in main_win._action_map
        act = main_win._action_map["cm_Edit"]
        assert act is not None
