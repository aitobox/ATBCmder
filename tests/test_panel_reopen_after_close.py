"""Regression: panels with WA_DeleteOnClose must be re-openable after being closed.

MainWindow caches system-tool panels in attributes.  Once a panel is closed its
C++ object is deleted, but the cached Python wrapper stays truthy; touching it
(``isVisible()`` on reopen, ``retranslate_ui()`` on a live language change) must
not raise ``RuntimeError: Internal C++ object already deleted``.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.ui.main_window import MainWindow

PANELS = [
    ("_open_system_status_panel", "_system_status_panel"),
    ("_open_disk_analyze_panel", "_disk_analyze_panel"),
    ("_open_clean_panel", "_clean_panel"),
    ("_open_uninstall_panel", "_uninstall_panel"),
]


def _flush_deferred_deletes() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


@pytest.fixture
def window(qapp, monkeypatch):
    bridge = AtbSysBridge.instance()
    for name in ("start_status_watch", "run_analyze", "run_clean_scan", "run_uninstall_list"):
        if hasattr(bridge, name):
            monkeypatch.setattr(bridge, name, MagicMock(return_value=True))
    win = MainWindow()
    win._skip_app_quit = True
    yield win
    win.close()
    _flush_deferred_deletes()


@pytest.mark.parametrize("opener,attr", PANELS)
def test_panel_can_be_reopened_after_close(window, opener, attr):
    getattr(window, opener)()
    first = getattr(window, attr)
    assert first is not None and first.isVisible()

    first.close()
    _flush_deferred_deletes()
    assert not shiboken6.isValid(first), "panel should be destroyed on close"

    # Must not raise RuntimeError on the stale cached wrapper.
    getattr(window, opener)()
    second = getattr(window, attr)
    assert second is not first
    assert shiboken6.isValid(second) and second.isVisible()
    second.close()


@pytest.mark.parametrize("opener,attr", PANELS)
def test_live_language_change_after_panel_closed_does_not_raise(window, opener, attr):
    getattr(window, opener)()
    panel = getattr(window, attr)
    panel.close()
    _flush_deferred_deletes()

    window.retranslate_ui()  # must tolerate the dead cached wrapper


@pytest.mark.parametrize("close_action", ["accept", "reject"])
def test_disk_analyze_panel_accept_or_reject_breaks_cycles_and_disconnects_bridge(qapp, close_action):
    import weakref
    from atbcmder.core.atbsys.schemas import AnalyzeNode, AnalyzeTree
    from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel

    panel = DiskAnalyzePanel()
    tree = AnalyzeTree(
        root="/tmp/test",
        total_bytes=1000,
        nodes=[
            AnalyzeNode(
                path="/tmp/test/dir_a",
                bytes=600,
                is_file=False,
                children=[
                    AnalyzeNode(path="/tmp/test/dir_a/file_1.txt", bytes=600, is_file=True),
                ],
            ),
        ],
    )
    panel.set_tree_data(tree)
    first_child = panel.tree_model.root_node.children[0]
    grand_child = first_child.children[0]
    first_ref = weakref.ref(first_child)
    grand_ref = weakref.ref(grand_child)
    del first_child
    del grand_child

    getattr(panel, close_action)()
    _flush_deferred_deletes()

    assert not shiboken6.isValid(panel)
    assert first_ref() is None
    assert grand_ref() is None
    # Emitting bridge signals after accept()/reject() must not touch deleted C++ widgets
    AtbSysBridge.instance().error_occurred.emit("test error")


@pytest.mark.parametrize("close_action", ["accept", "reject"])
def test_system_status_clean_uninstall_panels_disconnect_bridge_on_accept_or_reject(qapp, close_action):
    from atbcmder.core.atbsys.schemas import StatusSnapshot
    from atbcmder.ui.system_tools.clean_panel import CleanPanel
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel

    bridge = AtbSysBridge.instance()
    for cls in (SystemStatusPanel, CleanPanel, UninstallPanel):
        p = cls()
        getattr(p, close_action)()
        _flush_deferred_deletes()
        assert not shiboken6.isValid(p)

    # Emitting bridge signals after panels closed via accept()/reject() must not raise RuntimeError
    bridge.status_updated.emit(StatusSnapshot())
    bridge.error_occurred.emit("test")


def test_thumbnail_icon_cache_evicts_with_memory_cache(qapp, tmp_path):
    from PySide6.QtGui import QImage
    from atbcmder.core.thumbnail_manager import ThumbnailManager

    mgr = ThumbnailManager(cache_dir=str(tmp_path / "cache"))
    mgr.set_max_memory_cache(2)

    paths = []
    for idx in range(3):
        p = tmp_path / f"img_{idx}.png"
        img = QImage(16, 16, QImage.Format.Format_ARGB32)
        img.fill(0xFF000000 + idx * 100)
        img.save(str(p))
        paths.append(str(p))

    icon0 = mgr.get_thumbnail_icon(paths[0])
    assert icon0 is not None
    assert len(mgr._icon_cache) == 1

    # Generate 2 more thumbnails via get_thumbnail (not get_thumbnail_icon) to evict paths[0]
    mgr.get_thumbnail(paths[1])
    mgr.get_thumbnail(paths[2])

    assert len(mgr._memory_cache) == 2
    assert len(mgr._icon_cache) == 0, "Evicting pixmap from _memory_cache must evict its QIcon from _icon_cache"

