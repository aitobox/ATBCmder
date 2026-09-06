"""
tests/test_universal_viewer_footer_bar.py — Unit tests for CenteredFooterBar.
"""
import pytest
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QResizeEvent, QShowEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QSpinBox, QWidget

from atbcmder.ui.universal_viewer.footer_bar import CenteredFooterBar


def test_footer_bar_initialization(qapp: QApplication) -> None:
    bar = CenteredFooterBar()
    assert bar.left_box is not None
    assert bar.center_box is not None
    assert bar.right_box is not None
    assert bar.left_layout is not None
    assert bar.center_layout is not None
    assert bar.right_layout is not None
    assert bar.height() == 32


def test_footer_bar_exact_centering_with_asymmetric_content(qapp: QApplication) -> None:
    bar = CenteredFooterBar()
    
    # Left: short text
    lbl_left = QLabel("Status", bar.left_box)
    bar.left_layout.addWidget(lbl_left)

    # Center: navigation buttons
    prev_btn = QPushButton("◀", bar.center_box)
    spin = QSpinBox(bar.center_box)
    spin.setFixedWidth(56)
    total_lbl = QLabel("/ 42", bar.center_box)
    next_btn = QPushButton("▶", bar.center_box)
    bar.center_layout.addWidget(prev_btn)
    bar.center_layout.addWidget(spin)
    bar.center_layout.addWidget(total_lbl)
    bar.center_layout.addWidget(next_btn)

    # Right: very long text
    lbl_right = QLabel("Very long metadata summary: 42 pages • 12,345 words • 1.2 MB file size", bar.right_box)
    bar.right_layout.addWidget(lbl_right)

    bar.show()
    qapp.processEvents()

    for width in [640, 800, 1024, 1280, 1920]:
        bar.resize(width, 32)
        bar.do_layout()
        cx = bar.center_box.geometry().center().x()
        expected = width // 2
        assert abs(cx - expected) <= 1, f"Failed at width {width}: cx={cx}, expected={expected}"


def test_footer_bar_edge_case_narrow_width(qapp: QApplication) -> None:
    """When the footer is narrower than the controls, geometry coordinates remain valid non-negative."""
    bar = CenteredFooterBar()
    btn = QPushButton("Short", bar.center_box)
    bar.center_layout.addWidget(btn)
    bar.resize(50, 32)
    bar.do_layout()

    assert bar.center_box.geometry().x() >= 0
    assert bar.left_box.geometry().x() >= 0
    assert bar.right_box.geometry().x() >= 0


def test_footer_bar_event_handlers(qapp: QApplication) -> None:
    bar = CenteredFooterBar()
    btn = QPushButton("Center", bar.center_box)
    bar.center_layout.addWidget(btn)
    bar.resize(400, 32)

    # Test show event
    bar.show()
    qapp.processEvents()
    assert bar.center_box.width() > 0

    # Test change event
    event = QEvent(QEvent.Type.FontChange)
    bar.changeEvent(event)
    assert bar.center_box.geometry().center().x() == 400 // 2 or abs(bar.center_box.geometry().center().x() - 200) <= 1
