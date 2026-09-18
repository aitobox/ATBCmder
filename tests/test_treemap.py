"""Tests for squarified treemap layout algorithm and TreemapWidget."""

import pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import QWidget

from atbcmder.core.atbsys.schemas import AnalyzeNode, AnalyzeTree
from atbcmder.ui.system_tools.treemap_widget import (
    TreemapItem,
    TreemapWidget,
    compute_squarified_layout,
)


def test_squarified_layout_bounds():
    """Verify squarified treemap computes bounded rectangles for sample items."""
    items = [
        TreemapItem("A", 60),
        TreemapItem("B", 30),
        TreemapItem("C", 10),
    ]
    rects = compute_squarified_layout(items, width=100, height=100)
    assert len(rects) == 3
    # Ensure all rectangles fit inside container bounds
    for item, r in rects:
        assert 0 <= r.x() and r.right() <= 101
        assert 0 <= r.y() and r.bottom() <= 101


def test_squarified_layout_aspect_ratio_property():
    """Verify squarified algorithm minimizes aspect ratios and stays bounded."""
    items = [
        TreemapItem("A", 6),
        TreemapItem("B", 6),
        TreemapItem("C", 4),
        TreemapItem("D", 3),
        TreemapItem("E", 2),
        TreemapItem("F", 2),
        TreemapItem("G", 1),
    ]
    rects = compute_squarified_layout(items, width=600, height=400)
    assert len(rects) == 7
    for _, r in rects:
        w, h = r.width(), r.height()
        assert w > 0 and h > 0
        aspect = max(w / h, h / w)
        # All aspect ratios should be well-bounded (typically < 4.0 for squarified)
        assert aspect < 4.0


def test_squarified_layout_empty_and_zero_inputs():
    """Verify safe handling of empty items, zero sizes, and zero/negative bounds."""
    # Empty list
    assert compute_squarified_layout([], width=100, height=100) == []

    # Zero or negative container dimensions
    items = [TreemapItem("A", 10)]
    zero_w = compute_squarified_layout(items, width=0, height=100)
    assert len(zero_w) == 1
    assert zero_w[0][1].width() == 0

    zero_h = compute_squarified_layout(items, width=100, height=-5)
    assert len(zero_h) == 1
    assert zero_h[0][1].height() == 0

    # All zero items
    zero_items = [TreemapItem("A", 0), TreemapItem("B", 0)]
    rects = compute_squarified_layout(zero_items, width=100, height=100)
    assert len(rects) == 2
    for _, r in rects:
        assert r.width() > 0 and r.height() > 0


def test_squarified_single_item():
    """Verify single item occupies entire available space."""
    items = [TreemapItem("Solo", 500)]
    rects = compute_squarified_layout(items, width=200, height=150, x=10, y=20)
    assert len(rects) == 1
    it, r = rects[0]
    assert it.label == "Solo"
    assert r.x() == pytest.approx(10.0)
    assert r.y() == pytest.approx(20.0)
    assert r.width() == pytest.approx(200.0)
    assert r.height() == pytest.approx(150.0)


def test_treemap_item_attributes():
    """Verify TreemapItem construction and path/label defaults."""
    item1 = TreemapItem("test.txt", 1024)
    assert item1.label == "test.txt"
    assert item1.path == "test.txt"
    assert item1.size_bytes == 1024
    assert item1.is_file is False

    item2 = TreemapItem(path="/tmp/sub/file.bin", size_bytes=2048, is_file=True)
    assert item2.label == "file.bin"
    assert item2.path == "/tmp/sub/file.bin"
    assert item2.is_file is True


def test_treemap_widget_set_nodes(qapp):
    """Verify TreemapWidget correctly consumes AnalyzeNode hierarchy."""
    widget = TreemapWidget()
    widget.resize(400, 300)
    nodes = [
        AnalyzeNode(path="/path/A", bytes=1000, is_file=False),
        AnalyzeNode(path="/path/B", bytes=500, is_file=True),
    ]
    widget.set_nodes(nodes)
    assert len(widget.items) == 2
    assert len(widget.layout_rects) == 2


def test_treemap_widget_set_tree(qapp):
    """Verify TreemapWidget correctly consumes AnalyzeTree."""
    widget = TreemapWidget()
    widget.resize(400, 300)
    tree = AnalyzeTree(
        root="/root",
        total_bytes=1500,
        nodes=[
            AnalyzeNode(path="/root/A", bytes=1000),
            AnalyzeNode(path="/root/B", bytes=500),
        ],
    )
    widget.set_tree(tree)
    assert len(widget.items) == 2

    # Test None tree resets items
    widget.set_tree(None)
    assert len(widget.items) == 0


def test_treemap_widget_selection_and_signal(qapp):
    """Verify TreemapWidget selection state and node_selected signal."""
    widget = TreemapWidget()
    widget.resize(200, 200)
    items = [
        TreemapItem("A", 100, path="/tmp/A"),
        TreemapItem("B", 100, path="/tmp/B"),
    ]
    widget.set_items(items)

    # select_path method
    widget.select_path("/tmp/A")
    assert widget.selected_path == "/tmp/A"

    # Click to select
    selected_paths = []
    widget.node_selected.connect(selected_paths.append)

    # Find rect for item B
    b_rect = None
    for it, r in widget.layout_rects:
        if it.path == "/tmp/B":
            b_rect = r
            break
    assert b_rect is not None

    # Simulate click on item B
    click_pos = QPointF(b_rect.center().x(), b_rect.center().y())
    event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        click_pos,
        click_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mousePressEvent(event)
    assert widget.selected_path == "/tmp/B"
    assert selected_paths == ["/tmp/B"]


def test_treemap_widget_hover_and_tooltip(qapp):
    """Verify mouse hover updates hovered item and tooltip text."""
    widget = TreemapWidget()
    widget.resize(200, 200)
    items = [
        TreemapItem("A", 100, path="/tmp/A"),
    ]
    widget.set_items(items)
    assert len(widget.layout_rects) == 1
    _, r = widget.layout_rects[0]

    move_pos = QPointF(r.center().x(), r.center().y())
    event = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        move_pos,
        move_pos,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mouseMoveEvent(event)
    assert widget.hovered_path == "/tmp/A"
    assert "/tmp/A" in widget.toolTip() or "A" in widget.toolTip()


def test_treemap_widget_paint_rendering(qapp):
    """Verify paintEvent renders cleanly without exceptions."""
    widget = TreemapWidget()
    widget.resize(300, 200)
    items = [
        TreemapItem("Alpha", 1024 * 1024, path="/Alpha"),
        TreemapItem("Beta", 512 * 1024, path="/Beta"),
    ]
    widget.set_items(items)
    widget.select_path("/Alpha")

    # Render to QPixmap
    pixmap = QPixmap(300, 200)
    widget.render(pixmap)
    assert not pixmap.isNull()
