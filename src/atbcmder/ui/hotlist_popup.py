"""Searchable bookmarks popup positioned within its owning file panel."""
import logging
import os
import posixpath
import sys
from typing import Any
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QWidget, QHBoxLayout, QApplication, QBoxLayout, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QEvent, QObject, QRect
from PySide6.QtGui import QMouseEvent, QShowEvent, QHideEvent, QCloseEvent, QInputMethodEvent
from atbcmder.core.i18n import tr
from atbcmder.core.hotlist_config import HotlistConfig
from .icons import get_symbol_icon
from .empty_state import EmptyStateWidget

logger = logging.getLogger(__name__)


def add_path_to_hotlist(cfg: Any, path: str) -> bool:
    """Append *path* to the directory hotlist stored in *cfg*.

    Returns ``True`` when a new entry was added and ``False`` when *path* is
    empty or already present (the hotlist never holds duplicates).
    """
    if not path:
        return False
    clean_path = path.rstrip(os.sep) if path != os.sep else path
    if clean_path.startswith("vfs://"):
        name = posixpath.basename(clean_path) or path
    else:
        name = os.path.basename(clean_path) or path
    items = list(cfg.get("hotlist", "items", default=[]) or [])
    if any(isinstance(i, dict) and i.get("path") == path for i in items):
        return False
    items.append({"name": name, "path": path})
    cfg.set("hotlist", "items", items)
    cfg.save()
    return True


