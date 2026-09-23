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
