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


def test_properties_created_time_display(tmp_path):
    app = QApplication.instance() or QApplication([])
    f = tmp_path / "test_created.txt"
    f.write_text("hello world")

    dlg = PropertiesDialog(str(f))
    assert hasattr(dlg, "lbl_created")
    assert hasattr(dlg, "btime_value_lbl")
    assert "Created" in dlg.lbl_created.text() or "创建时间" in dlg.lbl_created.text()

    st = os.stat(f)
    btime = getattr(st, "st_birthtime", None)
    if btime is not None and btime > 0:
        import datetime
        expected = datetime.datetime.fromtimestamp(btime).strftime("%Y-%m-%d %H:%M:%S")
        assert dlg.btime_value_lbl.text() == expected
        assert dlg._btime_available is True
    else:
        assert dlg.btime_value_lbl.text() in ("N/A", "")


def test_properties_created_time_fallback(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    f = tmp_path / "test_no_birthtime.txt"
    f.write_text("hello")

    orig_stat = os.stat
    class MockStatResult:
        def __init__(self, real_st):
            self._real = real_st
            self.st_size = real_st.st_size
            self.st_mtime = real_st.st_mtime
            self.st_atime = real_st.st_atime
            self.st_mode = real_st.st_mode

    def mock_stat(path, *args, **kwargs):
        real_st = orig_stat(path, *args, **kwargs)
        return MockStatResult(real_st)

    monkeypatch.setattr(os, "stat", mock_stat)

    dlg = PropertiesDialog(str(f))
    assert dlg._btime_available is False
    assert dlg.btime_value_lbl.text() == "N/A"

    dlg.retranslate_ui()
    assert dlg.btime_value_lbl.text() == "N/A"


def test_properties_no_vertical_growth_feedback_loop(tmp_path):
    app = QApplication.instance() or QApplication([])
    f = tmp_path / "ATBPlayer 短动画影片.mp4"
    f.write_text("x")

    dlg = PropertiesDialog(str(f))
    dlg.show()
    app.processEvents()
    orig_w = dlg.width()
    initial_min_h = dlg.path_lbl.minimumHeight()

    for _ in range(5):
        dlg.resize(dlg.width() + 1, dlg.height())
        app.processEvents()
    assert dlg.path_lbl.minimumHeight() <= initial_min_h

    dlg.resize(orig_w, dlg.height())
    app.processEvents()
    assert dlg.path_lbl.minimumHeight() == initial_min_h

    # Repeated forced height updates must be idempotent (no +8px feedback inflation)
    for _ in range(10):
        dlg._update_path_label_height(force=True)
    assert dlg.path_lbl.minimumHeight() == initial_min_h
    dlg.close()

