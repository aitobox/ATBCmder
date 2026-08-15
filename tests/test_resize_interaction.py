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
