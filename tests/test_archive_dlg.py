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


def test_extract_worker_chinese_archive(qtbot, tmp_path):
    import io
    import struct
    import zipfile
    from atbcmder.ui.archive_dlg import ExtractWorker, PreviewWorker

    def make_raw_zip(raw_filename_bytes: bytes, content: bytes = b"hello") -> bytes:
        buf = io.BytesIO()
        placeholder = b"X" * len(raw_filename_bytes)
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(placeholder.decode("ascii"), content)
        data = bytearray(buf.getvalue())
        flags = struct.unpack_from("<H", data, 6)[0]
        flags &= ~0x800
        struct.pack_into("<H", data, 6, flags)
        data[30:30 + len(placeholder)] = raw_filename_bytes
        cd_offset = data.find(b"PK\x01\x02")
        cd_flags = struct.unpack_from("<H", data, cd_offset + 8)[0]
        cd_flags &= ~0x800
        struct.pack_into("<H", data, cd_offset + 8, cd_flags)
        data[cd_offset + 46:cd_offset + 46 + len(placeholder)] = raw_filename_bytes
        return bytes(data)

    gbk_name = "中文测试/测试文档.txt".encode("gb18030")
    zip_path = tmp_path / "chinese.zip"
    zip_path.write_bytes(make_raw_zip(gbk_name, b"Extract worker test content"))

    # Test PreviewWorker
    pw = PreviewWorker(str(zip_path))
    with qtbot.waitSignal(pw.preview_loaded, timeout=2000) as blocker:
        pw.start()
    pw.wait(2000)
    preview_items = blocker.args[0]
    assert len(preview_items) == 1
    assert preview_items[0] == "中文测试/测试文档.txt"

    # Test ExtractWorker
    dest_dir = tmp_path / "extracted"
    dest_dir.mkdir()
    worker = ExtractWorker(str(zip_path), str(dest_dir))
    with qtbot.waitSignal(worker.finished_extract, timeout=5000) as extract_blocker:
        worker.start()
    worker.wait(5000)

    ok, msg = extract_blocker.args
    assert ok is True
    extracted_file = dest_dir / "中文测试" / "测试文档.txt"
    assert extracted_file.exists()
    assert extracted_file.read_bytes() == b"Extract worker test content"


def test_extract_worker_chinese_auto_rename(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    from atbcmder.ui.archive_dlg import ExtractWorker
    from atbcmder.core.archive_drivers import ZipDriver

    # Create zip with Chinese file
    zip_path = str(tmp_path / "chinese_dup.zip")
    src_file = tmp_path / "orig.txt"
    src_file.write_text("from archive", encoding="utf-8")
    driver = ZipDriver(zip_path, "w")
    driver.add_file(str(src_file), "中文文件.txt")
    driver.close()

    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    existing = dest_dir / "中文文件.txt"
    existing.write_text("existing on disk", encoding="utf-8")

    worker = ExtractWorker(zip_path, str(dest_dir))
    conflict_detected = []
    def on_conflict(name):
        conflict_detected.append(name)
        # auto-rename resolution is 5
        worker.resolve_conflict(5)

    worker.conflict_detected.connect(on_conflict, Qt.ConnectionType.DirectConnection)
    with qtbot.waitSignal(worker.finished_extract, timeout=5000):
        worker.start()
    worker.wait(5000)

    assert "中文文件.txt" in conflict_detected
    assert existing.read_text(encoding="utf-8") == "existing on disk"
    renamed = dest_dir / "中文文件_1.txt"
    assert renamed.exists()
    assert renamed.read_text(encoding="utf-8") == "from archive"





