"""Reliable resize cursors and hit targets for top-level windows and headers."""
from __future__ import annotations

from PySide6.QtCore import QChildEvent, QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QMouseEvent
from PySide6.QtWidgets import QApplication, QHeaderView, QMainWindow, QWidget


class HeaderResizeCursorController(QObject):
    """Show a resize cursor in a forgiving zone around interactive headers.

    The cursor is applied to the header viewport as a widget-level cursor so
    it cannot conflict with other widgets' cursors.  A point is considered
    a resize handle whenever the pointer is within ``HIT_RADIUS`` of an
    interactive section boundary.
    """

    HIT_RADIUS = 12

    def __init__(self, header: QHeaderView) -> None:
        super().__init__(header)
        self._header = header
        self._viewport = header.viewport()
        self._active = False
        self._viewport.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is not self._viewport:
            return False
        if event.type() == QEvent.Type.MouseMove:
            mouse_event = event
            if isinstance(mouse_event, QMouseEvent):
                self._update_cursor(mouse_event.position().toPoint())
        elif event.type() == QEvent.Type.Leave:
            self._clear_cursor()
        return False

    def _update_cursor(self, position: QPoint) -> None:
        in_resize_zone = False
        for section in range(self._header.count()):
            if self._header.isSectionHidden(section):
                continue
            if self._header.sectionResizeMode(section) != QHeaderView.ResizeMode.Interactive:
                continue
            boundary = (
                self._header.sectionViewportPosition(section)
                + self._header.sectionSize(section)
            )
            if abs(position.x() - boundary) <= self.HIT_RADIUS:
                in_resize_zone = True
                break

        if in_resize_zone:
            if not self._active:
                self._viewport.setCursor(Qt.CursorShape.SplitHCursor)
                self._active = True
        else:
            self._clear_cursor()

    def _clear_cursor(self, *_: object) -> None:
        if self._active:
            self._viewport.unsetCursor()
            self._active = False


class WindowEdgeResizeController(QObject):
    """Extend top-level resize feedback and dragging into the client edge."""

    HIT_WIDTH = 16

    def __init__(self, window: QMainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._active = False
        self._current_shape: Qt.CursorShape | None = None
        self._drag_edges = Qt.Edge(0)
        self._drag_origin = QPoint()
        self._drag_geometry = QRect()
        self._enable_mouse_tracking(window)
        QApplication.instance().installEventFilter(self)
        self._heal_timer = QTimer(self)
        self._heal_timer.setInterval(150)
        self._heal_timer.timeout.connect(self._heal_cursor)
        self._heal_timer.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not hasattr(self, "_window"):
            return False
        if event.type() == QEvent.Type.ChildAdded and isinstance(watched, QWidget):
            child_event = event
            if watched.window() is self._window and isinstance(child_event, QChildEvent):
                child = child_event.child()
                if isinstance(child, QWidget):
                    self._enable_mouse_tracking(child)
            return False
        if not isinstance(watched, QWidget) or watched.window() is not self._window:
            return False
        if self._window.isMaximized() or self._window.isFullScreen():
            self._clear_cursor()
            return False

        if event.type() == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            global_pos = event.globalPosition().toPoint()
            if self._drag_edges:
                self._resize_manually(global_pos)
                return True
            self._set_cursor(self._edges_at(global_pos))
        elif event.type() == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                edges = self._edges_at(event.globalPosition().toPoint())
                if edges:
                    if self._start_system_resize(edges):
                        return True
                    self._drag_edges = edges
                    self._drag_origin = event.globalPosition().toPoint()
                    self._drag_geometry = self._window.geometry()
                    self._window.grabMouse()
                    return True
        elif event.type() == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton and self._drag_edges:
                self._drag_edges = Qt.Edge(0)
                self._window.releaseMouse()
                self._set_cursor(
                    self._edges_at(event.globalPosition().toPoint())
                )
                return True
        elif event.type() == QEvent.Type.Leave and not self._drag_edges:
            # Only clear when the pointer actually left the window. Qt also
            # delivers Leave events when the pointer moves between child
            # widgets (e.g. tab bar -> table), and clearing on those made the
            # resize cursor flicker on/off near the window edge.
            if not self._window.frameGeometry().contains(QCursor.pos()):
                self._clear_cursor()
        return False

    @staticmethod
    def _enable_mouse_tracking(widget: QWidget) -> None:
        widget.setMouseTracking(True)
        for child in widget.findChildren(QWidget):
            child.setMouseTracking(True)

    def dispose(self) -> None:
        self._heal_timer.stop()
        QApplication.instance().removeEventFilter(self)
        self._clear_cursor()

    def _edges_at(self, global_pos: QPoint) -> Qt.Edge:
        frame = self._window.frameGeometry()
        if not frame.contains(global_pos):
            return Qt.Edge(0)
        edges = Qt.Edge(0)
        if global_pos.x() - frame.left() < self.HIT_WIDTH:
            edges |= Qt.Edge.LeftEdge
        elif frame.right() - global_pos.x() < self.HIT_WIDTH:
            edges |= Qt.Edge.RightEdge
        if global_pos.y() - frame.top() < self.HIT_WIDTH:
            edges |= Qt.Edge.TopEdge
        elif frame.bottom() - global_pos.y() < self.HIT_WIDTH:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _set_cursor(self, edges: Qt.Edge) -> None:
        shape = self._cursor_for_edges(edges)
        if shape is None:
            self._clear_cursor()
        elif self._current_shape != shape:
            if self._active:
                QApplication.restoreOverrideCursor()
            QApplication.setOverrideCursor(shape)
            self._active = True
            self._current_shape = shape

    @staticmethod
    def _cursor_for_edges(edges: Qt.Edge) -> Qt.CursorShape | None:
        horizontal = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        vertical = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        if horizontal and vertical:
            if bool(edges & Qt.Edge.LeftEdge) == bool(edges & Qt.Edge.TopEdge):
                return Qt.CursorShape.SizeFDiagCursor
            return Qt.CursorShape.SizeBDiagCursor
        if horizontal:
            return Qt.CursorShape.SizeHorCursor
        if vertical:
            return Qt.CursorShape.SizeVerCursor
        return None

    def _start_system_resize(self, edges: Qt.Edge) -> bool:
        handle = self._window.windowHandle()
        return bool(handle and handle.startSystemResize(edges))

    def _resize_manually(self, global_pos: QPoint) -> None:
        delta = global_pos - self._drag_origin
        geometry = QRect(self._drag_geometry)
        if self._drag_edges & Qt.Edge.LeftEdge:
            geometry.setLeft(geometry.left() + delta.x())
        if self._drag_edges & Qt.Edge.RightEdge:
            geometry.setRight(geometry.right() + delta.x())
        if self._drag_edges & Qt.Edge.TopEdge:
            geometry.setTop(geometry.top() + delta.y())
        if self._drag_edges & Qt.Edge.BottomEdge:
            geometry.setBottom(geometry.bottom() + delta.y())
        self._window.setGeometry(geometry.normalized())

    def _clear_cursor(self, *_: object) -> None:
        if self._active:
            QApplication.restoreOverrideCursor()
            self._active = False
            self._current_shape = None

    def _heal_cursor(self) -> None:
        if self._drag_edges:
            return
        if self._window.isMaximized() or self._window.isFullScreen():
            self._clear_cursor()
            return
        pos = QCursor.pos()
        if not self._window.frameGeometry().contains(pos):
            self._clear_cursor()
        else:
            self._set_cursor(self._edges_at(pos))
