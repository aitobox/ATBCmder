"""Scrollable settings with grouped, searchable panes and a consistent form reading width."""
import logging
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QDialog, QHBoxLayout, QVBoxLayout, QLabel, QLineEdit, QListWidget,
    QStackedWidget, QDialogButtonBox, QScrollArea, QFrame, QListWidgetItem, QGroupBox, QWidget,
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
from ...core.theme_metrics import insets, space
from ..dialog_chrome import make_hairline_divider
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

# Panes are grouped like macOS Settings (#456). Group titles are English
# source strings, translated when shown; pages keep their registration order
# inside a group.
PAGE_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("General", ("General", "Language")),
    ("Files", ("File Views", "Operations", "Auto Refresh", "Ignore List",
               "File Associations", "Directory Hotlist", "Packer")),
    ("Viewing & Editing", ("Viewer", "Editor", "Quick Search/Filter")),
    ("Tabs & Toolbars", ("Folder Tabs", "Favorite Tabs", "Toolbar", "Middle Toolbar")),
    ("Advanced", ("Hotkeys", "Semantic Filter", "Log")),
)


def _group_titles_for_extraction() -> tuple[str, ...]:
    """Never called: lets the string extractor see the group titles."""
    return (tr("General"), tr("Files"), tr("Viewing & Editing"), tr("Tabs & Toolbars"), tr("Advanced"))


_PAGE_INDEX_ROLE = Qt.ItemDataRole.UserRole
_HEADER_ROLE = Qt.ItemDataRole.UserRole + 1
_LAST_PAGE_KEY = ("ui", "settings_last_page")


def _group_of(title: str) -> str:
    for group, titles in PAGE_GROUPS:
        if title in titles:
            return group
    return PAGE_GROUPS[-1][0]


