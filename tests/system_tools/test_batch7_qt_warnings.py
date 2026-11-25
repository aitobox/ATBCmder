"""Regression tests for Batch 7 Qt disconnect warnings, AtbSysBridge shutdown, and system-tools P2 fixes."""

from __future__ import annotations

import gc
import sys
import warnings
import weakref
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QEvent, QObject, QPointF, QProcess, Qt, Signal
from PySide6.QtGui import QContextMenuEvent, QMouseEvent
from PySide6.QtWidgets import QMenu

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import AnalyzeNode, AnalyzeTree
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel
from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel
from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget
from atbcmder.ui.system_tools.status_popup import StatusPopup
from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
from atbcmder.ui.system_tools.treemap_widget import TreemapWidget
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel
from atbcmder.utils.qt_utils import safe_disconnect


class _SignalEmitter(QObject):
    ping = Signal()


def _assert_no_disconnect_warnings(caught: list[warnings.WarningMessage]) -> None:
    disconnect_warnings = [
        str(w.message)
        for w in caught
        if issubclass(w.category, RuntimeWarning) and "Failed to disconnect" in str(w.message)
    ]
    assert disconnect_warnings == []


def test_safe_disconnect_no_runtime_warning(qapp) -> None:
    """safe_disconnect emits zero RuntimeWarnings for unconnected or already-disconnected signals."""
    emitter = _SignalEmitter()
    calls: list[int] = []

    def _slot() -> None:
        calls.append(1)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        # Never connected
        safe_disconnect(emitter.ping, _slot)
        safe_disconnect(emitter.ping)
        safe_disconnect(None)

        # Connect, disconnect once, then disconnect again
        emitter.ping.connect(_slot)
        safe_disconnect(emitter.ping, _slot)
        safe_disconnect(emitter.ping, _slot)

        emitter.ping.emit()

    assert calls == []
    _assert_no_disconnect_warnings(caught)


def test_system_tools_panels_and_main_window_close_without_disconnect_warnings(qapp, monkeypatch) -> None:
    """Opening and closing system tools panels and MainWindow emits zero Failed to disconnect warnings."""
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")

        for panel_cls in (
            SystemStatusPanel,
            CleanPanel,
            UninstallPanel,
            DiskAnalyzePanel,
            RecentChangesPanel,
        ):
            panel = panel_cls()
            panel.done(0)
            panel.close()
            qapp.processEvents()

        window = MainWindow()
        window._skip_app_quit = True
        window.close()
        qapp.processEvents()

    _assert_no_disconnect_warnings(caught)


def test_atbsys_bridge_shutdown_stops_running_qprocess(qapp) -> None:
    """AtbSysBridge.shutdown(wait_ms=300) cleanly stops running child QProcesses."""
    bridge = AtbSysBridge()
    proc = QProcess(bridge)
    proc.start(sys.executable, ["-c", "import time; time.sleep(10)"])
    assert proc.waitForStarted(3000)
    assert proc.state() == QProcess.ProcessState.Running

    bridge._analyze_process = proc
    bridge.shutdown(wait_ms=300)

    assert bridge._analyze_process is None
    assert proc.state() == QProcess.ProcessState.NotRunning
    qapp.processEvents()


def test_atbsys_bridge_weakref_does_not_leak(qapp) -> None:
    """AtbSysBridge aboutToQuit hook holds a weakref so unreferenced instances can be collected."""
    bridge = AtbSysBridge()
    ref = weakref.ref(bridge)
    del bridge
    gc.collect()
    assert ref() is None


def test_treemap_tooltip_escapes_html(qapp) -> None:
    """P2-106: TreemapWidget escapes HTML metacharacters in label and path tooltips."""
    widget = TreemapWidget()
    widget.resize(400, 300)
    malicious = "<script>alert('xss')</script>_<b>bold</b>"
    tree = AnalyzeTree(
        root="/tmp",
        total_bytes=1000,
        nodes=[AnalyzeNode(path=f"/tmp/{malicious}", bytes=1000, is_file=True)],
    )
    widget.set_tree(tree)

    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(200.0, 150.0),
        QPointF(200.0, 150.0),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mouseMoveEvent(event)

    tip = widget.toolTip()
    assert "&lt;script&gt;" in tip
    assert "&lt;b&gt;bold&lt;/b&gt;" in tip
    assert "<script>" not in tip


def test_status_popup_lifecycle_and_context_menu_cleanup(qapp) -> None:
    """P2-104: StatusPopup has no destroyed self-cycle and StatusBarWidget deletes context menu."""
    popup = StatusPopup()
    popup_ref = weakref.ref(popup)
    popup.show()
    qapp.processEvents()
    assert popup._event_filter_installed is True
    popup.close()
    qapp.processEvents()
    assert popup._event_filter_installed is False
    del popup
    gc.collect()
    assert popup_ref() is None

    bar = StatusBarWidget()
    fake_menu = MagicMock(spec=QMenu)
    with patch.object(bar, "_create_context_menu", return_value=fake_menu):
        ctx_ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, bar.rect().center(), bar.rect().center())
        bar.contextMenuEvent(ctx_ev)
    fake_menu.exec.assert_called_once()
    fake_menu.deleteLater.assert_called_once()
    bar.close()
