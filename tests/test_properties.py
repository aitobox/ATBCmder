import os
import stat
from atbcmder.ui.properties_dlg import PropertiesDialog
from PySide6.QtWidgets import QApplication

def test_properties_chmod(tmp_path):
    app = QApplication.instance() or QApplication([])
    f = tmp_path / "test_perm.txt"
    f.write_text("")
    os.chmod(f, 0o644)
    
    dlg = PropertiesDialog(str(f))
    # Simulate checking the execute bit for owner
    dlg.chk_owner_exec.setChecked(True)
    dlg.accept() # Or however saving is triggered
    
    mode = os.stat(f).st_mode
    assert bool(mode & stat.S_IXUSR) is True
