"""Reliable resize cursors and hit targets for top-level windows and headers."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QMouseEvent, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QHeaderView, QMainWindow, QWidget

from ..core.theme_manager import ThemeManager


class DividerHeaderView(QHeaderView):
    """Header view that draws subtle, inset column dividers (Finder style).

    The divider is a crisp, low-contrast hairline centred vertically on the
    right edge of every section except the last visible one, so columns are
    distinguishable without a heavy full-height border.
    """

    DIVIDER_HEIGHT_RATIO = 0.55
    DIVIDER_ALPHA = 220

    def __init__(self, orientation: Qt.Orientation, parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)

    def paintSection(self, painter: QPainter, rect: QRect, logical_index: int) -> None:
        super().paintSection(painter, rect, logical_index)
        if self.orientation() != Qt.Orientation.Horizontal or not rect.isValid():
            return
        visual = self.visualIndex(logical_index)
        for later in range(visual + 1, self.count()):
            if not self.isSectionHidden(self.logicalIndex(later)):
                break
        else:
            return  # last visible section: no trailing divider
        try:
            tokens = ThemeManager.instance().tokens()
            color = QColor(tokens.hairline)
        except Exception:
            color = QColor(self.palette().color(QPalette.ColorRole.WindowText))
        color.setAlpha(self.DIVIDER_ALPHA)
        height = max(8, int(rect.height() * self.DIVIDER_HEIGHT_RATIO))
        top = rect.top() + (rect.height() - height) // 2
        # Use fillRect with 1-point width to ensure pixel-perfect rendering across all DPIs
        painter.fillRect(QRect(rect.right(), top, 1, height), color)


class HeaderResizeCursorController(QObject):
    """Make header column resizing forgiving *and* consistent with the cursor.

    Qt only starts a section resize within a couple of pixels of a boundary;
    anywhere else a press starts a section *move* (or a sort click).  Showing
    a resize cursor in a wider zone while leaving Qt's narrow hit test in place
    made the cursor lie: dragging in the outer part of the zone moved the whole
    column.  This controller therefore owns the gesture: a left press inside
    the zone (``HIT_RADIUS`` around the nearest interactive boundary) is
    consumed and the drag resizes that section directly, so what the cursor
    promises is exactly what happens.
    """

    HIT_RADIUS = 8
    drag_finished = Signal()

    def __init__(self, header: QHeaderView) -> None:
        super().__init__(header)
        self._header = header
        self._viewport = header.viewport()
        self._active = False
        self._drag_section = -1
        self._drag_origin_x = 0
        self._drag_origin_size = 0
        self._viewport.installEventFilter(self)

    @property
    def is_dragging(self) -> bool:
        return self._drag_section >= 0

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        viewport = getattr(self, "_viewport", None)
        if viewport is None or watched is not viewport:
            return False
        etype = event.type()
        if etype == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            if self._drag_section >= 0:
                self._drag_to(event.position().toPoint().x())
                return True
            self._update_cursor(event.position().toPoint())
        elif etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                section = self._section_at(event.position().toPoint())
                if section >= 0:
                    self._drag_section = section
                    self._drag_origin_x = event.position().toPoint().x()
                    self._drag_origin_size = self._header.sectionSize(section)
                    self._set_cursor()
                    return True
        elif etype == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton and self._drag_section >= 0:
                self._drag_section = -1
                self._update_cursor(event.position().toPoint())
                self.drag_finished.emit()
                return True
        elif etype == QEvent.Type.MouseButtonDblClick and isinstance(event, QMouseEvent):
            # Swallow double clicks on a boundary so they never sort/move.
            if self._section_at(event.position().toPoint()) >= 0:
                section = self._section_at(event.position().toPoint())
                self._header.sectionHandleDoubleClicked.emit(section)
                return True
        elif etype == QEvent.Type.Leave:
            if self._drag_section < 0:
                self._clear_cursor()
        return False

    def _section_at(self, position: QPoint) -> int:
        """Return the section whose right boundary is nearest ``position``.

        Returns -1 when no resizable boundary is within ``HIT_RADIUS``.
        """
        header = self._header
        best = -1
        best_dist = self.HIT_RADIUS + 1
        last_visual = -1
        if header.stretchLastSection():
            for visual in range(header.count() - 1, -1, -1):
                if not header.isSectionHidden(header.logicalIndex(visual)):
                    last_visual = visual
                    break
        for section in range(header.count()):
            if header.isSectionHidden(section):
                continue
            if header.sectionResizeMode(section) != QHeaderView.ResizeMode.Interactive:
                continue
            if header.visualIndex(section) == last_visual:
                # A stretched last section cannot be resized by the user.
                continue
            boundary = header.sectionViewportPosition(section) + header.sectionSize(section)
            dist = abs(position.x() - boundary)
            if dist < best_dist:
                best, best_dist = section, dist
        return best

    def _drag_to(self, x: int) -> None:
        new_size = self._drag_origin_size + (x - self._drag_origin_x)
        new_size = max(new_size, self._header.minimumSectionSize(), 1)
        self._header.resizeSection(self._drag_section, new_size)

    def _update_cursor(self, position: QPoint) -> None:
        if self._section_at(position) >= 0:
            self._set_cursor()
        else:
            self._clear_cursor()

    def _set_cursor(self) -> None:
        if not self._active:
            self._viewport.setCursor(Qt.CursorShape.SplitHCursor)
            self._active = True

    def _clear_cursor(self, *_: object) -> None:
        if self._active:
            self._viewport.unsetCursor()
            self._active = False


class WindowEdgeResizeController(QObject):
    """Extend top-level resize feedback and dragging into the client edge."""

    HIT_WIDTH = 16
    _HANDLED_EVENTS = frozenset(
        {
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.Leave,
        }
    )

    def __init__(self, window: QMainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._active = False
        self._current_shape: Qt.CursorShape | None = None
        self._drag_edges = Qt.Edge(0)
        self._drag_origin = QPoint()
        self._drag_geometry = QRect()
        self._enable_mouse_tracking(window)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        self._heal_timer = QTimer(self)
        self._heal_timer.setInterval(150)
        self._heal_timer.timeout.connect(self._heal_cursor)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()
        if etype not in self._HANDLED_EVENTS:
            return False
        if not hasattr(self, "_window"):
            return False
        if not isinstance(watched, QWidget) or watched.window() is not self._window:
            return False
        if self._window.isMaximized() or self._window.isFullScreen():
            self._clear_cursor()
            return False

        if etype == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            global_pos = event.globalPosition().toPoint()
            if self._drag_edges:
                self._resize_manually(global_pos)
                return True
            self._set_cursor(self._edges_at(global_pos))
        elif etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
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
        elif etype == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton and self._drag_edges:
                self._drag_edges = Qt.Edge(0)
                self._window.releaseMouse()
                self._set_cursor(
                    self._edges_at(event.globalPosition().toPoint())
                )
                return True
        elif etype == QEvent.Type.Leave and not self._drag_edges:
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
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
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
            if not self._heal_timer.isActive():
                self._heal_timer.start()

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
        if self._heal_timer.isActive():
            self._heal_timer.stop()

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
