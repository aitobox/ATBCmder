"""
tests/codereview/20261007_115000/test_category4_fixes.py
Unit tests verifying Category 4 memory optimizations:
- macOS memory compaction utility (compact_memory, get_current_rss_mb)
- MainWindow background compaction timer initialization
"""
import sys
from PySide6.QtCore import QTimer
from atbcmder.platform.macos_memory import compact_memory, get_current_rss_mb


def test_compact_memory_execution():
    """Verify compact_memory runs cleanly and returns an int."""
    freed = compact_memory()
    assert isinstance(freed, int)
    assert freed >= 0


def test_get_current_rss_mb():
    """Verify get_current_rss_mb returns a positive float representing RSS memory."""
    rss = get_current_rss_mb()
    assert isinstance(rss, float)
    assert rss > 0.0


def test_mainwindow_memory_compaction_timer(qapp):
    """Verify MainWindow initializes and starts _memory_compaction_timer."""
    from atbcmder.ui.main_window import MainWindow
    window = MainWindow()
    try:
        assert hasattr(window, "_memory_compaction_timer")
        assert isinstance(window._memory_compaction_timer, QTimer)
        assert window._memory_compaction_timer.isActive()
        assert window._memory_compaction_timer.interval() == 60000
    finally:
        window.close()
        window.deleteLater()
