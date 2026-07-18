from PySide6.QtWidgets import QMessageBox, QApplication
from atbcmder.ui.archive_dlg import ArchiveDialog
from atbcmder.core.archive_drivers import ZipDriver

def test_conflict_dialog_integration(qtbot, tmp_path, monkeypatch):
    
    zip_path = str(tmp_path / "test.zip")
    src_file = tmp_path / "src.txt"
    src_file.write_text("hello zip")
    driver = ZipDriver(zip_path, "w")
    driver.add_file(str(src_file), "src.txt")
    driver.close()
    
    dest_dir = tmp_path / "out"
    dest_dir.mkdir()
    conflict_file = dest_dir / "src.txt"
    conflict_file.write_text("existing")
    
    dlg = ArchiveDialog([zip_path], str(dest_dir), extract_mode=True)
    qtbot.addWidget(dlg)
    
    # Mock the messagebox to automatically click "Overwrite All"
    def mock_exec(self):
        return 0

    def mock_clickedButton(self):
        from atbcmder.core.i18n import tr
        for btn in self.buttons():
            if btn.text() in ("Overwrite All", tr("Overwrite All")):
                return btn
        return None

    monkeypatch.setattr(QMessageBox, "exec", mock_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", mock_clickedButton)
    
    dlg._on_start()
    qtbot.waitUntil(lambda: dlg.worker.isFinished(), timeout=5000)
    
    assert conflict_file.read_text() == "hello zip"