def page_search_text(page: QWidget) -> str:
    """Every label a user can read on *page*, lower-cased, in the current language."""
    parts: list[str] = [getattr(page, "page_title", "")]
    for widget in page.findChildren(QWidget):
        if isinstance(widget, (QLabel, QAbstractButton)):
            parts.append(widget.text())
        elif isinstance(widget, QGroupBox):
            parts.append(widget.title())
        elif isinstance(widget, QComboBox):
            parts.extend(widget.itemText(i) for i in range(widget.count()))
        tip = widget.toolTip()
        if tip:
            parts.append(tip)
    return " ".join(p.replace("&", "") for p in parts if p).lower()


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
        main_layout.setContentsMargins(*insets("none"))
        main_layout.setSpacing(space("none"))
        if sys.platform == "darwin":
            # macOS settings windows cannot be minimized or zoomed (#456).
            self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, False)
            self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, False)

        # Split layout: searchable, grouped categories on left, stacked pages on right
        split_layout = QHBoxLayout()
        split_layout.setContentsMargins(*insets("none"))
        split_layout.setSpacing(space("none"))
        self._sidebar_pane = QWidget(self)
        self._sidebar_pane.setObjectName("optionsSidebarPane")
        self._sidebar_pane.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        sidebar = QVBoxLayout(self._sidebar_pane)
        sidebar.setContentsMargins(*insets("md"))
        sidebar.setSpacing(space("md"))
        self._search = QLineEdit(self)
        self._search.setObjectName("optionsSearchField")
        self._search.setClearButtonEnabled(True)
        self._search.setFixedWidth(220)
        self._search.textChanged.connect(self._filter_pages)
        sidebar.addWidget(self._search)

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

        self._build_grouped_list()
        self._list.currentRowChanged.connect(self._on_row_changed)
        self._stacked.currentChanged.connect(self._schedule_tab_order)
        self._stacked.currentChanged.connect(self._on_page_changed)
        self._open_last_page()

        sidebar.addWidget(self._list)
        content_pane = QWidget(self)
        content_layout = QVBoxLayout(content_pane)
        content_layout.setContentsMargins(*insets("window"))
        content_layout.setSpacing(space("none"))
        content_layout.addWidget(self._stacked)

        split_layout.addWidget(self._sidebar_pane)
        split_layout.addWidget(content_pane, 1)

        main_layout.addLayout(split_layout, 1)
        main_layout.addWidget(make_hairline_divider(self))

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
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(*insets("window"))
        footer_layout.setSpacing(space("md"))
        footer_layout.addWidget(self._button_box)
        main_layout.addLayout(footer_layout)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply window title and category list translations.

        ``page_title`` / ``page_category`` class attributes remain in English
        (used as stable page identity for tests and ``_switch_to_page``).
        The displayed list entries are translated at render time.
        """
        for page in self._pages:
            if hasattr(page, "retranslate_ui") and callable(page.retranslate_ui):
                page.retranslate_ui()
        for row in range(self._list.count()):
            item = self._list.item(row)
            header = item.data(_HEADER_ROLE)
            if header:
                item.setText(tr(header))  # i18n: dynamic
                continue
            page = self._pages[item.data(_PAGE_INDEX_ROLE)]
            item.setText(tr(page.page_title))  # i18n: dynamic
            icon_name = PAGE_ICON_MAP.get(getattr(page, "page_title", ""), "preferences-system")
            item.setIcon(get_app_icon_by_name(icon_name, 22))
        self._search.setPlaceholderText(tr("Search"))
        self._search.setAccessibleName(tr("Search settings"))
        self._update_window_title()
        self._search_cache: dict[int, str] = {}
        if self._search.text():
            self._filter_pages(self._search.text())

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
        if hasattr(page, "load_settings") and callable(page.load_settings) and not getattr(page, "_dirty", False):
            try:
                page.load_settings()
            except Exception as exc:
                logger.warning("Failed to load settings for page %s: %s", type(page).__name__, exc)

    def _build_grouped_list(self) -> None:
        """Fill the sidebar: a header row per group, then that group's panes."""
        self._list.clear()
        by_title = {page.page_title: i for i, page in enumerate(self._pages)}
        for group, titles in PAGE_GROUPS:
            members = [by_title[t] for t in titles if t in by_title]
            # Pages no group names yet land at the end of the last group.
            if group == PAGE_GROUPS[-1][0]:
                members += [i for i, page in enumerate(self._pages) if _group_of(page.page_title) == group
                            and page.page_title not in titles]
            if not members:
                continue
            header = QListWidgetItem(tr(group))  # i18n: dynamic
            header.setData(_HEADER_ROLE, group)
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            font = header.font()
            font.setBold(True)
            font.setPointSize(max(9, self._list.font().pointSize() - 3))
            header.setFont(font)
            self._list.addItem(header)
            for index in members:
                page = self._pages[index]
                icon_name = PAGE_ICON_MAP.get(page.page_title, "preferences-system")
                # Display uses the translated page title; raw English is kept on the
                # page object as ``page_title`` for identity.
                item = QListWidgetItem(get_app_icon_by_name(icon_name, 22), tr(page.page_title))  # i18n: dynamic
                item.setData(_PAGE_INDEX_ROLE, index)
                self._list.addItem(item)

    def _row_for_page(self, index: int) -> int:
        for row in range(self._list.count()):
            if self._list.item(row).data(_PAGE_INDEX_ROLE) == index:
                return row
        return -1

    def _on_row_changed(self, row: int) -> None:
        item = self._list.item(row) if row >= 0 else None
        index = item.data(_PAGE_INDEX_ROLE) if item is not None else None
        if index is not None:
            self._stacked.setCurrentIndex(index)

    def _on_page_changed(self, index: int) -> None:
        row = self._row_for_page(index)
        if row >= 0 and self._list.currentRow() != row:
            self._list.setCurrentRow(row)
        self._update_window_title()
        if 0 <= index < len(self._pages):
            Config().set(*_LAST_PAGE_KEY, self._pages[index].page_title)

    def _update_window_title(self) -> None:
        """Title the window with the visible pane's name, as macOS Settings does."""
        index = self._stacked.currentIndex()
        if 0 <= index < len(self._pages):
            self.setWindowTitle(tr(self._pages[index].page_title))  # i18n: dynamic
        else:
            self.setWindowTitle(tr("Preferences"))

    def _open_last_page(self) -> None:
        """Open the pane used last, else the first. Callers may switch again afterwards."""
        last = Config().get(*_LAST_PAGE_KEY, default="")
        titles = self._get_page_titles()
        self._select_page(last if last in titles else titles[0])

    def _filter_pages(self, text: str) -> None:
        """Show only panes whose settings mention *text* (in the current language)."""
        query = " ".join(text.lower().split())
        cache = getattr(self, "_search_cache", None)
        if cache is None:
            cache = self._search_cache = {}
        visible_groups: set[str] = set()
        first_match = -1
        for row in range(self._list.count()):
            item = self._list.item(row)
            index = item.data(_PAGE_INDEX_ROLE)
            if index is None:
                continue
            if index not in cache:
                cache[index] = page_search_text(self._pages[index]) + " " + tr(self._pages[index].page_title).lower()  # i18n: dynamic
            match = not query or all(word in cache[index] for word in query.split())
            item.setHidden(not match)
            if match:
                visible_groups.add(_group_of(self._pages[index].page_title))
                if first_match < 0:
                    first_match = row
        for row in range(self._list.count()):
            item = self._list.item(row)
            header = item.data(_HEADER_ROLE)
            if header:
                item.setHidden(header not in visible_groups)
        current = self._list.currentItem()
        if first_match >= 0 and (current is None or current.isHidden()):
            self._list.setCurrentRow(first_match)

    def visible_page_titles(self) -> list[str]:
        """English titles of the panes the search currently shows."""
        return [self._pages[self._list.item(r).data(_PAGE_INDEX_ROLE)].page_title
                for r in range(self._list.count())
                if self._list.item(r).data(_PAGE_INDEX_ROLE) is not None and not self._list.item(r).isHidden()]

    def _get_page_titles(self) -> list[str]:
        """Return all page titles in their raw (English source) form."""
        return [page.page_title for page in self._pages]

    def _switch_to_page(self, title: str) -> None:
        """Switch to the page with the given (English source) title."""
        self._select_page(title)

    def _select_page(self, title: str) -> None:
        for i, page in enumerate(self._pages):
            if page.page_title == title:
                self._stacked.setCurrentIndex(i)
                row = self._row_for_page(i)
                if row >= 0:
                    self._list.setCurrentRow(row)
                self._update_window_title()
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
