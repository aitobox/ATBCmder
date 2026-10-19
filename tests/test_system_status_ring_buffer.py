"""Tests for HUD system monitoring bounded ring buffer and memory allocation optimizations."""

from collections import deque
import pytest
from PySide6.QtCore import Qt, QCoreApplication
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QSpacerItem, QSizePolicy, QProgressBar

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import StatusSnapshot, CpuInfo, MemInfo, DiskInfo, ProcessInfo, NetworkInfo
from atbcmder.utils.qt_utils import clear_layout


def test_atbsys_bridge_history_bounded_ring_buffer():
    """Verify AtbSysBridge maintains a deque(maxlen=120) of historical StatusSnapshot samples."""
    bridge = AtbSysBridge()
    assert hasattr(bridge, "_history")
    assert isinstance(bridge._history, deque)
    assert bridge._history.maxlen == 120

    # Inject 150 snapshot lines
    for i in range(150):
        fake_json = f'{{"cpu": {{"usage": {float(i % 100)}}}, "memory": {{"percent": 50.0}}}}'
        bridge._handle_status_line(fake_json)

    history = bridge.get_history()
    assert len(history) == 120
    # FIFO: First 30 items should have been dropped, latest is i=149
    assert history[-1].cpu.usage == float(149 % 100)
    assert history[0].cpu.usage == float(30 % 100)

    # Test clear_history
    bridge.clear_history()
    assert len(bridge.get_history()) == 0


def test_clear_layout_recursively_deletes_widgets_and_spacers(qapp):
    """Verify clear_layout safely removes and deletes widgets, spacers, and sub-layouts."""
    import shiboken6

    parent = QWidget()
    root_layout = QVBoxLayout(parent)

    lbl1 = QLabel("Label 1")
    root_layout.addWidget(lbl1)

    spacer = QSpacerItem(20, 40, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
    root_layout.addItem(spacer)

    sub_layout = QVBoxLayout()
    lbl2 = QLabel("Label 2")
    sub_layout.addWidget(lbl2)
    root_layout.addLayout(sub_layout)

    assert root_layout.count() == 3
    assert shiboken6.isValid(lbl1)
    assert shiboken6.isValid(lbl2)

    from PySide6.QtCore import QEvent
    clear_layout(root_layout)

    assert root_layout.count() == 0
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(lbl1)
    assert not shiboken6.isValid(lbl2)
