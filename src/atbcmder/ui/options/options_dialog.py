"""Scrollable preferences with a consistent form reading width."""
import logging

from PySide6.QtCore import QSize, Qt, QTimer
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QVBoxLayout, QListWidget, QStackedWidget,
    QDialogButtonBox, QScrollArea, QFrame, QListWidgetItem
)
from .page_general import GeneralPage
from .page_hotkeys import HotkeysPage
from .page_language import LanguagePage
from .page_packer import PackerPage
from .page_viewer import ViewerPage
from .page_editor import EditorPage
from .page_file_associations import FileAssociationsPage
from .page_hotlist import DirectoryHotlistPage
from .page_quicksearch import QuickSearchPage
from .page_semantic_filter import SemanticFilterPage
# TODO: We have not implemented this feature yet, implement in the next version
# from .page_plugins import PluginsPage
from .page_tabs import TabsPage
from .page_fileview import FileViewPage
from .page_toolbar import ToolbarOptionsPage, MiddleToolbarOptionsPage
from .page_operations import OperationsPage
from .page_auto_refresh import AutoRefreshPage
from .page_log import LogPage
from .page_ignore_list import IgnoreListPage
from ...core.i18n import tr, current_language, change_language
from ...core.config import Config
from ...core.theme_manager import ThemeManager, normalize_appearance, normalize_theme
from ..accessibility import apply_visual_tab_order
from ..utils import get_app_icon_by_name

logger = logging.getLogger(__name__)


PAGE_ICON_MAP: dict[str, str] = {
    "General": "opt-general",
    "Hotkeys": "opt-hotkeys",
    "Language": "opt-language",
    "File Views": "opt-fileview",
    "Auto Refresh": "opt-autorefresh",
    "Packer": "opt-packer",
    "Viewer": "opt-viewer",
    "Editor": "opt-editor",
    "File Associations": "opt-associations",
    "Directory Hotlist": "opt-hotlist",
    "Quick Search/Filter": "opt-quicksearch",
    "Semantic Filter": "opt-semantic",
    "Folder Tabs": "opt-tabs",
    "Favorite Tabs": "opt-favtabs",
    "Toolbar": "opt-toolbar",
    "Middle Toolbar": "opt-middle-toolbar",
    "Operations": "opt-operations",
    "Log": "opt-log",
    "Ignore List": "opt-quicksearch",
}