class HotlistPopup(QFrame):
    navigate_requested = Signal(str)
    configure_requested = Signal()

    def __init__(self, cfg: HotlistConfig | None = None, current_path: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # On macOS, Qt.WindowType.Popup prevents the window from becoming a Key Window
        # (canBecomeKeyWindow returns False), which completely disconnects the macOS
        # Text Services Manager / IME, preventing Chinese/CJK input.
        # Qt.WindowType.Tool allows canBecomeKeyWindow=True and full IME composition.
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        self.setMinimumWidth(360)
        self.setObjectName("hotlistPopup")
        
        self._cfg = cfg if isinstance(cfg, HotlistConfig) else HotlistConfig()
        self._current_path = current_path
        self._anchor_widget: QWidget | None = None
        self._is_composing: bool = False
        self._app_filter_installed: bool = False
        self.destroyed.connect(lambda: self._remove_app_filter())
        
        # Stylize the popup card with border and background
        self.setStyleSheet("""
            QFrame#hotlistPopup {
                background-color: palette(window);
                border: 1px solid palette(mid);
                border-radius: 8px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("Search bookmarks..."))
        self.search_edit.textChanged.connect(self._filter_list)
        self.search_edit.returnPressed.connect(self._on_search_return_pressed)
        layout.addWidget(self.search_edit)
        
        self.list_widget = QListWidget()
        self.list_widget.itemActivated.connect(self._on_item_activated)
        self.list_widget.itemClicked.connect(self._on_item_activated)
        layout.addWidget(self.list_widget)

        # Empty state placeholder
        self.empty_state = EmptyStateWidget(
            tr("No Bookmarks Found"),
            tr("Click 'Add Current Directory' to bookmark."),
            icon_name="star",
            parent=self
        )
        self.empty_state.title_label.setWordWrap(True)
        self.empty_state.layout().setContentsMargins(12, 12, 12, 12)
        layout.addWidget(self.empty_state)
        self.empty_state.hide()
        
        self._populate_list()
        
        btn_layout = QHBoxLayout()
        self.btn_add = QPushButton(tr("Add Current Directory"))
        self.btn_add.setIcon(get_symbol_icon("plus", size=14))
        self.btn_add.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_add.clicked.connect(self._add_current)
        
        self.btn_config = QPushButton(tr("Configure..."))
        self.btn_config.setIcon(get_symbol_icon("settings", size=14))
        self.btn_config.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_config.clicked.connect(self._on_configure)
        for button in (self.btn_add, self.btn_config):
            button.setAccessibleName(button.text())
            button.setToolTip(button.text())
        
        focus_style = """
            QPushButton:focus {
                border: 2px solid palette(highlight);
                background-color: palette(highlight);
                color: palette(highlightedText);
                outline: none;
            }
        """
        self.btn_add.setStyleSheet(focus_style)
        self.btn_config.setStyleSheet(focus_style)
        
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_config)
        layout.addLayout(btn_layout)
        self._buttons_layout = btn_layout
        
        self.search_edit.installEventFilter(self)
        self.list_widget.installEventFilter(self)
        self.list_widget.viewport().installEventFilter(self)
        self.btn_add.installEventFilter(self)
        self.btn_config.installEventFilter(self)

    def _populate_list(self) -> None:
        items = self._cfg.get("hotlist", "items", default=[])
        for item in items:
            name = item.get("name", "")
            path = item.get("path", "")
            display = f"{name} — {path}" if name else path
            li = QListWidgetItem(display)
            li.setData(Qt.ItemDataRole.UserRole, path)
            li.setData(Qt.ItemDataRole.UserRole + 1, name)
            self.list_widget.addItem(li)
            
        if self.list_widget.count() == 0:
            self.list_widget.hide()
            self.empty_state.show()
        else:
            self.list_widget.show()
            self.empty_state.hide()
            self.list_widget.setCurrentRow(0)
            
    def _filter_list(self, text: str) -> None:
        text = text.casefold()
        first_visible = None
        visible_count = 0
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            path = str(item.data(Qt.ItemDataRole.UserRole)).casefold()
            name = str(item.data(Qt.ItemDataRole.UserRole + 1)).casefold()
            matches = (text in path) or (text in name)
            item.setHidden(not matches)
            if matches:
                visible_count += 1
                if first_visible is None:
                    first_visible = item
                
        if visible_count == 0 and self.list_widget.count() > 0:
            self.empty_state.set_text(tr("No Matches"), tr("No bookmarks match your search."))
            self.empty_state.show()
            self.list_widget.hide()
        elif visible_count == 0:
            self.empty_state.set_text(tr("No Bookmarks Found"), tr("Click 'Add Current Directory' to bookmark."))
            self.empty_state.show()
            self.list_widget.hide()
        else:
            self.empty_state.hide()
            self.list_widget.show()
            if first_visible:
                self.list_widget.setCurrentItem(first_visible)
        if self.isVisible():
            self._fit_empty_state()
            
    def _on_item_activated(self, item: QListWidgetItem) -> None:
        path = str(item.data(Qt.ItemDataRole.UserRole))
        self.navigate_requested.emit(path)
        self.close()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.activateWindow()
        self.raise_()
        if not self._app_filter_installed:
            app = QApplication.instance()
            if app:
                app.installEventFilter(self)
                self._app_filter_installed = True

    def hideEvent(self, event: QHideEvent) -> None:
        self._remove_app_filter()
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._remove_app_filter()
        super().closeEvent(event)

    def _remove_app_filter(self) -> None:
        if getattr(self, "_app_filter_installed", False):
            self._app_filter_installed = False
            app = QApplication.instance()
            if app:
                try:
                    app.removeEventFilter(self)
                except Exception as exc:
                    logger.debug("Failed to remove app event filter: %s", exc)

    def __del__(self) -> None:
        if sys.is_finalizing():
            return
        try:
            self._remove_app_filter()
        except Exception as exc:
            logger.debug("HotlistPopup __del__ cleanup failed: %s", exc)

    def changeEvent(self, event: QEvent) -> None:
        """Dismiss popup when active window focus is lost to another application."""
        if event.type() == QEvent.Type.ActivationChange:
            if not self.isActiveWindow() and not getattr(self, "_is_composing", False):
                self.close()
        super().changeEvent(event)

    def _select_edge_visible_item(self, *, first: bool) -> None:
        count = self.list_widget.count()
        indices = range(count) if first else range(count - 1, -1, -1)
        for idx in indices:
            item = self.list_widget.item(idx)
            if item is not None and not item.isHidden():
                self.list_widget.setCurrentRow(idx)
                return

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        # 1. Global outside-click and app-deactivate detection via app filter
        if event.type() == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            global_pos = event.globalPosition().toPoint()
            # If clicking inside this popup, let the click proceed naturally
            if self.isVisible() and self.frameGeometry().contains(global_pos):
                return False
            # If clicking the anchor button that opened this popup, consume and close
            if (
                getattr(self, "_anchor_widget", None)
                and self._anchor_widget.isVisible()
                and self._anchor_widget.rect().contains(
                    self._anchor_widget.mapFromGlobal(global_pos)
                )
            ):
                self.close()
                return True
            # If clicking outside popup, dismiss popup and let click propagate
            if self.isVisible():
                self.close()
                return False

        if event.type() == QEvent.Type.ApplicationDeactivate:
            self.close()
            return False

        # 2. Track IME composition on the search edit
        if obj == self.search_edit and event.type() == QEvent.Type.InputMethod:
            if isinstance(event, QInputMethodEvent):
                self._is_composing = bool(event.preeditString())

        # 3. Key press handling
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()

            # Escape dismisses popup unless IME is actively composing
            if key == Qt.Key.Key_Escape:
                if not getattr(self, "_is_composing", False):
                    self.close()
                    return True

            if obj == self.search_edit:
                modifiers = event.modifiers()
                has_cmd_or_ctrl = bool(modifiers & (Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ControlModifier))

                if has_cmd_or_ctrl:
                    if key in (Qt.Key.Key_Home, Qt.Key.Key_Up, Qt.Key.Key_Left):
                        self._select_edge_visible_item(first=True)
                        return True
                    elif key in (Qt.Key.Key_End, Qt.Key.Key_Down, Qt.Key.Key_Right):
                        self._select_edge_visible_item(first=False)
                        return True

                # Only redirect navigation keys to list when IME is NOT composing
                if not getattr(self, "_is_composing", False) and key in (
                    Qt.Key.Key_Up, Qt.Key.Key_Down,
                    Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
                ):
                    self.list_widget.keyPressEvent(event)
                    return True
                
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                is_back = (key == Qt.Key.Key_Backtab) or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                chain = [self.search_edit, self.list_widget, self.btn_add, self.btn_config]
                
                focused = QApplication.focusWidget()
                if focused == self.list_widget or focused == self.list_widget.viewport():
                    current = self.list_widget
                elif focused == self.search_edit:
                    current = self.search_edit
                elif focused == self.btn_add:
                    current = self.btn_add
                elif focused == self.btn_config:
                    current = self.btn_config
                else:
                    if obj == self.list_widget or obj == self.list_widget.viewport():
                        current = self.list_widget
                    else:
                        current = obj

                if current in chain:
                    idx = chain.index(current)
                    if is_back:
                        next_obj = chain[(idx - 1) % len(chain)]
                    else:
                        next_obj = chain[(idx + 1) % len(chain)]
                    
                    next_obj.setFocus(Qt.FocusReason.TabFocusReason)
                    return True
            
            # Allow Enter/Return to click the buttons if they have focus
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                focused = QApplication.focusWidget()
                if focused == self.btn_add:
                    self.btn_add.click()
                    return True
                elif focused == self.btn_config:
                    self.btn_config.click()
                    return True
                    
        return super().eventFilter(obj, event)

    def _on_search_return_pressed(self) -> None:
        if getattr(self, "_is_composing", False):
            return

        current = self.list_widget.currentItem()
        if current and not current.isHidden():
            self._on_item_activated(current)
            return

        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if not item.isHidden():
                self._on_item_activated(item)
                break
        
    def _add_current(self) -> None:
        if not self._current_path:
            return
        add_path_to_hotlist(self._cfg, self._current_path)
        self.close()

    def _on_configure(self) -> None:
        self.configure_requested.emit()
        self.close()

    def _fit_empty_state(self) -> None:
        """Allocate wrapped labels their actual height at the constrained width."""
        if self.empty_state.isHidden():
            return
        self.layout().activate()
        self.empty_state.layout().setGeometry(self.empty_state.contentsRect())
        for label in (self.empty_state.title_label, self.empty_state.desc_label):
            label.setMinimumHeight(max(0, label.heightForWidth(label.width())))
        required_height = self.layout().totalHeightForWidth(self.width())
        if required_height > self.height():
            self.resize(self.width(), required_height)
        
    def show_below(self, widget: QWidget, bounds_widget: QWidget | None = None) -> None:
        """Anchor to the button's right edge without crossing its file panel."""
        self._anchor_widget = widget
        for button in (self.btn_add, self.btn_config):
            button.setText(button.accessibleName())
        pos = widget.mapToGlobal(widget.rect().bottomLeft())
        screen = (
            QApplication.screenAt(widget.mapToGlobal(widget.rect().center()))
            or widget.screen()
            or QApplication.primaryScreen()
        )
        bounds = screen.availableGeometry() if screen else None
        if bounds_widget is not None:
            panel_bounds = QRect(
                bounds_widget.mapToGlobal(bounds_widget.rect().topLeft()), bounds_widget.size()
            )
            panel_bounds.adjust(8, 0, -8, 0)
            bounds = panel_bounds.intersected(bounds) if bounds is not None else panel_bounds
        self.ensurePolished()
        if bounds is not None and not bounds.isEmpty():
            available_width = bounds.width()
            margins = self.layout().contentsMargins()
            button_width = sum(
                button.minimumSizeHint().width() for button in (self.btn_add, self.btn_config)
            )
            stacked = (
                button_width + self._buttons_layout.spacing() + margins.left() + margins.right()
                > available_width
            )
            self._buttons_layout.setDirection(
                QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight
            )
            for button in (self.btn_add, self.btn_config):
                button.setSizePolicy(
                    QSizePolicy.Policy.Ignored if stacked else QSizePolicy.Policy.Preferred,
                    QSizePolicy.Policy.Fixed,
                )
                if stacked:
                    metrics = button.fontMetrics()
                    text = button.accessibleName()
                    chrome = button.sizeHint().width() - metrics.horizontalAdvance(text)
                    text_width = max(0, available_width - margins.left() - margins.right() - chrome)
                    button.setText(metrics.elidedText(text, Qt.TextElideMode.ElideRight, text_width))
            self.setMinimumWidth(min(360, available_width))
            self.setMaximumWidth(available_width)
        self.adjustSize()
        self.setFixedWidth(self.width())
        self._fit_empty_state()
        pos.setX(pos.x() + widget.width() - self.width())
        if bounds is not None and not bounds.isEmpty():
            pos.setX(max(bounds.left(), min(pos.x(), bounds.right() - self.width() + 1)))
        if screen:
            geo = screen.availableGeometry()
            if pos.y() + self.height() > geo.bottom():
                pos.setY(max(geo.top(), widget.mapToGlobal(widget.rect().topLeft()).y() - self.height()))
            pos.setY(max(geo.top(), pos.y()))
        self.move(pos)
        self.show()
        self.raise_()
        self.activateWindow()
        self.search_edit.setFocus()
