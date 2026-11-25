from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QCursor, QStandardItemModel
from PySide6.QtWidgets import (
    QApplication,
    QHeaderView,
    QMainWindow,
    QTableView,
    QWidget,
)

from atbcmder.ui.middle_toolbar import MiddleToolBarWidget
from atbcmder.ui.resize_interaction import (
    HeaderResizeCursorController,
    WindowEdgeResizeController,
)


def test_header_resize_cursor_covers_expanded_boundary_zone(qapp) -> None:
    table = QTableView()
    table.setModel(QStandardItemModel(1, 2))
    table.resize(400, 160)

    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    controller = HeaderResizeCursorController(header)
    boundary = header.sectionViewportPosition(0) + header.sectionSize(0)

    controller._update_cursor(QPoint(boundary + controller.HIT_RADIUS, 1))

    assert header.viewport().cursor().shape() == Qt.CursorShape.SplitHCursor
    controller._clear_cursor()
    assert header.viewport().cursor().shape() == Qt.CursorShape.ArrowCursor


def _make_movable_table():
    table = QTableView()
    table.setModel(QStandardItemModel(1, 3))
    table.resize(600, 160)
    header = table.horizontalHeader()
    header.setSectionsMovable(True)
    header.setStretchLastSection(True)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    for i in range(3):
        header.resizeSection(i, 120)
    table.show()
    return table, header, HeaderResizeCursorController(header)


def test_header_drag_in_outer_hit_zone_resizes_instead_of_moving(qapp) -> None:
    from PySide6.QtTest import QTest

    table, header, controller = _make_movable_table()
    viewport = header.viewport()
    boundary = header.sectionViewportPosition(0) + header.sectionSize(0)
    start = QPoint(boundary + controller.HIT_RADIUS - 1, 5)  # outside Qt's own hit zone

    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(viewport, start + QPoint(30, 0))
    QTest.mouseRelease(
        viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + QPoint(30, 0)
    )

    assert header.sectionSize(0) == 150
    assert [header.logicalIndex(v) for v in range(3)] == [0, 1, 2]
    table.close()


def test_header_drag_clamps_to_minimum_and_ignores_stretched_last(qapp) -> None:
    from PySide6.QtTest import QTest

    table, header, controller = _make_movable_table()
    viewport = header.viewport()
    boundary = header.sectionViewportPosition(0) + header.sectionSize(0)
    start = QPoint(boundary, 5)
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(viewport, QPoint(-500, 5))
    QTest.mouseRelease(
        viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(-500, 5)
    )
    assert header.sectionSize(0) >= header.minimumSectionSize()

    last_edge = header.sectionViewportPosition(2) + header.sectionSize(2)
    assert controller._section_at(QPoint(last_edge, 5)) == -1
    table.close()


def test_window_edge_controller_reports_resize_cursors(qapp) -> None:
    window = QMainWindow()
    window.setGeometry(100, 100, 400, 300)
    controller = WindowEdgeResizeController(window)
    frame = window.frameGeometry()

    assert controller._cursor_for_edges(
        controller._edges_at(QPoint(frame.left() + 1, frame.top() + 1))
    ) == Qt.CursorShape.SizeFDiagCursor
    assert controller._cursor_for_edges(
        controller._edges_at(QPoint(frame.right() - 1, frame.center().y()))
    ) == Qt.CursorShape.SizeHorCursor
    controller.dispose()


def test_window_edge_controller_uses_override_cursor(qapp) -> None:
    window = QMainWindow()
    window.setGeometry(100, 100, 400, 300)
    window.show()
    qapp.processEvents()
    controller = WindowEdgeResizeController(window)

    controller._set_cursor(Qt.Edge.LeftEdge)
    assert QApplication.overrideCursor().shape() == Qt.CursorShape.SizeHorCursor

    controller._set_cursor(Qt.Edge.LeftEdge | Qt.Edge.TopEdge)
    assert QApplication.overrideCursor().shape() == Qt.CursorShape.SizeFDiagCursor

    controller._clear_cursor()
    assert QApplication.overrideCursor() is None
    controller.dispose()


def test_window_edge_leave_only_clears_outside_frame(qapp, monkeypatch) -> None:
    window = QMainWindow()
    window.setGeometry(100, 100, 400, 300)
    window.show()
    qapp.processEvents()
    controller = WindowEdgeResizeController(window)
    controller._set_cursor(Qt.Edge.LeftEdge)
    assert QApplication.overrideCursor().shape() == Qt.CursorShape.SizeHorCursor

    frame = window.frameGeometry()
    leave = QEvent(QEvent.Type.Leave)

    monkeypatch.setattr(QCursor, "pos", lambda: QPoint(frame.left() + 50, frame.top() + 50))
    QApplication.sendEvent(window, leave)
    assert QApplication.overrideCursor().shape() == Qt.CursorShape.SizeHorCursor

    monkeypatch.setattr(QCursor, "pos", lambda: QPoint(frame.left() - 50, frame.top() - 50))
    QApplication.sendEvent(window, leave)
    assert QApplication.overrideCursor() is None
    controller.dispose()


def test_window_edge_heal_restores_stuck_override(qapp, monkeypatch) -> None:
    window = QMainWindow()
    window.setGeometry(100, 100, 400, 300)
    window.show()
    qapp.processEvents()
    controller = WindowEdgeResizeController(window)
    controller._set_cursor(Qt.Edge.LeftEdge)
    assert QApplication.overrideCursor().shape() == Qt.CursorShape.SizeHorCursor

    frame = window.frameGeometry()
    monkeypatch.setattr(QCursor, "pos", lambda: QPoint(frame.left() - 50, frame.top() - 50))
    controller._heal_cursor()
    assert QApplication.overrideCursor() is None
    controller.dispose()


def test_middle_toolbar_updates_cursor_for_panel_orientation(qapp) -> None:
    toolbar = MiddleToolBarWidget(QWidget(), QWidget())

    toolbar.set_horizontal_panels_mode(True)
    assert toolbar.cursor().shape() == Qt.CursorShape.SplitVCursor

    toolbar.set_horizontal_panels_mode(False)
    assert toolbar.cursor().shape() == Qt.CursorShape.SplitHCursor


def test_divider_header_view_renders_hairline_dividers(qapp) -> None:
    from atbcmder.ui.resize_interaction import DividerHeaderView
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtCore import QPoint

    table = QTableView()
    model = QStandardItemModel(1, 3)
    table.setModel(model)
    header = DividerHeaderView(Qt.Orientation.Horizontal, table)
    table.setHorizontalHeader(header)
    header.resizeSection(0, 100)
    header.resizeSection(1, 100)
    header.resizeSection(2, 100)
    table.resize(300, 100)
    table.show()

    img = QImage(300, header.height(), QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.white)
    painter = QPainter(img)
    header.render(painter, QPoint(0, 0))
    painter.end()

    # Section 0 ends at 99, section 1 ends at 199. Both should have divider pixels.
    mid_y = header.height() // 2
    divider_c0 = img.pixelColor(99, mid_y)
    divider_c1 = img.pixelColor(199, mid_y)
    bg_c = img.pixelColor(50, mid_y)

    assert divider_c0 != bg_c, "Divider between section 0 and 1 should be visible"
    assert divider_c1 != bg_c, "Divider between section 1 and 2 should be visible"
    table.close()