class OptionsDialog(QDialog):
    """
    Main preferences options dialog containing all settings pages.
    """
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMinimumSize(950, 560)

        self._pages: list = []
        
        self._original_theme, legacy_appearance = normalize_theme(
            Config().get("ui", "theme", default="stylish")
        )
        self._original_appearance = normalize_appearance(
            legacy_appearance or Config().get("ui", "appearance", default="system")
        )

        main_layout = QVBoxLayout(self)

        # Split layout: categories on left, stacked pages on right
        split_layout = QHBoxLayout()

        self._list = QListWidget(self)
        self._list.setObjectName("optionsCategoryList")
        self._list.setFixedWidth(220)
        self._list.setIconSize(QSize(22, 22))
        list_font = self._list.font()
        list_font.setPointSize(14)
        self._list.setFont(list_font)

        self._stacked = QStackedWidget(self)

        # Backward-compatible aliases
        self.category_list = self._list
        self.stacked_widget = self._stacked

        # Register existing pages
        self.general_page = GeneralPage(self)
        self._add_page(self.general_page)
        self.hotkeys_page = HotkeysPage(self)
        self._add_page(self.hotkeys_page)

        # Register new pages
        self._add_page(LanguagePage())
        self._add_page(FileViewPage())
        self._add_page(AutoRefreshPage(self))
        self._add_page(PackerPage())
        self._add_page(ViewerPage())
        self._add_page(EditorPage())
        self._add_page(FileAssociationsPage())
        self._add_page(DirectoryHotlistPage())
        self._add_page(QuickSearchPage())
        self._add_page(IgnoreListPage())
        self.semantic_filter_page = SemanticFilterPage(self)
        self._add_page(self.semantic_filter_page)
        # TODO: We have not implemented this feature yet, implement in the next version
        # self._add_page(PluginsPage())
        self._add_page(TabsPage())
        
        from .page_favorite_tabs import FavoriteTabsPage
        self._add_page(FavoriteTabsPage(self))
        self.toolbar_page = ToolbarOptionsPage(self)
        self._add_page(self.toolbar_page)
        self._add_page(MiddleToolbarOptionsPage(self))
        self._add_page(OperationsPage())
        self.log_page = LogPage(self)
        self._add_page(self.log_page)

        # Cross-sync system status capsule toggle between General and Toolbar pages
        if hasattr(self.general_page, "show_status_capsule_cb") and hasattr(self.toolbar_page, "show_status_capsule_check"):
            self.general_page.show_status_capsule_cb.toggled.connect(self.toolbar_page.show_status_capsule_check.setChecked)
            self.toolbar_page.show_status_capsule_check.toggled.connect(self.general_page.show_status_capsule_cb.setChecked)

        self._list.currentRowChanged.connect(self._stacked.setCurrentIndex)
        self._stacked.currentChanged.connect(self._schedule_tab_order)
        self._list.setCurrentRow(0)

        split_layout.addWidget(self._list)
        split_layout.addWidget(self._stacked)

        main_layout.addLayout(split_layout)

        # Standard buttons
        self._button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Apply,
            self
        )
        self._button_box.accepted.connect(self._on_save)
        self._button_box.rejected.connect(self.reject)
        apply_button = self._button_box.button(QDialogButtonBox.StandardButton.Apply)
        apply_button.clicked.connect(self._on_apply)
        main_layout.addWidget(self._button_box)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply window title and category list translations.

        ``page_title`` / ``page_category`` class attributes remain in English
        (used as stable page identity for tests and ``_switch_to_page``).
        The displayed list entries are translated at render time.
        """
        self.setWindowTitle(tr("Preferences"))
        for i, page in enumerate(self._pages):
            item = self._list.item(i)
            if item is not None:
                item.setText(tr(page.page_title))  # i18n: dynamic
                icon_name = PAGE_ICON_MAP.get(getattr(page, "page_title", ""), "preferences-system")
                item.setIcon(get_app_icon_by_name(icon_name, 22))
            if hasattr(page, "retranslate_ui") and callable(page.retranslate_ui):
                page.retranslate_ui()

    def _add_page(self, page) -> None:
        """Register a page in the dialog's stacked widget and category list."""
        self._pages.append(page)
        scroll = QScrollArea(self._stacked)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        # The scroll area is only a container; Tab should go straight to the page's controls.
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        from .base_page import apply_page_metrics
        apply_page_metrics(page)
        scroll.setAlignment(Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(page)
        scroll.page_title = getattr(page, "page_title", "Unknown")
        scroll.page_category = getattr(page, "page_category", "General")
        self._stacked.addWidget(scroll)
        # Display uses the translated page title; raw English is kept on the
        # page object as ``page_title`` for identity.
        icon_name = PAGE_ICON_MAP.get(scroll.page_title, "preferences-system")
        item = QListWidgetItem(get_app_icon_by_name(icon_name, 22), tr(page.page_title))  # i18n: dynamic
        self._list.addItem(item)
        if hasattr(page, "load_settings") and callable(page.load_settings) and not getattr(page, "_dirty", False):
            try:
                page.load_settings()
            except Exception as exc:
                logger.warning("Failed to load settings for page %s: %s", type(page).__name__, exc)

    def _get_page_titles(self) -> list[str]:
        """Return all page titles in their raw (English source) form."""
        return [page.page_title for page in self._pages]

    def _switch_to_page(self, title: str) -> None:
        """Switch to the page with the given (English source) title."""
        for i, page in enumerate(self._pages):
            if page.page_title == title:
                self._list.setCurrentRow(i)
                self._stacked.setCurrentIndex(i)
                return

    def _on_save(self) -> None:
        self._save_pages()
        self.accept()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._schedule_tab_order()

    def _schedule_tab_order(self, *_args: object) -> None:
        # Wait for the page to be laid out so positions are final.
        QTimer.singleShot(0, self._order_current_page)

    def _order_current_page(self) -> None:
        """Tab through the visible page in reading order (top-to-bottom, left-to-right)."""
        if not shiboken_is_valid(self):
            return
        page = self._stacked.currentWidget()
        if page is not None and page.isVisible():
            apply_visual_tab_order(page)

    def _on_apply(self) -> None:
        self._save_pages()
        parent = self.parent()
        if parent is not None and hasattr(parent, "_apply_options_changes"):
            parent._apply_options_changes()

    def reject(self) -> None:
        # Only restore the theme if a live preview actually changed it; re-applying
        # the global stylesheet is expensive and re-polishes every widget.
        manager = ThemeManager.instance()
        if (manager.get_theme(), manager.get_appearance_mode()) != (
            self._original_theme, self._original_appearance
        ):
            manager.apply(self._original_theme, self._original_appearance)
        super().reject()

    def _save_pages(self) -> None:
        old_lang = current_language()

        for page in self._pages:
            page.save_settings()

        # Read new language AFTER saving
        new_lang = Config().get("language", "po_file", default="en")

        if new_lang and new_lang != old_lang:
            resolved_lang = change_language(new_lang)
            if resolved_lang != old_lang:
                self.retranslate_ui()
                for page in self._pages:
                    method = getattr(page, "retranslate_ui", None)
                    if callable(method):
                        method()

        # The saved theme and appearance are what Cancel restores from now on.
        self._original_theme = normalize_theme(Config().get("ui", "theme", default="stylish"))[0]
        self._original_appearance = normalize_appearance(
            Config().get("ui", "appearance", default="system")
        )

        # Persist all options changes to disk
        Config().save()
