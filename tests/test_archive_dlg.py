import os
from PySide6.QtCore import QCoreApplication
from atbcmder.ui.archive_dlg import ArchiveDialog

def test_archive_dialog_ui(qtbot, tmp_path):
    # Pack mode
    dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
    qtbot.addWidget(dlg)
    dlg.show()
    
    assert hasattr(dlg, "format_combo")
    assert hasattr(dlg, "level_combo")
    formats = [dlg.format_combo.itemText(i) for i in range(dlg.format_combo.count())]
    assert "TAR.XZ" in formats
    assert dlg.start_btn.isDefault()
    assert dlg.focusWidget() == dlg.start_btn
    
    # Extract mode
    dlg2 = ArchiveDialog(["/tmp/a.zip"], str(tmp_path), extract_mode=True)
    qtbot.addWidget(dlg2)
    dlg2.show()
    assert hasattr(dlg2, "preview_list")
    assert dlg2.start_btn.isDefault()
    assert dlg2.focusWidget() == dlg2.start_btn


def test_archive_dialog_separate_checkbox_single_vs_multiple(qtbot, tmp_path):
    # Single item -> checkbox exists and is disabled
    dlg_single = ArchiveDialog([str(tmp_path / "dir1")], str(tmp_path))
    qtbot.addWidget(dlg_single)
    assert hasattr(dlg_single, "cb_separate_archives")
    assert not dlg_single.cb_separate_archives.isEnabled()
    assert not dlg_single.cb_separate_archives.isChecked()

    # Multiple items -> checkbox exists and is enabled
    dlg_multi = ArchiveDialog([str(tmp_path / "dir1"), str(tmp_path / "dir2")], str(tmp_path))
    qtbot.addWidget(dlg_multi)
    assert hasattr(dlg_multi, "cb_separate_archives")
    assert dlg_multi.cb_separate_archives.isEnabled()
    assert not dlg_multi.cb_separate_archives.isChecked()


def test_archive_dialog_separate_checkbox_toggle(qtbot, tmp_path):
    dir1 = tmp_path / "dir1"
    dir2 = tmp_path / "dir2"
    dir1.mkdir()
    dir2.mkdir()
    out_dir = tmp_path / "output"
    out_dir.mkdir()

    dlg = ArchiveDialog([str(dir1), str(dir2)], str(out_dir))
    qtbot.addWidget(dlg)

    initial_text = dlg.archive_input.text()
    assert "dir1.zip" in initial_text

    # Toggle checkbox checked
    dlg.cb_separate_archives.setChecked(True)
    assert dlg.cb_separate_archives.isChecked()
    assert dlg.archive_input.text().endswith("*.zip")
    assert str(out_dir) in dlg.archive_input.text()

    # Toggle format to TAR.GZ
    fmt_idx = dlg.format_combo.findText("TAR.GZ")
    if fmt_idx >= 0:
        dlg.format_combo.setCurrentIndex(fmt_idx)
        assert dlg.archive_input.text().endswith("*.tar.gz")

    # Toggle checkbox unchecked
    dlg.cb_separate_archives.setChecked(False)
    assert not dlg.cb_separate_archives.isChecked()
    assert not dlg.archive_input.text().endswith("*.tar.gz")
    assert "dir1" in dlg.archive_input.text()


def test_archive_dialog_separate_checkbox_i18n(qtbot, tmp_path):
    from atbcmder.core.i18n import change_language, current_language

    dir1 = tmp_path / "dir1"
    dir2 = tmp_path / "dir2"
    dir1.mkdir()
    dir2.mkdir()

    dlg = ArchiveDialog([str(dir1), str(dir2)], str(tmp_path))
    qtbot.addWidget(dlg)

    orig_lang = current_language()

    try:
        change_language("zh_CN")
        dlg.retranslate_ui()
        assert dlg.cb_separate_archives.text() == "分别对每个选中的文件/文件夹打包为独立压缩文件"

        change_language("zh_TW")
        dlg.retranslate_ui()
        assert dlg.cb_separate_archives.text() == "分別對每個選取的檔案/資料夾封裝為獨立壓縮檔"

        change_language("en")
        dlg.retranslate_ui()
        assert dlg.cb_separate_archives.text() == "Create separate archive for each selected file/folder"
    finally:
        change_language(orig_lang)


def test_archive_dialog_progress_bar_updates(qtbot, tmp_path):
    sub = tmp_path / "src_folder"
    sub.mkdir()
    for i in range(5):
        (sub / f"file_{i}.txt").write_text(f"content {i}")

    out_zip = tmp_path / "out.zip"
    dlg = ArchiveDialog([str(sub)], str(tmp_path))
    qtbot.addWidget(dlg)

    # Initial state
    assert not dlg.progress_bar.isVisible()
    assert dlg.progress_bar.isTextVisible()
    assert dlg.progress_bar.format() == "%p%"

    # Simulate progress event
    dlg.progress_bar.setVisible(True)
    dlg._on_progress("file_2.txt", 2, 5)
    assert dlg.progress_bar.value() == 40
    assert "file_2.txt" in dlg.status_lbl.text()

    dlg._on_progress("file_4.txt", 5, 5)
    assert dlg.progress_bar.value() == 100


def test_archive_dialog_conflict_dialog_auto_rename(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
    qtbot.addWidget(dlg)

    from unittest.mock import MagicMock
    dlg.worker = MagicMock()

    # Mock QMessageBox to click "Auto Rename"
    def mock_clickedButton(self):
        for btn in self.buttons():
            if "Auto Rename" in btn.text() or "自动重命名" in btn.text():
                return btn
        return None

    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", mock_clickedButton)

    dlg._on_conflict_detected("a.zip")
    dlg.worker.resolve_conflict.assert_called_with(5)




