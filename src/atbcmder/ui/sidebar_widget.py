"""Scheme A Finder-style sidebar: collapsible Places pane above the Folder tree."""
from __future__ import annotations

import logging
import math
import os

from PySide6.QtCore import QEvent, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QColor,
)
from PySide6.QtWidgets import (
    QMenu,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid as shiboken_is_valid

from ..core.background_call import BackgroundCall
from ..core.config import Config
from ..core.i18n import tr
from ..core.theme_manager import ThemeManager
from .icons import get_symbol_icon
from .sidebar_data import (
    SidebarItem,
    SidebarSection,
    collect_sidebar_sections,
    remove_bookmark_path,
)
from .theme_binding import bind_theme
from .tree_view import DirTreeView

logger = logging.getLogger(__name__)


def _normalize_match_path(path: str) -> str:
    if not path:
        return ""
    if "://" in path:
        return path.rstrip("/")
    return os.path.normpath(path)


class SidebarSectionHeader(QWidget):
    """Subtle collapsible section heading matching macOS Finder sidebar typography."""

    toggled = Signal(bool)

    def __init__(self, key: str, title: str, expanded: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self._title = title
        self._expanded = expanded
        self._hovered = False
        self.setFixedHeight(24)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(title)
        bind_theme(self, self._repaint_on_theme)

    def _repaint_on_theme(self) -> None:
        self.update()

    def set_title(self, title: str) -> None:
        self._title = title
        self.setAccessibleName(title)
        self.update()

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        if self._expanded != expanded:
            self._expanded = expanded
            self.update()

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._expanded = not self._expanded
            self.toggled.emit(self._expanded)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        tm = ThemeManager.instance()
        tokens = tm.tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        try:
            font = QFont(self.font())
            font.setPointSize(max(10, font.pointSize() - 2) if font.pointSize() > 0 else 11)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            color = QColor(tokens.text if self._hovered else tokens.secondary)
            painter.setPen(color)
            text_rect = QRect(12, 2, max(0, self.width() - 34), self.height() - 2)
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                self._title,
            )
            if self._hovered or not self._expanded:
                cx = self.width() - 14.0
                cy = self.height() / 2.0 + 1.0
                arm = 3.0
                path = QPainterPath()
                if self._expanded:
                    path.moveTo(cx - arm, cy - arm * 0.5)
                    path.lineTo(cx, cy + arm * 0.55)
                    path.lineTo(cx + arm, cy - arm * 0.5)
                else:
                    path.moveTo(cx - arm * 0.5, cy - arm)
                    path.lineTo(cx + arm * 0.55, cy)
                    path.lineTo(cx - arm * 0.5, cy + arm)
                pen = QPen(color, 1.4)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(path)
        finally:
            painter.end()


class SidebarItemRow(QWidget):
    """Single rounded-capsule row inside the Finder sidebar places pane."""

    activated = Signal(object)  # SidebarItem
    open_in_new_tab_requested = Signal(str)
    eject_requested = Signal(str)
    remove_bookmark_requested = Signal(str)
    refresh_requested = Signal()
    drop_requested = Signal(list, str, Qt.DropAction)

    CORNER_RADIUS = 6.0
    INSET_X = 6
    ROW_HEIGHT = 26

    def __init__(self, item: SidebarItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self._active = False
        self._hovered = False
        self._eject_hovered = False
        self._drop_target = False
        self.setFixedHeight(self.ROW_HEIGHT)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(item.label)
        if item.tooltip:
            self.setToolTip(item.tooltip)
        # Allow dropping local files onto local folder/volume/cloud sidebar rows.
        self.setAcceptDrops(bool(item.path) and "://" not in item.path)
        bind_theme(self, self._repaint_on_theme)

    def _repaint_on_theme(self) -> None:
        self.update()

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def _eject_rect(self) -> QRect:
        size = 18
        x = self.width() - self.INSET_X - size - 4
        y = (self.height() - size) // 2
        return QRect(x, y, size, size)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._eject_hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.item.ejectable:
            over_eject = self._eject_rect().contains(event.position().toPoint())
            if over_eject != self._eject_hovered:
                self._eject_hovered = over_eject
                self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.MiddleButton:
            self.open_in_new_tab_requested.emit(self.item.path)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            if self.item.ejectable and self._eject_rect().contains(pos):
                self.eject_requested.emit(self.item.path)
            else:
                self.activated.emit(self.item)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        act_new_tab = menu.addAction(tr("Open in New Tab"))
        act_new_tab.triggered.connect(lambda: self.open_in_new_tab_requested.emit(self.item.path))
        if self.item.ejectable:
            act_eject = menu.addAction(tr("Eject"))
            act_eject.triggered.connect(lambda: self.eject_requested.emit(self.item.path))
        if self.item.is_bookmark:
            act_remove = menu.addAction(tr("Remove"))
            act_remove.triggered.connect(
                lambda: self.remove_bookmark_requested.emit(self.item.raw_bookmark_path or self.item.path)
            )
        menu.addSeparator()
        act_refresh = menu.addAction(tr("Refresh"))
        act_refresh.triggered.connect(self.refresh_requested.emit)
        menu.exec(event.globalPos())

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if "://" not in self.item.path and event.mimeData().hasFormat("text/uri-list"):
            self._drop_target = True
            self.update()
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if "://" not in self.item.path and event.mimeData().hasFormat("text/uri-list"):
            try:
                modifiers = event.modifiers()
                if modifiers & Qt.KeyboardModifier.ControlModifier:
                    event.setDropAction(Qt.DropAction.MoveAction)
                elif modifiers & Qt.KeyboardModifier.AltModifier:
                    event.setDropAction(Qt.DropAction.CopyAction)
            except TypeError:
                pass
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        if self._drop_target:
            self._drop_target = False
            self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_target = False
        self.update()
        if "://" not in self.item.path and event.mimeData().hasFormat("text/uri-list"):
            paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
            if paths:
                action = Qt.DropAction.CopyAction
                try:
                    modifiers = event.modifiers()
                    if modifiers & Qt.KeyboardModifier.ControlModifier:
                        action = Qt.DropAction.MoveAction
                    elif modifiers & Qt.KeyboardModifier.AltModifier:
                        action = Qt.DropAction.CopyAction
                except TypeError:
                    pass
                self.drop_requested.emit(paths, self.item.path, action)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def paintEvent(self, event) -> None:
        tm = ThemeManager.instance()
        tokens = tm.tokens()
        window = self.window()
        active_window = bool(window.isActiveWindow()) if (window is not None and window.isVisible()) else True

        fill_color: QColor | None = None
        text_color = QColor(tokens.text)
        icon_color = tokens.accent
        outline_color: QColor | None = None
        weight = QFont.Weight.Normal

        if self._drop_target:
            fill_color = QColor(tokens.file_current)
            text_color = QColor(tokens.file_current_text)
            icon_color = tokens.file_current_text
            outline_color = QColor(tokens.focus)
            weight = QFont.Weight.DemiBold
        elif self._active:
            if active_window:
                fill_color = QColor(tokens.file_current)
                text_color = QColor(tokens.file_current_text)
                icon_color = tokens.file_current_text
            else:
                fill_color = QColor(tokens.file_inactive)
                text_color = QColor(tokens.file_inactive_text)
                icon_color = tokens.file_inactive_text
            weight = QFont.Weight.DemiBold
        elif self._hovered:
            fill_color = QColor(tokens.chrome_hover)

        painter = QPainter(self)
        try:
            if fill_color is not None or outline_color is not None:
                pill = QRectF(
                    self.INSET_X,
                    1.0,
                    max(0.0, self.width() - self.INSET_X * 2.0),
                    max(0.0, self.height() - 2.0),
                )
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setBrush(fill_color if fill_color is not None else Qt.BrushStyle.NoBrush)
                if outline_color is not None:
                    painter.setPen(QPen(outline_color, 2.0))
                else:
                    painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(pill, self.CORNER_RADIUS, self.CORNER_RADIUS)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

            # Icon
            icon_size = 16
            icon_x = self.INSET_X + 8
            icon_y = (self.height() - icon_size) // 2
            icon = get_symbol_icon(self.item.icon_name, size=icon_size, color=icon_color)
            icon.paint(painter, QRect(icon_x, icon_y, icon_size, icon_size), Qt.AlignmentFlag.AlignCenter)

            # Eject affordance on hover/active for removable or network mounts
            reserve_right = self.INSET_X + 6
            if self.item.ejectable:
                er = self._eject_rect()
                reserve_right = self.width() - er.left() + 4
                if self._hovered or self._active:
                    if self._eject_hovered:
                        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(QColor(tokens.inactive))
                        painter.drawRoundedRect(QRectF(er), 4.0, 4.0)
                        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                    eject_color = tokens.text if self._eject_hovered else tokens.secondary
                    eject_icon = get_symbol_icon("eject", size=12, color=eject_color)
                    eject_icon.paint(
                        painter,
                        QRect(er.left() + 3, er.top() + 3, 12, 12),
                        Qt.AlignmentFlag.AlignCenter,
                    )

            # Label
            text_left = icon_x + icon_size + 7
            text_w = max(0, self.width() - reserve_right - text_left)
            if text_w > 0:
                font = QFont(self.font())
                font.setWeight(weight)
                painter.setFont(font)
                painter.setPen(text_color)
                display = painter.fontMetrics().elidedText(
                    self.item.label, Qt.TextElideMode.ElideMiddle, text_w
                )
                painter.drawText(
                    QRect(text_left, 0, text_w, self.height()),
                    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                    display,
                )
        finally:
            painter.end()


class FinderSidebarWidget(QWidget):
    """Scheme A sidebar: collapsible Finder places pane above the folder tree."""

    _MIN_SPLIT_RATIO = 0.1
    _MAX_SPLIT_RATIO = 0.9
    _KNOWN_SECTIONS = frozenset({"favorites", "bookmarks", "cloud", "locations", "network", "folders"})

    path_selected = Signal(object)  # SidebarItem or str
    open_in_new_tab_requested = Signal(str)
    eject_requested = Signal(str)
    drop_requested = Signal(list, str, Qt.DropAction)

    def __init__(self, root_path: str = "/", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("FinderSidebarContainer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._current_path = ""
        self._split_ratio = self._load_split_ratio()
        self._collapsed_sections = self._load_collapsed_sections()
        self._item_rows: list[SidebarItemRow] = []
        self._section_headers: dict[str, SidebarSectionHeader] = {}
        self._section_bodies: dict[str, QWidget] = {}
        self._places_populated = False
        self._refresh_calls: list[BackgroundCall] = []
        self._ratio_save_timer = QTimer(self)
        self._ratio_save_timer.setSingleShot(True)
        self._ratio_save_timer.setInterval(250)
        self._ratio_save_timer.timeout.connect(self._flush_split_ratio_save)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Vertical, self)
        self.splitter.setObjectName("SidebarVerticalSplitter")
        self.splitter.setHandleWidth(1)
        self.splitter.setChildrenCollapsible(False)

        # Top pane: scrollable Places sections
        self.places_scroll = QScrollArea(self)
        self.places_scroll.setObjectName("SidebarPlacesScroll")
        self.places_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.places_scroll.setWidgetResizable(True)
        self.places_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.places_scroll.setMinimumHeight(0)

        self._places_content = QWidget(self.places_scroll)
        self._places_content.setObjectName("SidebarPlacesContent")
        self._places_layout = QVBoxLayout(self._places_content)
        self._places_layout.setContentsMargins(0, 4, 0, 6)
        self._places_layout.setSpacing(2)
        self._places_layout.addStretch(1)
        self.places_scroll.setWidget(self._places_content)

        # Bottom pane: Folders header + DirTreeView
        self.folders_container = QWidget(self)
        self.folders_container.setObjectName("SidebarFoldersContainer")
        self.folders_container.setMinimumHeight(0)
        folders_layout = QVBoxLayout(self.folders_container)
        folders_layout.setContentsMargins(0, 2, 0, 0)
        folders_layout.setSpacing(0)

        self._folders_header = SidebarSectionHeader(
            "folders",
            tr("Folders"),
            expanded=("folders" not in self._collapsed_sections),
            parent=self.folders_container,
        )
        self._folders_header.toggled.connect(self._on_folders_toggled)
        self.tree_view = DirTreeView(root_path, self.folders_container)
        self.tree_view.path_selected.connect(self.path_selected.emit)
        folders_layout.addWidget(self._folders_header)
        folders_layout.addWidget(self.tree_view, 1)

        self.splitter.addWidget(self.places_scroll)
        self.splitter.addWidget(self.folders_container)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        root_layout.addWidget(self.splitter)

        bind_theme(self, self._apply_theme_style)

    @classmethod
    def _load_split_ratio(cls) -> float:
        raw = Config().get("ui", "sidebar_split_ratio", default=0.5)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return 0.5
        if not math.isfinite(value):
            return 0.5
        return max(cls._MIN_SPLIT_RATIO, min(cls._MAX_SPLIT_RATIO, value))

    @classmethod
    def _load_collapsed_sections(cls) -> set[str]:
        raw = Config().get("ui", "sidebar_collapsed_sections", default=[])
        if not isinstance(raw, list):
            return set()
        return {str(k) for k in raw if isinstance(k, str) and k in cls._KNOWN_SECTIONS}

    def _flush_split_ratio_save(self) -> None:
        Config().save()

    def _save_collapsed_sections(self) -> None:
        cfg = Config()
        cfg.set("ui", "sidebar_collapsed_sections", sorted(self._collapsed_sections))
        cfg.save()

    def _on_splitter_moved(self, _pos: int, _index: int) -> None:
        if not self.places_scroll.isVisible() or not self._folders_header.is_expanded():
            return
        sizes = self.splitter.sizes()
        total = sum(sizes)
        if total <= 0:
            return
        self._split_ratio = max(self._MIN_SPLIT_RATIO, min(self._MAX_SPLIT_RATIO, sizes[0] / total))
        Config().set("ui", "sidebar_split_ratio", round(self._split_ratio, 4))
        self._ratio_save_timer.start()

    def _apply_split_ratio(self) -> None:
        if not self.places_scroll.isVisible() or not self._folders_header.is_expanded():
            return
        total = self.splitter.height() or self.height()
        if total < 40:
            return
        top = round(total * self._split_ratio)
        self.splitter.setSizes([top, total - top])

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_split_ratio()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_split_ratio()

    def _apply_theme_style(self, _theme: str = "") -> None:
        is_stylish = ThemeManager.instance().get_theme() == "stylish"
        self.places_scroll.setVisible(is_stylish)
        self._folders_header.setVisible(is_stylish)
        self.splitter.setHandleWidth(1 if is_stylish else 0)
        if is_stylish:
            if not self._places_populated:
                self.refresh_places()
            if "folders" in self._collapsed_sections:
                self.tree_view.hide()
                self.folders_container.setMaximumHeight(self._folders_header.height() + 4)
            else:
                self.folders_container.setMaximumHeight(16777215)
                self._apply_split_ratio()
        else:
            self.folders_container.setMaximumHeight(16777215)
            if not self.isHidden():
                self.tree_view.show()

    def _on_folders_toggled(self, expanded: bool) -> None:
        if not expanded:
            self._collapsed_sections.add("folders")
            self.tree_view.hide()
            self.folders_container.setMaximumHeight(self._folders_header.height() + 4)
        else:
            self._collapsed_sections.discard("folders")
            self._folders_header.set_expanded(True)
            self.folders_container.setMaximumHeight(16777215)
            self.tree_view.show()
            self._apply_split_ratio()
        self._save_collapsed_sections()

    def _on_section_toggled(self, key: str, expanded: bool) -> None:
        if expanded:
            self._collapsed_sections.discard(key)
        else:
            self._collapsed_sections.add(key)
        body = self._section_bodies.get(key)
        if body is not None:
            body.setVisible(expanded)
        self._save_collapsed_sections()

    def _on_remove_bookmark(self, raw_path: str) -> None:
        if remove_bookmark_path(raw_path):
            self.refresh_places()

    def _clear_places(self) -> None:
        self._item_rows.clear()
        self._section_headers.clear()
        self._section_bodies.clear()
        while self._places_layout.count() > 0:
            item = self._places_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def set_sections(self, sections: tuple[SidebarSection, ...]) -> None:
        """Render the given sidebar sections inside the top Places scroll area."""
        self._clear_places()
        for section in sections:
            expanded = section.key not in self._collapsed_sections
            header = SidebarSectionHeader(
                section.key,
                section.title,
                expanded=expanded,
                parent=self._places_content,
            )
            body = QWidget(self._places_content)
            body.setObjectName("SidebarPlacesContent")
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 4)
            body_layout.setSpacing(1)
            for entry in section.items:
                row = SidebarItemRow(entry, body)
                row.activated.connect(self.path_selected.emit)
                row.open_in_new_tab_requested.connect(self.open_in_new_tab_requested.emit)
                row.eject_requested.connect(self.eject_requested.emit)
                row.remove_bookmark_requested.connect(self._on_remove_bookmark)
                row.refresh_requested.connect(self.refresh_places)
                row.drop_requested.connect(self.drop_requested.emit)
                body_layout.addWidget(row)
                self._item_rows.append(row)
            body.setVisible(expanded)
            header.toggled.connect(lambda exp, k=section.key: self._on_section_toggled(k, exp))
            self._places_layout.addWidget(header)
            self._places_layout.addWidget(body)
            self._section_headers[section.key] = header
            self._section_bodies[section.key] = body
        self._places_layout.addStretch(1)
        self._places_populated = True
        self._sync_row_highlights()

    def refresh_places(self, *, sync: bool = False) -> None:
        """Refresh Places sections, running collection off the GUI thread by default."""
        if sync:
            self.set_sections(collect_sidebar_sections())
            return

        call = BackgroundCall(collect_sidebar_sections, parent=self)
        self._refresh_calls.append(call)

        def _finish(sections: object, c: BackgroundCall = call) -> None:
            if c in self._refresh_calls:
                self._refresh_calls.remove(c)
            if not shiboken_is_valid(self):
                return
            if isinstance(sections, tuple):
                self.set_sections(sections)

        call.finished.connect(_finish)
        done, result = call.start(grace_ms=80)
        if done:
            _finish(result)

    def _sync_row_highlights(self) -> None:
        target = _normalize_match_path(self._current_path)
        for row in self._item_rows:
            if not shiboken_is_valid(row):
                continue
            row.set_active(bool(target) and _normalize_match_path(row.item.path) == target)

    def sync_to_path(self, path: str) -> None:
        """Highlight any matching Place row and sync the lower Folder tree."""
        self._current_path = path
        self._sync_row_highlights()
        self.tree_view.sync_to_path(path)

    def retranslate_ui(self) -> None:
        """Re-apply translated section headings and localized folder names."""
        self._folders_header.set_title(tr("Folders"))
        self.refresh_places(sync=True)
