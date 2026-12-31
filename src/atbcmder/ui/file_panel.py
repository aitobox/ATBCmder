"""
File panel containing path navigator, tab widget, and list of files.
"""
from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from typing import Any
from PySide6.QtCore import Qt, Signal, QEvent, QObject, QItemSelectionModel, QTimer, QPoint, QRectF, QSize
from PySide6.QtGui import (
    QCloseEvent, QKeyEvent, QKeySequence, QAction,
    QDragEnterEvent, QDragMoveEvent, QDropEvent,
    QIcon, QPainter, QPaintEvent, QShowEvent
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QTabWidget,
    QLabel, QMenu, QMessageBox,
    QAbstractItemView, QToolButton,
    QStackedWidget, QApplication, QSizePolicy, QProgressBar
)

from ..core.background_call import BackgroundCall
from ..core.config import Config
from ..core.fs_model import FileSystemModel, FileEntry
from ..core.hotkeys import HotkeyManager
from ..core.i18n import safe_tr, tr
from ..core.quick_search import QuickSearchOptions, item_type_matches, matches_name
from ..core.session_manager import TabState, PanelState
from ..core.tab_lock import LOCK_DIRS_IN_NEW_TAB, LOCK_NORMAL, LOCK_PATH_RESETS, same_path
from .delegates import (
    RenameDelegate,
    MacFileItemDelegate,
    MacComboBoxDelegate,
)
from .quick_search_overlay import QuickSearchOverlay
from .breadcrumb_bar import MacBreadcrumbBar
from .storage_meter import MacStorageMeter
from .panel_card_frame import (
    PanelCardGeometry,
    PanelCardOverlay,
    is_high_contrast_tokens,
    paint_panel_card_background,
    paint_panel_card_foreground,
)
from .panel_footer import PanelFooterSummary
from .cursor_detail_widget import CursorDetailController, PanelCursorDetailWidget
from .icons import get_symbol_icon
from .overflow_toolbar import OverflowController
from ..core.theme_manager import ThemeManager
from ..utils.path_utils import normalize_entered_path, real_home
from ..utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from ..utils.qmessagebox_patch import get_text_sheet
from ..utils.drive_utils import (
    get_volume_info,
    get_drive_icon,
    get_cloud_drives,
    is_network_fstype,
    should_include_linux_mount,
)

# Moved to submodules in issue #130; re-exported so existing imports keep working.
from .file_table_view import (  # noqa: F401
    FileTableView,
    _apply_range_selection,
    _create_trackpad_filter,
    _map_row_to_source,
    _source_entry_at,
    _source_model,
)
from .file_panel_tab import FilePanelTab
from .file_panel_tabbar import ATBTabBar, DriveComboBox, DriveCornerContainer  # noqa: F401
from atbcmder.core.theme_metrics import font_px, insets, space

logger = logging.getLogger(__name__)

# Drive combo item flag marking cloud-drive entries (issue #187).
_CLOUD_ITEM_ROLE = Qt.ItemDataRole.UserRole + 3
_CONNECTION_LABEL_ROLE = Qt.ItemDataRole.UserRole + 4


def _classify_local_path(target: str) -> tuple[str, str]:
    """Classify a local filesystem path off the GUI thread."""
    try:
        if os.path.isdir(target):
            return ("dir", target)
        if os.path.isfile(target):
            return ("file", target)
        os.stat(target)
    except PermissionError:
        return ("permission", target)
    except OSError:  # Any other stat failure means the target is unreachable.
        return ("missing", target)
    return ("missing", target)


@dataclass(frozen=True)
class DriveItem:
    """One drive-combo row: a mounted volume, cloud folder or saved connection."""

    icon: QIcon
    text: str
    data: str
    detail: str
    is_cloud: bool = False
    tooltip: str = ""
    connection_label: str = ""  # of the saved connection it opens


def collect_drive_snapshot() -> tuple[DriveItem, ...]:
    """Enumerate mounts, cloud folders and saved connections once.

    Both file panels populate their drive combos from the same snapshot so
    startup does not enumerate volumes (and read saved connections) twice.
    """
    items: list[DriveItem] = []
    try:
        import psutil

        is_linux = sys.platform.startswith("linux")

        # Filesystem types that are purely virtual / kernel bookkeeping
        ignore_fs = {"devfs", "autofs", "nullfs", "synthfs", "devicefs"}

        # Mount-point prefixes that are internal macOS implementation details
        # and are not useful to end users in a file manager:
        #   /System/Volumes/*  — APFS internal sub-volumes (VM, Preboot, Update,
        #                        xarts, iSCPreboot, Hardware, Data, …)
        #   /Library/Developer/CoreSimulator/  — Xcode simulator disk images
        ignore_prefixes = (
            "/System/Volumes/",
            "/Library/Developer/CoreSimulator/",
            "/private/var/folders/",    # macOS tmp overlays
        )

        seen_mounts: set[str] = set()
        for p in psutil.disk_partitions(all=True):
            mp = p.mountpoint
            if is_linux:
                if not should_include_linux_mount(mp, p.fstype, p.device, getattr(p, "opts", "")):
                    continue
            else:
                if p.fstype in ignore_fs:
                    continue
                if any(mp.startswith(pfx) for pfx in ignore_prefixes):
                    continue
            if mp in seen_mounts:
                continue
            seen_mounts.add(mp)

            vol_info = get_volume_info(mp, device=p.device, fstype=p.fstype)
            is_net = (
                is_network_fstype(p.fstype)
                if is_linux
                else p.fstype.lower() in ("smbfs", "nfs", "cifs", "afp")
            )
            icon = get_drive_icon(mp, is_network=is_net)
            items.append(DriveItem(icon, vol_info.short_name, mp, vol_info.detail_name))

    except ImportError:
        # Fallback when psutil is unavailable
        root_info = get_volume_info("/")
        items.append(DriveItem(get_drive_icon("/"), root_info.short_name, "/", root_info.detail_name))

        home_path = real_home()
        home_info = get_volume_info(home_path)
        items.append(DriveItem(get_drive_icon(home_path), home_info.short_name, home_path, home_info.detail_name))
        try:
            for vol in os.listdir("/Volumes"):
                vol_path = os.path.join("/Volumes", vol)
                if os.path.isdir(vol_path) and not vol.startswith("."):
                    vol_info = get_volume_info(vol_path)
                    items.append(DriveItem(get_drive_icon(vol_path), vol_info.short_name, vol_path, vol_info.detail_name))
        except OSError:  # Volume vanished mid-listing; skip it.
            pass

    try:
        for cloud in get_cloud_drives():
            c_icon = get_drive_icon(cloud.mountpoint)
            short_text = f"☁️ {cloud.short_name}"
            detail_text = f"☁️ {cloud.detail_name}"
            if not cloud.accessible:
                detail_text = f"{detail_text} — {tr('Access required')}"
            items.append(DriveItem(
                c_icon, short_text, cloud.mountpoint, detail_text, is_cloud=True,
                tooltip="" if cloud.accessible
                else tr("Select to grant ATBCmder access to this cloud drive."),
            ))
    except Exception as exc:
        logger.warning("Failed to populate cloud drives in drive combo: %s", exc)

    try:
        from ..vfs.connection_manager import ConnectionManager
        cm = ConnectionManager()
        for conn in cm.list_connections():
            label = conn.label or conn.host
            scheme_upper = conn.scheme.upper()
            short_text = f"[{scheme_upper}] {label}"
            detail_text = f"[{scheme_upper}] {label} ({conn.uri})"
            net_icon = get_drive_icon("", is_network=True)
            items.append(DriveItem(net_icon, short_text, conn.uri, detail_text, connection_label=conn.label))
    except Exception as exc:
        logger.warning("Failed to populate volumes in drive combo: %s", exc)

    return tuple(items)


class _TabTrailingSpacer(QWidget):
    """Fixed-size corner reserve widget so QTabWidget keeps room for the '+' button."""

    _SIZE = QSize(30, 28)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(self._SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet("background: transparent; border: none;")

    def sizeHint(self) -> QSize:
        return QSize(self._SIZE)

    def minimumSizeHint(self) -> QSize:
        return QSize(self._SIZE)


class FilePanel(QWidget):
    """
    FilePanel container containing the drive bar, current path line,
    a QTabWidget with multiple FilePanelTab instances, and a status label.
    """
    focused = Signal(QWidget)
    path_changed = Signal(str)
    activated_file = Signal(str)  # filepath
    files_dropped = Signal(list, str, bool)
    drop_requested = Signal(list, str, Qt.DropAction)
    switch_panel_requested = Signal()
    active_item_changed = Signal(str)

    def __init__(self, initial_path: str, parent: QWidget | None = None, side: str = "left",
                 drive_snapshot: tuple[DriveItem, ...] | None = None) -> None:
        super().__init__(parent)
        self._cfg = Config()
        self._side = side
        self.tabs: list[FilePanelTab] = []
        self._background_filter: tuple[str, QuickSearchOptions] | None = None
        self._path_submit_token: int = 0
        self._pending_path_submit_tab: FilePanelTab | None = None
        self._path_classify_calls: list[BackgroundCall] = []
        
        # Setup widgets
        self.path_edit = QLineEdit(self)
        self.path_edit.setObjectName("PanelPathEdit")
        
        self.breadcrumb_bar = MacBreadcrumbBar(initial_path, self)
        self.breadcrumb_bar.path_selected.connect(self._on_breadcrumb_path_selected)
        self.breadcrumb_bar.path_submitted.connect(self._on_breadcrumb_path_submitted)
        self.breadcrumb_bar.edit_cancelled_by_escape.connect(self._on_breadcrumb_edit_cancelled_by_escape)
        self.breadcrumb_bar.edit_cancelled_by_focus_out.connect(self._on_breadcrumb_edit_cancelled_by_focus_out)
        self.breadcrumb_bar.open_in_new_tab_requested.connect(self.add_tab)
        
        self.tab_widget = QTabWidget(self)
        self.tab_widget.setIconSize(QSize(15, 15))
        self.tab_bar = ATBTabBar(self.tab_widget, panel=self)
        self.tab_widget.setTabBar(self.tab_bar)
        self.tab_widget.setTabsClosable(True)
        self.tab_widget.setMovable(True)
        self.tab_widget.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tab_widget.tabBar().customContextMenuRequested.connect(self._show_tab_bar_context_menu)

        self._tab_trailing_spacer = _TabTrailingSpacer(self.tab_widget)

        self.new_tab_button = QToolButton(self.tab_widget)
        self.new_tab_button.setObjectName("TabBarNewTabButton")
        self.new_tab_button.setText("+")
        self.new_tab_button.setIcon(get_symbol_icon("plus", size=24))
        self.new_tab_button.setIconSize(QSize(14, 14))
        self.new_tab_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.new_tab_button.setFixedSize(24, 24)
        self.new_tab_button.setAutoRaise(True)
        self.new_tab_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_tab_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.new_tab_button.setToolTip(tr("New Tab"))
        self.new_tab_button.setAccessibleName(tr("New Tab"))
        self.new_tab_button.clicked.connect(self._on_new_tab_button_clicked)

        self.main_stack = QStackedWidget(self)
        self.main_stack.addWidget(self.tab_widget)
        self._quick_view_active = False
        self._quick_view_container = None
        
        self.status_label = QLabel(self)
        self.status_label.setObjectName("StatusLabel")
        self.status_label.setStyleSheet("QLabel { padding: 2px 5px; }")
        self.quick_status_label = QLabel(self)
        self.quick_status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.quick_status_label.setStyleSheet("QLabel { padding: 2px 5px; }")
        self.quick_status_label.hide()
        # Show > Show Custom Files mask indicator (Issue #181).
        self.mask_status_label = QLabel(self)
        self.mask_status_label.setObjectName("MaskStatusLabel")
        self.mask_status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.mask_status_label.setStyleSheet("QLabel { padding: 2px 5px; }")
        self.mask_status_label.hide()

        # Dedicated right-side label for temporary notification messages.
        # Lives independently of status_label so the left-side model info
        # is never overwritten by notifications.
        self.status_notify_label = QLabel(self)
        self.status_notify_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.status_notify_label.setStyleSheet(
            "QLabel { padding: 2px 8px; }"
        )
        self.status_notify_label.hide()

        self.footer_summary = PanelFooterSummary(self)

        # Details of the entry under the cursor, Stylish footer only.
        self.cursor_detail = PanelCursorDetailWidget(self)
        self.cursor_detail.hide()
        self._cursor_detail_controller = CursorDetailController(
            self.cursor_detail, self, is_suppressed=self._is_cursor_detail_suppressed)
        self._cursor_detail_controller.watch_status_labels(
            self.status_notify_label, self.quick_status_label, self.mask_status_label)

        self.status_container = QWidget(self)
        self.status_container.setObjectName("StatusContainer")
        status_layout = QHBoxLayout(self.status_container)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(0)
        status_layout.addWidget(self.status_label, 1)
        status_layout.addWidget(self.mask_status_label)
        status_layout.addWidget(self.quick_status_label)
        status_layout.addWidget(self.status_notify_label)
        
        self.quick_search_overlay = QuickSearchOverlay(self)
        self.quick_search_overlay.hide()
        
        self.quick_search_overlay.navigate_match.connect(self._on_quick_search_navigate)
        self.quick_search_overlay.accept_match.connect(self._accept_quick_search)
        self.quick_search_overlay.cancel_search.connect(self._cancel_quick_search)
        self.quick_search_overlay.focus_lost.connect(self._on_quick_search_focus_lost)
        self.quick_search_overlay.leave_requested.connect(self._leave_quick_search)
        self.quick_search_overlay.search_text_changed.connect(self._on_quick_search_text_changed_overlay)
        self.quick_search_overlay.mode_changed.connect(self._on_quick_search_mode_changed)
        self.quick_search_overlay.options_changed.connect(self._on_quick_search_options_changed)
        self.quick_search_edit = self.quick_search_overlay.edit
        
        # Drives/shortcuts bar
        self.drive_layout = QHBoxLayout()
        self.drive_layout.setContentsMargins(0, 0, 0, 0)
        self.drive_layout.setSpacing(space("xxs"))
        
        self.drive_combo = DriveComboBox(self)
        self.drive_combo.setObjectName("DriveComboBox")
        self.drive_combo.setMinimumWidth(150)
        self.drive_combo.setMaximumWidth(DriveComboBox.MAX_WIDTH)
        self.drive_combo.setItemDelegate(MacComboBoxDelegate(self.drive_combo))
        self.drive_combo.currentIndexChanged.connect(self._on_drive_combo_changed)
        self.drive_layout.addWidget(self.drive_combo)

        self.drive_corner_container = self.drive_combo


        
        # Shortcut action buttons
        self.btn_edit_path = QToolButton(self)
        self.btn_edit_path.setObjectName("BtnEditPath")
        self.btn_edit_path.setIcon(get_symbol_icon("edit_path", size=32))
        self.btn_edit_path.setIconSize(QSize(18, 18))
        self.btn_edit_path.setFixedSize(28, 28)
        self.btn_edit_path.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Enter Full Path and Go.\n\nShortcut: Ctrl+Shift+G\nPaste or type a full path and press Enter to jump.")))
        self.btn_edit_path.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_edit_path.clicked.connect(self.toggle_edit_path)
        self.drive_layout.addWidget(self.btn_edit_path)
        self.breadcrumb_bar.set_toggle_buddy(self.btn_edit_path)

        self.btn_up = QToolButton(self)
        self.btn_up.setIcon(get_symbol_icon("up", size=32))
        self.btn_up.setIconSize(QSize(18, 18))
        self.btn_up.setFixedSize(28, 28)
        self.btn_up.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Parent Directory.\n\nShortcut: Backspace | ⌘↑ (Command+Up)\nOr double-click '..' at the top of the file list.")))
        self.btn_up.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_up.clicked.connect(self._on_btn_up_clicked)
        self.drive_layout.addWidget(self.btn_up)
        
        self.btn_home = QToolButton(self)
        self.btn_home.setIcon(get_symbol_icon("home", size=32))
        self.btn_home.setIconSize(QSize(18, 18))
        self.btn_home.setFixedSize(28, 28)
        self.btn_home.setToolTip(tr("Go to Home Directory."))
        self.btn_home.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_home.clicked.connect(self._on_btn_home_clicked)
        self.drive_layout.addWidget(self.btn_home)
        
        self.btn_root = QToolButton(self)
        self.btn_root.setIcon(get_symbol_icon("root", size=32))
        self.btn_root.setIconSize(QSize(18, 18))
        self.btn_root.setFixedSize(28, 28)
        self.btn_root.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Root Directory.\n\nShortcut: Ctrl+\\")))
        self.btn_root.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_root.clicked.connect(self._on_btn_root_clicked)
        self.drive_layout.addWidget(self.btn_root)
        
        self.btn_hotlist = QToolButton(self)
        self.btn_hotlist.setIcon(get_symbol_icon("star", size=32))
        self.btn_hotlist.setIconSize(QSize(18, 18))
        self.btn_hotlist.setFixedSize(28, 28)
        self.btn_hotlist.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Directory Bookmarks / Hotlist.\n\nShortcut: Ctrl+D")))
        self.btn_hotlist.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_hotlist.clicked.connect(self._show_bookmarks_menu)
        self.drive_layout.addWidget(self.btn_hotlist)

        self.btn_history = QToolButton(self)
        self.btn_history.setIcon(get_symbol_icon("history", size=32))
        self.btn_history.setIconSize(QSize(18, 18))
        self.btn_history.setFixedSize(28, 28)
        self.btn_history.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Directory History.\n\nShortcut: Alt+Down\nBack: Alt+Left\nForward: Alt+Right")))
        self.btn_history.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_history.clicked.connect(self._show_history_popup)
        self.drive_layout.addWidget(self.btn_history)
        
        self.btn_equal = QToolButton(self)
        self.btn_equal.setIcon(get_symbol_icon("equal", size=32))
        self.btn_equal.setIconSize(QSize(18, 18))
        self.btn_equal.setFixedSize(28, 28)
        self.btn_equal.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=")))
        self.btn_equal.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_equal.clicked.connect(self._on_btn_equal_clicked)
        self.drive_layout.addWidget(self.btn_equal)

        for btn in (self.btn_edit_path, self.btn_up, self.btn_home, self.btn_root, self.btn_hotlist, self.btn_history, self.btn_equal):
            btn.setAutoRaise(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

        # Space info label
        self.drive_info_label = QLabel(self)
        self.drive_info_label.setStyleSheet(f"QLabel {{ font-size: {font_px('footnote')}px; margin-left: 5px; }}")
        self.drive_layout.addWidget(self.drive_info_label)
        
        self.storage_meter = MacStorageMeter(self)
        self.storage_meter.description_changed.connect(self.drive_combo.setAccessibleDescription)
        self.drive_layout.addWidget(self.storage_meter)
        
        self.drive_layout.addStretch()

        # Loading indicator for background VFS / directory loading
        self.loading_bar = QProgressBar(self)
        self.loading_bar.setObjectName("LoadingBar")
        self.loading_bar.setFixedHeight(10)
        self.loading_bar.setFixedWidth(60)
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setToolTip(tr("Loading directory contents..."))
        self.loading_bar.hide()
        self.drive_layout.addWidget(self.loading_bar)

        # 250ms debounce timer to prevent loading bar flicker on fast directory loads
        self._loading_timer = QTimer(self)
        self._loading_timer.setSingleShot(True)
        self._loading_timer.setInterval(250)
        self._loading_timer.timeout.connect(self.loading_bar.show)

        # Container for background operation progress indicators (rightmost).
        self.bg_ops_container = QWidget(self)
        bg_ops_layout = QHBoxLayout(self.bg_ops_container)
        bg_ops_layout.setContentsMargins(*insets("xs", "none"))
        bg_ops_layout.setSpacing(space("xxs"))
        self.bg_ops_container.setVisible(False)
        self.drive_layout.addWidget(self.bg_ops_container)

        self.drive_container = QWidget(self)
        self.drive_container.setObjectName("DriveContainer")
        self.drive_container.setLayout(self.drive_layout)
        # Shortcut buttons that do not fit collapse into a rightmost dropdown (#276).
        self._drive_overflow = OverflowController(self.drive_container)
        
        # Initialize drives list (MainWindow shares one snapshot between both panels)
        self._refresh_drive_list(drive_snapshot)

        self._is_active_panel = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("xxs"))
        layout.setSpacing(space("xxs"))
        layout.addWidget(self.drive_container)
        layout.addWidget(self.path_edit)
        layout.addWidget(self.breadcrumb_bar)
        layout.addWidget(self.main_stack)
        layout.addWidget(self.quick_search_overlay)
        layout.addWidget(self.status_container)

        self._card_overlay = PanelCardOverlay(self)
        self._card_overlay.setGeometry(self.rect())
        self._card_overlay.raise_()
        
        # Connections
        self.tab_widget.tabCloseRequested.connect(self.close_tab)
        self.tab_widget.currentChanged.connect(self._on_tab_changed)
        self.tab_widget.tabBar().tabMoved.connect(self._on_tab_moved)
        self.tab_widget.installEventFilter(self)
        self.path_edit.returnPressed.connect(self._on_path_edit_return_pressed)
        ThemeManager.instance().theme_changed.connect(self._update_theme_style)
        self._update_theme_style()
        
        # Enable drag and drop on panel container
        self.setAcceptDrops(True)

        # Init first tab
        self.add_tab(initial_path)
        self.apply_tab_settings()
        
        # Set focus proxy
        self.setFocusProxy(self.tab_widget)
        self.setMinimumWidth(120)

    def _on_new_tab_button_clicked(self) -> None:
        self.activate()
        model = self.current_model()
        path = (model.current_path if model is not None else "") or getattr(self.current_tab(), "initial_path", "")
        self.add_tab(path)

    def _sync_new_tab_button(self) -> None:
        if not hasattr(self, "new_tab_button"):
            return
        stylish = ThemeManager.instance().get_theme() == "stylish"
        show_btn = stylish and (not self._quick_view_active) and (not self.tab_bar.isHidden())
        south = self.tab_widget.tabPosition() == QTabWidget.TabPosition.South
        target_corner = Qt.Corner.BottomRightCorner if south else Qt.Corner.TopRightCorner
        if show_btn:
            if self.tab_widget.cornerWidget(target_corner) is not self._tab_trailing_spacer:
                self.tab_widget.setCornerWidget(self._tab_trailing_spacer, target_corner)
            self._tab_trailing_spacer.show()
            self.new_tab_button.show()
            self._position_new_tab_button()
        else:
            if self.tab_widget.cornerWidget(target_corner) is self._tab_trailing_spacer:
                self.tab_widget.setCornerWidget(None, target_corner)
            self._tab_trailing_spacer.hide()
            self.new_tab_button.hide()

    def _position_new_tab_button(self) -> None:
        if not hasattr(self, "new_tab_button") or self.new_tab_button.isHidden():
            return
        tb_geom = self.tab_bar.geometry()
        btn_w = self.new_tab_button.width()
        btn_h = self.new_tab_button.height()
        tw_w = self.tab_widget.width()
        y = tb_geom.y() + (tb_geom.height() - btn_h) // 2
        if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            x = max(2, tb_geom.x() - btn_w - 4)
        else:
            x = min(max(2, tw_w - btn_w - 2), tb_geom.x() + tb_geom.width() + 4)
        self.new_tab_button.move(max(0, x), max(0, y))
        self.new_tab_button.raise_()

    def _on_tab_bar_geometry_changed(self) -> None:
        self._sync_new_tab_button()
        self._schedule_card_repaint()

    def _schedule_card_repaint(self) -> None:
        if hasattr(self, "_card_overlay") and self._card_overlay is not None:
            stylish = ThemeManager.instance().get_theme() == "stylish"
            self._card_overlay.setVisible(stylish)
            if stylish:
                self._card_overlay.setGeometry(self.rect())
                self._card_overlay.raise_()
                self._card_overlay.update()
        self.update()

    def _resolve_card_geometry(self) -> PanelCardGeometry | None:
        tm = ThemeManager.instance()
        if tm.get_theme() != "stylish":
            return None
        tokens = tm.tokens()
        high_contrast = is_high_contrast_tokens(tokens)
        active = bool(self.is_active)
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        tab_pos = "bottom" if self.tab_widget.tabPosition() == QTabWidget.TabPosition.South else "top"
        has_tabs = (not self._quick_view_active) and (not self.tab_bar.isHidden()) and self.tab_bar.count() > 0

        if self.main_stack.width() > 0 and self.status_container.height() >= 0:
            card_left = float(self.main_stack.x())
            card_right = float(self.main_stack.x() + self.main_stack.width())
        else:
            card_left = 4.0
            card_right = float(max(5, self.width() - 4))

        if not has_tabs:
            nav = getattr(self, "_navigation_row", None)
            if nav is not None and nav.parentWidget() is self and not nav.isHidden():
                card_top = float(nav.y())
            else:
                card_top = float(self.main_stack.y()) if self.main_stack.height() > 0 else 4.0
            card_bottom = (
                float(self.status_container.y() + self.status_container.height())
                if self.status_container.height() > 0
                else float(max(5, self.height() - 4))
            )
            card_rect = QRectF(card_left, card_top, max(0.0, card_right - card_left), max(0.0, card_bottom - card_top))
            return PanelCardGeometry(
                card_rect=card_rect,
                tab_rect=None,
                tab_position=tab_pos,
                rtl=rtl,
                active=active,
                high_contrast=high_contrast,
            )

        tb_origin = self.tab_bar.mapTo(self, QPoint(0, 0))
        vis_left = tb_origin.x()
        vis_right = tb_origin.x() + self.tab_bar.width()
        for child_btn in self.tab_bar.findChildren(QToolButton):
            if child_btn.isVisible() and child_btn.arrowType() != Qt.ArrowType.NoArrow:
                bx = tb_origin.x() + child_btn.x()
                bw = child_btn.width()
                if child_btn.x() >= self.tab_bar.width() // 2:
                    vis_right = min(vis_right, bx)
                else:
                    vis_left = max(vis_left, bx + bw)

        cur_idx = self.tab_bar.currentIndex()
        tab_rect: QRectF | None = None
        if tab_pos == "top":
            card_top = float(tb_origin.y() + self.tab_bar.height())
            card_bottom = (
                float(self.status_container.y() + self.status_container.height())
                if self.status_container.height() > 0
                else float(max(card_top + 1.0, self.height() - 4.0))
            )
            if cur_idx >= 0:
                tr_q = self.tab_bar.tabRect(cur_idx)
                if tr_q.isValid() and not tr_q.isEmpty():
                    tr_p = self.tab_bar.mapTo(self, tr_q.topLeft())
                    tl = max(float(vis_left), float(tr_p.x()))
                    tr_x = min(float(vis_right), float(tr_p.x() + tr_q.width()))
                    if tr_x > tl:
                        tab_rect = QRectF(tl, float(tr_p.y()), tr_x - tl, max(0.0, card_top - float(tr_p.y())))
        else:
            card_top = float(self.main_stack.y())
            card_bottom = float(tb_origin.y())
            if cur_idx >= 0:
                tr_q = self.tab_bar.tabRect(cur_idx)
                if tr_q.isValid() and not tr_q.isEmpty():
                    tr_p = self.tab_bar.mapTo(self, tr_q.topLeft())
                    tl = max(float(vis_left), float(tr_p.x()))
                    tr_x = min(float(vis_right), float(tr_p.x() + tr_q.width()))
                    tr_bottom = float(tr_p.y() + tr_q.height())
                    if tr_x > tl:
                        tab_rect = QRectF(tl, card_bottom, tr_x - tl, max(0.0, tr_bottom - card_bottom))

        card_rect = QRectF(card_left, card_top, max(0.0, card_right - card_left), max(0.0, card_bottom - card_top))
        return PanelCardGeometry(
            card_rect=card_rect,
            tab_rect=tab_rect,
            tab_position=tab_pos,
            rtl=rtl,
            active=active,
            high_contrast=high_contrast,
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        geom = self._resolve_card_geometry()
        if geom is None:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        try:
            paint_panel_card_background(painter, QRectF(self.rect()), geom, ThemeManager.instance().tokens())
        finally:
            painter.end()

    def _paint_card_overlay(self, overlay: QWidget) -> None:
        geom = self._resolve_card_geometry()
        if geom is None:
            return
        painter = QPainter(overlay)
        try:
            paint_panel_card_foreground(painter, geom, ThemeManager.instance().tokens())
        finally:
            painter.end()

    def _is_non_idle_model_status(self, tab: FilePanelTab | None, msg: str) -> bool:
        if not msg:
            return False
        model = getattr(tab, "model", None) if tab is not None else None
        if model is not None:
            if getattr(model, "is_loading", False):
                return True
            if getattr(model, "_flat_capped", False) and getattr(model, "_flat_view", False):
                return True
            if getattr(model, "_semantic_snapshot", None) is not None:
                return True
            cur_path = getattr(model, "current_path", "") or ""
            if cur_path.startswith("search://"):
                return True
        scanning_prefix = safe_tr("Scanning... %d dirs, %d files", 0, 0).split("0", 1)[0].strip()
        if (scanning_prefix and msg.startswith(scanning_prefix)) or msg.startswith("Scanning"):
            return True
        if "Flat view truncated" in msg:
            return True
        return False

    def _sync_status_label_visibility(self) -> None:
        if ThemeManager.instance().get_theme() != "stylish":
            self.status_label.show()
            return
        self.status_label.setVisible(self._is_non_idle_model_status(self.current_tab(), self.status_label.text()))

    def _is_cursor_detail_suppressed(self) -> bool:
        """True while a transient message or state needs the footer center."""
        labels = (self.status_notify_label, self.quick_status_label, self.mask_status_label)
        if self._quick_view_active or any(not label.isHidden() for label in labels):
            return True
        model = self.current_model()
        if model is None or model.is_semantic_results:
            return True
        # A background refresh keeps the listing valid; blanking then would
        # make the footer blink in a busy folder.
        return model.is_loading and model._is_navigation

    def _rebuild_status_layout(self, theme: str) -> None:
        status_layout = self.status_container.layout()
        if not isinstance(status_layout, QHBoxLayout):
            return
        while status_layout.count():
            status_layout.takeAt(0)
        if theme == "stylish":
            bottom_tabs = (
                self.tab_widget.tabPosition() == QTabWidget.TabPosition.South
                and (not self.tab_bar.isHidden())
                and (not self._quick_view_active)
            )
            self.status_container.setProperty("bottomTabs", bottom_tabs)
            self.status_container.style().unpolish(self.status_container)
            self.status_container.style().polish(self.status_container)
            status_layout.setContentsMargins(*insets("lg", "sm"))
            status_layout.setSpacing(space("sm"))
            status_layout.addWidget(self.storage_meter)
            status_layout.addWidget(self.loading_bar)
            status_layout.addWidget(self.bg_ops_container)
            status_layout.addWidget(self.status_label)
            status_layout.addWidget(self.cursor_detail, 1)
            status_layout.addWidget(self.mask_status_label)
            status_layout.addWidget(self.quick_status_label)
            status_layout.addWidget(self.status_notify_label)
            status_layout.addWidget(self.footer_summary)
            self.footer_summary.show()
            self.footer_summary.set_model(self.current_model())
            self.cursor_detail.show()
            self._cursor_detail_controller.bind(self.current_tab())
            self._sync_status_label_visibility()
        else:
            self.status_container.setProperty("bottomTabs", False)
            self.status_container.style().unpolish(self.status_container)
            self.status_container.style().polish(self.status_container)
            status_layout.setContentsMargins(0, 0, 0, 0)
            status_layout.setSpacing(0)
            status_layout.addWidget(self.status_label, 1)
            status_layout.addWidget(self.mask_status_label)
            status_layout.addWidget(self.quick_status_label)
            status_layout.addWidget(self.status_notify_label)
            self.footer_summary.hide()
            self.cursor_detail.hide()
            self._cursor_detail_controller.bind(None)
            self.status_label.show()

    def _apply_header_layout(self, theme: str) -> None:
        """Move existing controls between hosts without touching file models."""
        if not hasattr(self, "_navigation_row"):
            self._navigation_row = QWidget(self)
            self._navigation_row.setObjectName("PanelNavigationRow")
            self._navigation_row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            nav = QHBoxLayout(self._navigation_row)
            nav.setContentsMargins(*insets("sm", "xxs"))
            nav.setSpacing(space("xxs"))
            self._nav_overflow = OverflowController(self._navigation_row)
            self._header_theme = None
        buttons = (self.btn_edit_path, self.btn_up, self.btn_home, self.btn_root, self.btn_hotlist, self.btn_history, self.btn_equal)
        self.tab_widget.setCornerWidget(None, Qt.Corner.TopLeftCorner)
        if theme == "stylish":
            self.layout().setContentsMargins(*insets("xs"))
            self.layout().setSpacing(0)
            self.tab_bar.setElideMode(Qt.TextElideMode.ElideRight)
            self.drive_container.hide()
            self.drive_layout.removeWidget(self.drive_combo)
            self.layout().removeWidget(self.breadcrumb_bar)
            nav_layout = self._navigation_row.layout()
            nav_layout.setContentsMargins(*insets("sm", "xxs"))
            nav_layout.insertWidget(0, self.drive_combo, 0)
            nav_layout.insertWidget(1, self.breadcrumb_bar, 1)
            for button in buttons:
                nav_layout.addWidget(button)
                # The drive bar's controller may have collapsed it; the new host decides.
                button.show()
            self._rebuild_status_layout(theme)
            if self.current_tab():
                self._attach_navigation_row(self.current_tab())
            self.drive_combo.show()
            self._navigation_row.show()
        else:
            self.layout().setContentsMargins(*insets("xxs"))
            self.layout().setSpacing(space("xxs"))
            self.tab_bar.setElideMode(Qt.TextElideMode.ElideNone)
            self._navigation_row.layout().removeWidget(self.drive_combo)
            self._navigation_row.layout().removeWidget(self.breadcrumb_bar)
            self._navigation_row.setParent(self)
            self._navigation_row.hide()
            self._rebuild_status_layout(theme)
            self.layout().insertWidget(2, self.breadcrumb_bar)
            self.drive_layout.insertWidget(0, self.drive_combo)
            self.drive_combo.setMinimumWidth(150)
            self.drive_combo.setMaximumWidth(DriveComboBox.MAX_WIDTH)
            for i, button in enumerate(buttons, 1):
                self.drive_layout.insertWidget(i, button)
                button.show()
            for widget in (self.storage_meter, self.loading_bar, self.bg_ops_container):
                self.drive_layout.addWidget(widget)
            self.drive_combo.show()
            self.drive_container.setVisible(self._cfg.get("ui", "drive_bar_visible", default=True))
            self.breadcrumb_bar.show()
        self._header_theme = theme
        self._header_compact: bool | None = None
        self._update_header_compactness()
        self._drive_overflow.refresh()
        self._nav_overflow.refresh()
        self._sync_new_tab_button()
        self.retranslate_ui()
        self._schedule_card_repaint()

    def _attach_navigation_row(self, tab: FilePanelTab) -> None:
        if ThemeManager.instance().get_theme() != "stylish" or not hasattr(self, "_navigation_row"):
            return
        self.tab_widget.setCornerWidget(None, Qt.Corner.TopLeftCorner)
        nav_layout = self._navigation_row.layout()
        if nav_layout.indexOf(self.drive_combo) != 0:
            nav_layout.insertWidget(0, self.drive_combo, 0)
        if nav_layout.indexOf(self.breadcrumb_bar) != 1:
            nav_layout.insertWidget(1, self.breadcrumb_bar, 1)
        if self._quick_view_active or self.tab_bar.isHidden():
            if self._navigation_row.parentWidget() is not self:
                self._navigation_row.setParent(self)
                self.layout().insertWidget(0, self._navigation_row)
        else:
            if self._navigation_row.parentWidget() is not tab:
                self.layout().removeWidget(self._navigation_row)
                tab.layout().insertWidget(0, self._navigation_row, 0)
                tab.layout().setStretch(tab.layout().indexOf(tab.splitter), 1)
        self.drive_combo.show()
        self._navigation_row.show()
        self.breadcrumb_bar.show()
        self._sync_new_tab_button()
        self._schedule_card_repaint()

    def _update_header_compactness(self) -> None:
        """Size the drive combo, footer summary, and storage meter across breakpoints."""
        if not hasattr(self, "_nav_overflow") or ThemeManager.instance().get_theme() != "stylish":
            self._header_compact = None
            if hasattr(self.storage_meter, "set_compact"):
                self.storage_meter.set_compact(False)
            if hasattr(self.storage_meter, "set_show_bar"):
                self.storage_meter.set_show_bar(True)
            return
        w = self.width()
        compact = w < 560
        if getattr(self, "_header_compact", None) != compact:
            self._header_compact = compact
            self.drive_combo.setMinimumWidth(52 if compact else 68)
            self.drive_combo.setMaximumWidth(96 if compact else 156)
            self.drive_combo.updateGeometry()
        if hasattr(self, "footer_summary"):
            self.footer_summary.set_panel_width(w)
        self._cursor_detail_controller.set_panel_width(w)
        if hasattr(self.storage_meter, "set_show_bar"):
            self.storage_meter.set_show_bar(w >= 360)

    def _header_anchor(self, button: QWidget) -> QWidget:
        """Widget a header popup opens below: *button*, else the chevron it collapsed into."""
        if button.isVisible():
            return button
        for name in ("_nav_overflow", "_drive_overflow"):
            controller = getattr(self, name, None)
            if controller is not None and controller.overflow_button.isVisible():
                return controller.overflow_button
        for widget in (self.breadcrumb_bar, self.path_edit):
            if widget.isVisible():
                return widget
        return self

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._update_header_compactness()
        self._sync_new_tab_button()
        self._schedule_card_repaint()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LayoutDirectionChange:
            if hasattr(self, "tab_bar") and self.tab_bar is not None:
                self._refresh_tab_bar_layout()
            self._position_new_tab_button()
            self._schedule_card_repaint()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_header_compactness()
        self._position_new_tab_button()
        self._schedule_card_repaint()

    def closeEvent(self, event: QCloseEvent) -> None:
        # The panel owns the lazily created Quick View container, so release its
        # viewer resources here (the table view never had this attribute).
        if self._quick_view_container is not None:
            if hasattr(self._quick_view_container, "cleanup"):
                self._quick_view_container.cleanup()
        self.shutdown_cursor_detail()
        super().closeEvent(event)

    def shutdown_cursor_detail(self) -> None:
        """Stop footer detail probes; MainWindow calls this when it closes."""
        self._cursor_detail_controller.shutdown()

    def retranslate_ui(self) -> None:
        from .tooltip_registry import get_tooltip_data
        commands = ((self.btn_edit_path, "cm_EditPath"),
                    (self.btn_up, "cm_ChangeDirToParent"), (self.btn_home, "cm_ChangeDirToHome"),
                    (self.btn_root, "cm_ChangeDirToRoot"), (self.btn_hotlist, "cm_DirHotList"),
                    (self.btn_history, "cm_DirHistory"), (self.btn_equal, "cm_TargetEqualSource"))
        fallback = (tr("Enter Full Path and Go"),
                    tr("Go to Parent Directory"), tr("Go to Home Directory."), tr("Go to Root Directory"),
                    tr("Directory Hotlist"), tr("Directory History List"), tr("Target Equal Source"))
        for (button, command), label in zip(commands, fallback, strict=True):
            data = get_tooltip_data(command)
            button.setAccessibleName(data.title if data else label)
            if data:
                button.setAccessibleDescription(data.description)
        self.btn_edit_path.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Enter Full Path and Go.\n\nShortcut: Ctrl+Shift+G\nPaste or type a full path and press Enter to jump.")))
        self.btn_up.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Parent Directory.\n\nShortcut: Backspace | ⌘↑ (Command+Up)\nOr double-click '..' at the top of the file list.")))
        self.btn_home.setToolTip(tr("Go to Home Directory."))
        self.btn_root.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Root Directory.\n\nShortcut: Ctrl+\\")))
        self.btn_hotlist.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Directory Bookmarks / Hotlist.\n\nShortcut: Ctrl+D")))
        self.btn_history.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Directory History.\n\nShortcut: Alt+Down\nBack: Alt+Left\nForward: Alt+Right")))
        self.btn_equal.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=")))
        self.loading_bar.setToolTip(tr("Loading directory contents..."))
        if hasattr(self, "new_tab_button"):
            new_tab_label = tr("New Tab")
            self.new_tab_button.setToolTip(new_tab_label)
            self.new_tab_button.setAccessibleName(new_tab_label)
        if hasattr(self, "footer_summary"):
            self.footer_summary.retranslate_ui()
        self._cursor_detail_controller.retranslate_ui()
        self.drive_combo.setAccessibleDescription(self.storage_meter.description() if hasattr(self.storage_meter, "description") else self.storage_meter.text())
        self.tab_bar._adjust_close_buttons()
        self.quick_search_overlay.retranslate_ui()
        self.breadcrumb_bar.retranslate_ui()
        self.update_mask_status()
        for tab in getattr(self, "tabs", []):
            if hasattr(tab, "retranslate_ui"):
                tab.retranslate_ui()

    @property
    def is_active(self) -> bool:
        return getattr(self, "_is_active_panel", False)

    def minimumSizeHint(self) -> QSize:
        """Allow panel to be resized gracefully by splitters down to compact widths."""
        return QSize(150, 150)

    def set_active_appearance(self, active: bool) -> None:
        """Update active panel visual indicator on container, tab widget, tab bar, and status bar."""
        self._is_active_panel = active
        self.setProperty("activePanel", active)
        self.style().unpolish(self)
        self.style().polish(self)
        if hasattr(self, "tab_widget") and self.tab_widget:
            self.tab_widget.setProperty("activePanel", active)
            self.tab_widget.style().unpolish(self.tab_widget)
            self.tab_widget.style().polish(self.tab_widget)
            self.tab_widget.update()
        if hasattr(self, "tab_bar") and self.tab_bar:
            self.tab_bar.setProperty("activePanel", active)
            self.tab_bar.style().unpolish(self.tab_bar)
            self.tab_bar.style().polish(self.tab_bar)
            self._refresh_tab_bar_layout()
        self.cursor_detail.set_active(active)
        if hasattr(self, "status_container") and self.status_container:
            self.status_container.setProperty("activePanel", active)
            self.status_container.style().unpolish(self.status_container)
            self.status_container.style().polish(self.status_container)
            self.status_container.update()
        self._schedule_card_repaint()

    def _refresh_tab_bar_layout(self) -> None:
        """Re-measure tabs after an active-panel re-polish (#449).

        ``style().polish()`` applies the new stylesheet rules but does not tell
        QTabBar or QTabWidget that tab metrics may have changed. They then keep
        the old tab rectangles and bar width, so a single tab is clipped and the
        scroll arrows appear with nothing to scroll. A StyleChange event makes
        both re-run their layout.
        """
        style_change = QEvent(QEvent.Type.StyleChange)
        QApplication.sendEvent(self.tab_bar, style_change)
        if hasattr(self, "tab_widget") and self.tab_widget:
            QApplication.sendEvent(self.tab_widget, QEvent(QEvent.Type.StyleChange))
        self.tab_bar.update()

    def activate(self) -> None:
        """Activate this panel in the main window and focus its current view."""
        win = self.window()
        if hasattr(win, "_set_active_panel"):
            win._set_active_panel(self)
        view = self.current_view()
        if view:
            view.setFocus()

    equal_clicked = Signal()

    def set_quick_view_mode(self, enabled: bool) -> None:
        from .quick_view_panel import QuickViewContainer
        self._quick_view_active = enabled
        if enabled:
            if self._quick_view_container is None:
                self._quick_view_container = QuickViewContainer(self)
                self.main_stack.addWidget(self._quick_view_container)
            self.main_stack.setCurrentWidget(self._quick_view_container)
        else:
            self.main_stack.setCurrentWidget(self.tab_widget)
            if self._quick_view_container:
                if hasattr(self._quick_view_container, 'cleanup'):
                    self._quick_view_container.cleanup()
                self.main_stack.removeWidget(self._quick_view_container)
                self._quick_view_container.deleteLater()
                self._quick_view_container = None
        self._apply_header_layout(ThemeManager.instance().get_theme())

    def is_quick_view_active(self) -> bool:
        return self._quick_view_active

    def update_quick_view(self, filepath: str, entry: FileEntry | None = None) -> None:
        if self._quick_view_active and self._quick_view_container:
            self._quick_view_container.load_file(filepath, entry)

    def _refresh_drive_list(self, snapshot: tuple[DriveItem, ...] | None = None) -> None:
        """Fill the drive combo from *snapshot*, or from a fresh one when omitted."""
        if snapshot is None:
            snapshot = collect_drive_snapshot()
        combo = self.drive_combo
        combo.blockSignals(True)
        combo.clear()
        for item in snapshot:
            combo.addItem(item.icon, item.text, item.data)
            row = combo.count() - 1
            combo.setItemData(row, item.detail, Qt.ItemDataRole.UserRole + 2)
            if item.is_cloud:
                combo.setItemData(row, True, _CLOUD_ITEM_ROLE)
            if item.connection_label:
                combo.setItemData(row, item.connection_label, _CONNECTION_LABEL_ROLE)
            if item.tooltip:
                combo.setItemData(row, item.tooltip, Qt.ItemDataRole.ToolTipRole)
        combo.blockSignals(False)
        combo.updateGeometry()

    def _on_drive_combo_changed(self, index: int) -> None:
        path = self.drive_combo.itemData(index)
        if path and self.current_model():
            if str(path).startswith("vfs://"):  # a saved connection
                from ..vfs.session_cache import VFSSessionCache
                from .network_credentials_helper import resolve_or_prompt_network_credentials
                VFSSessionCache.open_saved(str(path), self.drive_combo.itemData(index, _CONNECTION_LABEL_ROLE) or "")
                proceed, target_uri = resolve_or_prompt_network_credentials(self, str(path))
                if not proceed:
                    current_path = getattr(self.current_model(), "current_path", "")
                    self._sync_drive_combo_to_path(current_path)
                    return
                path = target_uri or path
            elif self.drive_combo.itemData(index, _CLOUD_ITEM_ROLE) and not self._ensure_drive_access(str(path)):
                current_path = getattr(self.current_model(), "current_path", "")
                self._sync_drive_combo_to_path(current_path)
                return
            self.current_model().navigate_to(path)
            # Restore focus to view so keyboard navigation works in panel
            view = self.current_view()
            if view:
                from PySide6.QtCore import QTimer
                QTimer.singleShot(50, view.setFocus)

    def _ensure_drive_access(self, path: str) -> bool:
        """Make sure a local drive/cloud folder is readable before navigating.

        Inside the macOS App Sandbox, cloud drives under ``~/Library/CloudStorage``
        are unreadable until the user grants access (issue #187). In that case
        the permission onboarding dialog is shown for *path*; once access is
        granted the drive list is refreshed so real cloud entries replace any
        placeholders. Returns ``False`` when access is still missing.
        """
        from ..platform.macos_sandbox import (
            get_bookmark_manager,
            has_full_disk_access,
            is_dir_readable,
            is_sandboxed,
        )

        if not is_sandboxed() or is_dir_readable(path):
            return True
        # Full Disk Access and a bookmark already cover the path: there is
        # nothing left to grant, so let normal navigation report the error.
        if has_full_disk_access() and get_bookmark_manager().has_access_to(path):
            return True

        from .permission_onboarding import PermissionOnboardingDialog

        dlg = PermissionOnboardingDialog(self, target_path=path)
        dlg.exec()
        if not is_dir_readable(path):
            self.show_status_message(
                safe_tr("Access to %s was not granted.", path), timeout_ms=5000
            )
            return False
        self._refresh_drive_list()
        return True

    def _on_btn_up_clicked(self) -> None:
        window = self.window()
        if hasattr(window, "execute_command"):
            window.execute_command("cm_ChangeDirToParent")
        elif self.current_model():
            self.current_model().navigate_parent()

    def _on_btn_home_clicked(self) -> None:
        if self.current_model():
            self.current_model().navigate_to(real_home())

    def _on_btn_root_clicked(self) -> None:
        self.change_dir_to_root()

    def change_dir_to_root(self) -> None:
        """Go to the root, or back to the lock path for path-resetting locked tabs (DC cm_ChangeDirToRoot)."""
        tab = self.current_tab()
        if tab is None:
            return
        if tab.lock_mode == LOCK_PATH_RESETS and tab.base_path:
            tab.reset_to_base()
            return
        tab.model.navigate_to("/")

    def _on_btn_equal_clicked(self) -> None:
        self.equal_clicked.emit()

    def start_edit_path(self) -> None:
        """Switch this panel's breadcrumb bar into inline text-input mode."""
        self._path_submit_token += 1
        self._pending_path_submit_tab = None
        self.focused.emit(self)
        self.breadcrumb_bar.enable_edit_mode()
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_EditPath")

    def cancel_edit_path(self, *, restore_focus: bool = False) -> None:
        """Cancel inline path editing and discard any pending path validation."""
        self._path_submit_token += 1
        self._pending_path_submit_tab = None
        self.breadcrumb_bar.disable_edit_mode()
        if restore_focus:
            view = self.current_view()
            if view is not None:
                view.setFocus()

    def toggle_edit_path(self) -> None:
        """Toggle inline path edit mode from the path bar button."""
        if self.breadcrumb_bar.consume_buddy_cancel() or self.breadcrumb_bar.is_editing:
            self.cancel_edit_path(restore_focus=True)
            return
        self.start_edit_path()

    def _on_breadcrumb_edit_cancelled_by_escape(self) -> None:
        self._path_submit_token += 1
        self._pending_path_submit_tab = None
        view = self.current_view()
        if view is not None:
            view.setFocus()

    def _on_breadcrumb_edit_cancelled_by_focus_out(self) -> None:
        self._path_submit_token += 1
        self._pending_path_submit_tab = None

    def _show_path_input_error(self, message: str) -> None:
        self._pending_path_submit_tab = None
        self.breadcrumb_bar.set_input_error(True, message)
        self.show_status_message(message, timeout_ms=5000)

    def _retire_path_classify_call(self, call: BackgroundCall) -> None:
        try:
            self._path_classify_calls.remove(call)
        except ValueError:
            pass
        call.deleteLater()

    def _on_path_classify_finished(
        self,
        call: BackgroundCall,
        token: int,
        tab: FilePanelTab,
        result: object,
        fallback_target: str,
    ) -> None:
        self._retire_path_classify_call(call)
        kind, resolved = result if isinstance(result, tuple) and len(result) == 2 else ("missing", fallback_target)
        self._handle_classified_local_path(token, tab, kind, resolved)

    def focus_file(self, path: str) -> bool:
        """Move the cursor to *path* if it is listed in the current directory."""
        model = self.current_model()
        if model is None or not same_path(os.path.dirname(path), model.current_path):
            return False
        self._focus_file_in_current_dir(model, os.path.basename(path))
        return True

    def _focus_file_in_current_dir(self, model: FileSystemModel, filename: str) -> None:
        idx = model.index_of_name(filename)
        if idx < 0:
            return
        view = self.current_view()
        model.set_active_row(idx)
        if view is not None:
            model_idx = model.index(idx, 0)
            view.setCurrentIndex(model_idx)
            selection_model = view.selectionModel()
            if selection_model is not None:
                selection_model.setCurrentIndex(
                    model_idx,
                    QItemSelectionModel.SelectionFlag.Current | QItemSelectionModel.SelectionFlag.NoUpdate,
                )
            view.scrollTo(model_idx, QAbstractItemView.ScrollHint.EnsureVisible)

    def _handle_classified_local_path(
        self,
        token: int,
        tab: FilePanelTab,
        kind: str,
        target: str,
    ) -> None:
        if (
            token != self._path_submit_token
            or tab is not self.current_tab()
            or not self.breadcrumb_bar.is_editing
        ):
            return
        model = tab.model
        if kind in ("dir", "permission"):
            if kind == "dir" and same_path(target, model.current_path):
                self.cancel_edit_path(restore_focus=True)
                return
            self._pending_path_submit_tab = tab
            model.navigate_to(target)
            return
        if kind == "file":
            parent_dir = os.path.dirname(target)
            filename = os.path.basename(target)
            if same_path(parent_dir, model.current_path):
                self._focus_file_in_current_dir(model, filename)
                self.cancel_edit_path(restore_focus=True)
                return
            self._pending_path_submit_tab = tab
            model.request_focus(filename)
            model.navigate_to(parent_dir)
            return
        self._show_path_input_error(safe_tr("Path does not exist: %s", target))

    def _on_breadcrumb_path_submitted(self, raw_text: str) -> None:
        tab = self.current_tab()
        model = tab.model if tab is not None else None
        if tab is None or model is None:
            self.cancel_edit_path(restore_focus=True)
            return
        target = normalize_entered_path(raw_text, base_dir=model.current_path)
        if not target:
            self.cancel_edit_path(restore_focus=True)
            return
        if target.startswith("search://"):
            self._show_path_input_error(safe_tr("Unsupported path scheme: %s", target))
            return
        if target.startswith("vfs://"):
            if same_path(target, model.current_path):
                self.cancel_edit_path(restore_focus=True)
                return
            self._path_submit_token += 1
            self._pending_path_submit_tab = tab
            model.navigate_to(target)
            return

        self._path_submit_token += 1
        token = self._path_submit_token
        call = BackgroundCall(lambda p=target: _classify_local_path(p), parent=self)
        self._path_classify_calls.append(call)
        call.finished.connect(
            lambda res, t=token, tb=tab, c=call, p=target: self._on_path_classify_finished(
                c, t, tb, res, p
            )
        )
        done, result = call.start(grace_ms=150)
        if done:
            self._retire_path_classify_call(call)
            kind, resolved = result if isinstance(result, tuple) and len(result) == 2 else ("missing", target)
            self._handle_classified_local_path(token, tab, kind, resolved)

    def _show_bookmarks_menu(self) -> Any:
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_DirHotList")
        from atbcmder.ui.hotlist_popup import HotlistPopup
        from atbcmder.core.hotlist_config import HotlistConfig
        current_path = self.current_model().current_path if self.current_model() else ""
        self._hotlist_popup = HotlistPopup(HotlistConfig(), current_path, self)
        self._hotlist_popup.destroyed.connect(lambda: setattr(self, "_hotlist_popup", None))
        
        # Connections
        self._hotlist_popup.navigate_requested.connect(
            lambda p: self.current_model().navigate_to(p) if self.current_model() else None
        )
        self._hotlist_popup.configure_requested.connect(
            lambda: self.window().cmd_WorkWithDirectoryHotlist() if hasattr(self.window(), "cmd_WorkWithDirectoryHotlist") else None
        )
        
        anchor = self._header_anchor(self.btn_hotlist)
        self._hotlist_popup.show_below(anchor, self)
        return self._hotlist_popup

    def _show_history_popup(self, non_blocking: bool = False) -> QMenu | None:
        """Popup a menu listing recent navigation history paths."""
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_DirHistory")
        model = self.current_model()
        if not model:
            return None
        recent_paths = model._nav_history.get_recent_list(limit=20)

        menu = QMenu(self)
        self._history_menu = menu
        if hasattr(menu, "destroyed"):
            menu.destroyed.connect(lambda: setattr(self, "_history_menu", None))
        menu.setTitle(tr("Navigation History"))

        if not recent_paths:
            empty_act = menu.addAction(tr("(No history yet)"))
            empty_act.setEnabled(False)
        else:
            current = model.current_path
            for path in recent_paths:
                # Show friendly label for VFS paths
                if path.startswith("vfs://"):
                    try:
                        from ..vfs.base_network import parse_vfs_url
                        url_obj = parse_vfs_url(path)
                        label = f"[{url_obj.scheme.upper()}] {url_obj.host}{url_obj.path}" if url_obj else path
                    except Exception:
                        label = path
                else:
                    label = path
                act = menu.addAction(label)
                act.setToolTip(path)
                if path == current:
                    act.setEnabled(False)
                    font = act.font()
                    font.setBold(True)
                    act.setFont(font)
                else:
                    act.triggered.connect(
                        lambda checked=False, p=path: self.current_model().navigate_to(p)
                    )

        # Pop up below the history button if available, otherwise below path_edit
        ref_widget = self._header_anchor(self.btn_history)
        pos = ref_widget.mapToGlobal(ref_widget.rect().bottomLeft())
        if non_blocking:
            menu.popup(pos)
        else:
            menu.exec(pos)
        return menu

    def _sync_drive_combo_to_path(self, path: str) -> None:
        """Synchronize the drive_combo selection to match the active path without triggering navigation."""
        if not hasattr(self, "drive_combo") or self.drive_combo.count() == 0 or not path:
            return

        is_vfs = path.startswith("vfs://")
        clean_path = path.rstrip("/")

        best_idx = -1
        best_len = -1

        for i in range(self.drive_combo.count()):
            data = self.drive_combo.itemData(i)
            if not isinstance(data, str) or not data:
                continue

            if is_vfs:
                if data.startswith("vfs://"):
                    clean_data = data.rstrip("/")
                    if clean_path == clean_data or clean_path.startswith(clean_data + "/"):
                        if len(clean_data) > best_len:
                            best_len = len(clean_data)
                            best_idx = i
                continue

            if data.startswith("vfs://"):
                continue

            try:
                norm_path = os.path.abspath(path)
                norm_data = os.path.abspath(data)
            except Exception as exc:
                logger.debug("Skipping unnormalizable drive path %r: %s", data, exc)
                continue

            # Check if norm_path is under norm_data (or exact match)
            if norm_path == norm_data or norm_path.startswith(norm_data.rstrip(os.sep) + os.sep):
                match_len = len(norm_data)
            else:
                # Also check realpath in case one is a symlink (e.g. ~/OneDrive -> ~/Library/CloudStorage/OneDrive-个人)
                try:
                    real_path = os.path.realpath(norm_path)
                    real_data = os.path.realpath(norm_data)
                    if real_path == real_data or real_path.startswith(real_data.rstrip(os.sep) + os.sep):
                        match_len = len(real_data)
                    else:
                        match_len = -1
                except Exception:
                    match_len = -1

            if match_len > best_len:
                best_len = match_len
                best_idx = i

        if best_idx >= 0 and self.drive_combo.currentIndex() != best_idx:
            self.drive_combo.blockSignals(True)
            self.drive_combo.setCurrentIndex(best_idx)
            self.drive_combo.blockSignals(False)
            self.drive_combo.updateGeometry()

    def _update_drive_info(self, path: str) -> None:
        self._sync_drive_combo_to_path(path)
        from ..core.file_ops import get_disk_usage
        total, used, free = get_disk_usage(path)
        if total > 0:
            _GB = 1_000_000_000  # decimal GB to match macOS Storage panel
            free_gb = free / _GB
            total_gb = total / _GB
            self.drive_info_label.setText(safe_tr("%s / %s Free", f"{free_gb:.1f}GB", f"{total_gb:.1f}GB"))
            if hasattr(self, "storage_meter") and self.storage_meter:
                self.storage_meter.set_usage(used, total)
        elif used > 0:
            _GB = 1_000_000_000
            used_gb = used / _GB
            self.drive_info_label.setText(safe_tr("%s Used", f"{used_gb:.1f}GB"))
            if hasattr(self, "storage_meter") and self.storage_meter:
                self.storage_meter.set_usage(used, 0)
        else:
            self.drive_info_label.setText("")
            if hasattr(self, "storage_meter") and self.storage_meter:
                self.storage_meter.set_usage(0, 0)


    def show_status_message(self, msg: str, timeout_ms: int = 5000) -> None:
        """Show *msg* in the right-side notification label of this panel's status bar.

        The left-side *status_label* (which shows the model's file/selection
        counts) is never touched.  After *timeout_ms* milliseconds the
        notification label is cleared and hidden automatically.
        Repeated calls before the timer fires simply reset the countdown.
        """
        self.status_notify_label.setText(msg)
        self.status_notify_label.show()
        # Read results to VoiceOver too, since they no longer arrive in an alert (#455).
        from .in_window_feedback import announce
        announce(self.status_notify_label, msg)

        # Create the restore timer lazily so we don't add overhead at init time.
        if not hasattr(self, "_status_restore_timer"):
            self._status_restore_timer = QTimer(self)
            self._status_restore_timer.setSingleShot(True)
            self._status_restore_timer.timeout.connect(self._restore_model_status)

        self._status_restore_timer.start(timeout_ms)

    def _restore_model_status(self) -> None:
        """Clear and hide the notification label; *status_label* is not touched."""
        self.status_notify_label.setText("")
        self.status_notify_label.hide()

    def _show_tab_bar_context_menu(self, pos: QPoint) -> None:
        from PySide6.QtWidgets import QMenu
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        from atbcmder.core.hotkeys import HotkeyManager
        from atbcmder.core.cmd_registry import get_registry

        # Ensure this panel is activated when showing tab context menu
        self.activate()

        tab_idx = self.tab_widget.tabBar().tabAt(pos)
        has_tab = 0 <= tab_idx < len(self.tabs)
        can_close = len(self.tabs) > 1

        _hk_mgr = HotkeyManager()
        _reg = get_registry()

        def _apply_shortcut(action: "QAction", cmd_id: str) -> bool:
            """Apply the current hotkey for cmd_id to action (display-only, visible in context menu)."""
            info = _reg.get_info(cmd_id)
            ctx = info.hotkey_context if info else "Main"
            keys = _hk_mgr.keys_for_command(cmd_id, ctx)
            if not keys and ctx != "Main":
                keys = _hk_mgr.keys_for_command(cmd_id, "Main")
            if not keys and ctx != "FilePanel":
                keys = _hk_mgr.keys_for_command(cmd_id, "FilePanel")
            if keys:
                action.setShortcut(QKeySequence(keys[0]))
                action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
                action.setShortcutVisibleInContextMenu(True)
                return True
            return False

        menu = QMenu(self)

        # Determine target path for new tab: right-clicked tab's path or current panel path
        target_path = ""
        if has_tab and self.tabs[tab_idx].model:
            target_path = self.tabs[tab_idx].model.current_path or getattr(self.tabs[tab_idx], "initial_path", "")
        elif self.current_model():
            target_path = self.current_model().current_path or getattr(self.current_tab(), "initial_path", "")

        # Standard tab actions
        act_new = menu.addAction(tr("New Tab"))
        act_new.triggered.connect(lambda: (self.activate(), self.add_tab(target_path)))
        _apply_shortcut(act_new, "cm_NewTab")

        if hasattr(self.window(), "cmd_OpenDirInNewTab"):
            act_open_dir = menu.addAction(tr("Open Current Directory in New Tab"))
            act_open_dir.triggered.connect(lambda: (self.activate(), self.window().cmd_OpenDirInNewTab()))
            _apply_shortcut(act_open_dir, "cm_OpenDirInNewTab")

        act_rename = menu.addAction(tr("Rename Tab"))
        if has_tab and hasattr(self.window(), "cmd_RenameTab"):
            act_rename.triggered.connect(lambda: (self.activate(), self.tab_widget.setCurrentIndex(tab_idx), self.window().cmd_RenameTab()))
        else:
            act_rename.setEnabled(False)
        _apply_shortcut(act_rename, "cm_RenameTab")

        menu.addSeparator()

        act_close = menu.addAction(tr("Close Tab"))
        if has_tab and can_close:
            act_close.triggered.connect(lambda: (self.activate(), self.close_tab(tab_idx)))
        else:
            act_close.setEnabled(False)
        _apply_shortcut(act_close, "cm_CloseTab")

        act_close_other = menu.addAction(tr("Close Other Tabs"))
        if has_tab and can_close:
            target_tab = self.tabs[tab_idx]
            def _close_other_tabs(checked: bool = False, keep_tab: FilePanelTab = target_tab) -> None:
                self.activate()
                for i in range(len(self.tabs) - 1, -1, -1):
                    if self.tabs[i] is not keep_tab:
                        self.close_tab(i)
            act_close_other.triggered.connect(_close_other_tabs)
        else:
            act_close_other.setEnabled(False)
        _apply_shortcut(act_close_other, "cm_CloseOtherTabs")

        if hasattr(self.window(), "cmd_CloseAllTabs"):
            act_close_all = menu.addAction(tr("Close All Tabs"))
            if can_close:
                act_close_all.triggered.connect(lambda: (self.activate(), self.window().cmd_CloseAllTabs()))
            else:
                act_close_all.setEnabled(False)
            _apply_shortcut(act_close_all, "cm_CloseAllTabs")

        if hasattr(self.window(), "cmd_CloseDuplicateTabs"):
            act_close_dup = menu.addAction(tr("Close Duplicate Tabs"))
            act_close_dup.triggered.connect(lambda: (self.activate(), self.window().cmd_CloseDuplicateTabs()))
            _apply_shortcut(act_close_dup, "cm_CloseDuplicateTabs")

        menu.addSeparator()

        # Tab lock options (DC/TC tab menu: mutually exclusive lock states)
        from PySide6.QtGui import QActionGroup
        lock_group = QActionGroup(menu)
        lock_group.setExclusive(True)
        current_lock = self.tabs[tab_idx].lock_mode if has_tab else LOCK_NORMAL
        for label, mode, cmd_id in (
            (tr("Unlock tab"), LOCK_NORMAL, "cm_SetTabOptionNormal"),
            (tr("Lock this tab"), LOCK_DIRS_IN_NEW_TAB, "cm_SetTabOptionLock"),
            (tr("Locked, but directory changes allowed"), LOCK_PATH_RESETS, "cm_SetTabOptionLockWithSubdirs"),
        ):
            act_lock = menu.addAction(label)
            act_lock.setCheckable(True)
            act_lock.setChecked(current_lock == mode)
            lock_group.addAction(act_lock)
            if has_tab:
                act_lock.triggered.connect(
                    lambda checked=False, m=mode, i=tab_idx: (self.activate(), self.set_tab_lock_mode(i, m))
                )
            else:
                act_lock.setEnabled(False)
            applied = _apply_shortcut(act_lock, cmd_id)
            if not applied and has_tab:
                is_next_toggle_target = (
                    (current_lock == LOCK_NORMAL and mode == LOCK_DIRS_IN_NEW_TAB)
                    or (current_lock != LOCK_NORMAL and mode == LOCK_NORMAL)
                )
                if is_next_toggle_target:
                    _apply_shortcut(act_lock, "cm_ToggleLockTab")

        menu.addSeparator()

        # Save / Load standard tabs
        if hasattr(self.window(), "cmd_SaveTabs"):
            act_save = menu.addAction(tr("Save Tabs to File"))
            act_save.triggered.connect(lambda: (self.activate(), self.window().cmd_SaveTabs()))
            _apply_shortcut(act_save, "cm_SaveTabs")

        if hasattr(self.window(), "cmd_LoadTabs"):
            act_load = menu.addAction(tr("Load Tabs from File"))
            act_load.triggered.connect(lambda: (self.activate(), self.window().cmd_LoadTabs()))
            _apply_shortcut(act_load, "cm_LoadTabs")

        menu.addSeparator()

        # Favorite Tabs
        if hasattr(self.window(), "cmd_SaveFavoriteTabs"):
            act_fav_save = menu.addAction(tr("Save current tabs to a New Favorite Tabs"))
            act_fav_save.triggered.connect(lambda: (self.activate(), self.window().cmd_SaveFavoriteTabs()))
            _apply_shortcut(act_fav_save, "cm_SaveFavoriteTabs")

        if hasattr(self.window(), "_load_favorite_set"):
            fav_menu = menu.addMenu(tr("Load tabs from Favorite Tabs"))
            manager = FavoriteTabsManager()
            for s in manager.list_sets():
                act = fav_menu.addAction(str(s.name))
                # Capture the name in lambda closure
                act.triggered.connect(lambda checked=False, name=s.name: (self.activate(), self.window()._load_favorite_set(name)))

        menu.addSeparator()

        # Configurations
        if hasattr(self.window(), "cmd_ConfigFolderTabs"):
            act_conf_tabs = menu.addAction(tr("Configuration of folder tabs"))
            act_conf_tabs.triggered.connect(self.window().cmd_ConfigFolderTabs)
            _apply_shortcut(act_conf_tabs, "cm_ConfigFolderTabs")

        if hasattr(self.window(), "cmd_ConfigFavoriteTabs"):
            act_conf_fav = menu.addAction(tr("Configuration of Favorite Tabs"))
            act_conf_fav.triggered.connect(self.window().cmd_ConfigFavoriteTabs)
            _apply_shortcut(act_conf_fav, "cm_ConfigFavoriteTabs")

        menu.exec(self.tab_widget.tabBar().mapToGlobal(pos))

    def cmd_MakeDir(self) -> None:
        """Create a new directory in the current model's path."""
        window = self.window()
        if hasattr(window, "cmd_MakeDir") and window != self:
            window.cmd_MakeDir()
            return
        model = self.current_model()
        if not model:
            return
        from atbcmder.core.file_ops import make_directory
        name, ok = get_text_sheet(self, tr("Create Directory"), tr("Enter folder name:"))
        if ok and name:
            if model.current_path.startswith("vfs://"):
                from atbcmder.vfs.vfs_manager import join_vfs_uri
                path = join_vfs_uri(model.current_path, name)
            else:
                path = os.path.join(model.current_path, name)
            res = make_directory(path)
            if not res.success:
                QMessageBox.critical(self, tr("Error"), res.message)
            else:
                model.request_focus(name)
            model.refresh()

    def cmd_EditNew(self) -> None:
        """Create and edit a new file; the main window owns the single implementation."""
        window = self.window()
        if window is self or not hasattr(window, "cmd_EditNew"):
            return
        if hasattr(window, "_set_active_panel"):
            window._set_active_panel(self)
        window.cmd_EditNew()

    def _create_context_menu(
        self,
        background: bool = False,
        target_path: str | None = None,
    ) -> QMenu:
        """Create directory/file context menu for FilePanel without displaying it."""
        from PySide6.QtWidgets import QMenu
        from .utils import get_action_icon
        window = self.window()
        menu = QMenu(self)
        dir_to_analyze: str | None = target_path

        if not dir_to_analyze and not background:
            model = self.current_model()
            if model:
                entry = model.get_active_entry()
                if entry and entry.is_dir and entry.name != "..":
                    dir_to_analyze = entry.path

        if not background:
            act_open = menu.addAction(get_action_icon("cm_Execute", "document-open"), tr("Open"))
            if hasattr(window, "cmd_Execute"):
                act_open.triggered.connect(window.cmd_Execute)

            menu.addSeparator()
            act_mkdir = menu.addAction(get_action_icon("cm_MakeDir"), tr("New Folder"))
            act_mkdir.setShortcut(QKeySequence("F7"))
            act_mkdir.triggered.connect(self.cmd_MakeDir)

            act_newfile = menu.addAction(get_action_icon("cm_EditNew", "document-new"), tr("New File"))
            act_newfile.setShortcut(QKeySequence("Shift+F4"))
            act_newfile.triggered.connect(self.cmd_EditNew)

            if dir_to_analyze:
                menu.addSeparator()
                act_analyze = menu.addAction(get_action_icon("cm_CalculateSpace"), tr("Analyze Disk Usage..."))
                act_analyze.triggered.connect(lambda: self.analyze_disk_usage(dir_to_analyze))

            menu.addSeparator()
            act_props = menu.addAction(get_action_icon("cm_FileProperties"), tr("Properties"))
            if hasattr(window, "cmd_FileProperties"):
                act_props.triggered.connect(window.cmd_FileProperties)
        else:
            act_refresh = menu.addAction(get_action_icon("cm_Refresh"), tr("Refresh"))
            act_refresh.setShortcut(QKeySequence("F9"))
            if hasattr(window, "cmd_Refresh"):
                act_refresh.triggered.connect(window.cmd_Refresh)

            menu.addSeparator()
            act_mkdir = menu.addAction(get_action_icon("cm_MakeDir"), tr("New Folder"))
            act_mkdir.setShortcut(QKeySequence("F7"))
            act_mkdir.triggered.connect(self.cmd_MakeDir)

            act_newfile = menu.addAction(get_action_icon("cm_EditNew", "document-new"), tr("New File"))
            act_newfile.setShortcut(QKeySequence("Shift+F4"))
            act_newfile.triggered.connect(self.cmd_EditNew)

            curr = self.current_model().current_path if self.current_model() else ""
            if curr:
                menu.addSeparator()
                act_analyze = menu.addAction(get_action_icon("cm_CalculateSpace"), tr("Analyze Disk Usage..."))
                act_analyze.triggered.connect(lambda: self.analyze_disk_usage(curr))

        menu.addSeparator()
        act_term = menu.addAction(get_action_icon("cm_RunTerm"), tr("Open System Terminal Here"))
        if hasattr(window, "cmd_RunTerm"):
            act_term.triggered.connect(lambda: window.cmd_RunTerm(panel=self))

        for act in menu.actions():
            if not act.shortcut().isEmpty():
                act.setShortcutVisibleInContextMenu(True)

        return menu

    def _show_context_menu(
        self,
        pos: QPoint | None = None,
        background: bool = False,
        target_path: str | None = None,
        exec_menu: bool = True,
    ) -> QMenu | None:
        """Create and display directory/file context menu for FilePanel."""
        window = self.window()
        if hasattr(window, "show_context_menu") and not target_path:
            return window.show_context_menu(pos, self, background=background, exec_menu=exec_menu)

        menu = self._create_context_menu(background=background, target_path=target_path)
        if exec_menu and pos is not None:
            menu.exec(pos)
        return menu

    def analyze_disk_usage(self, target_path: str | None = None) -> Any:
        """Open DiskAnalyzePanel dialog for given path or current active directory."""
        from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel
        path = target_path
        if not path:
            if self.current_model():
                entry = self.current_model().get_active_entry()
                if entry and entry.is_dir and entry.name != "..":
                    path = entry.path
                else:
                    path = self.current_model().current_path
            else:
                path = real_home()

        parent_win = self.window() if self.window() != self else self
        dlg = DiskAnalyzePanel(target_path=path, parent=parent_win)
        if hasattr(parent_win, "_navigate_to_file"):
            dlg.open_in_panel_requested.connect(parent_win._navigate_to_file)
        dlg.show()
        return dlg

    def current_tab(self) -> FilePanelTab | None:
        try:
            idx = self.tab_widget.currentIndex()
            if idx >= 0 and idx < len(self.tabs):
                return self.tabs[idx]
        except (RuntimeError, AttributeError):
            return None
        return None


    def current_model(self) -> FileSystemModel | None:
        tab = self.current_tab()
        return tab.model if tab else None

    def all_models(self) -> list[FileSystemModel]:
        return [tab.model for tab in self.tabs if getattr(tab, 'model', None) is not None]

    def current_view(self) -> FileTableView | None:
        tab = self.current_tab()
        return tab.view if tab else None

    def _update_tab_bar_visibility(self) -> None:
        """Update tab bar visibility according to 'always_visible' setting."""
        always = self._cfg.get("tabs", "always_visible", default=True)
        if not always:
            self.tab_widget.tabBar().setVisible(len(self.tabs) > 1)
        else:
            self.tab_widget.tabBar().setVisible(True)
        if ThemeManager.instance().get_theme() == "stylish" and hasattr(self, "_navigation_row"):
            cur = self.current_tab()
            if cur is not None:
                self._attach_navigation_row(cur)
            self._rebuild_status_layout("stylish")
        self._sync_new_tab_button()
        self._schedule_card_repaint()

    def apply_tab_settings(self) -> None:
        """Apply all tab-related settings from Config (position, visibility, titles)."""
        pos = self._cfg.get("tabs", "position", default="top")
        if pos == "bottom":
            self.tab_widget.setTabPosition(QTabWidget.TabPosition.South)
        else:
            self.tab_widget.setTabPosition(QTabWidget.TabPosition.North)
        self._update_tab_bar_visibility()
        self.update_tab_titles()
        self._apply_header_layout(ThemeManager.instance().get_theme())

    def update_tab_titles(self) -> None:
        """Refresh displayed titles and icons of all tabs respecting limit and asterisk."""
        for i, tab in enumerate(self.tabs):
            path = (tab.model.current_path if (tab.model and tab.model.current_path) else "") or getattr(tab, "initial_path", "")
            self.tab_widget.setTabText(i, self._get_tab_title(path, tab=tab))
            self.tab_widget.setTabIcon(i, self._get_tab_icon(path, tab=tab))

    def _get_tab_icon(self, path: str, tab: FilePanelTab | None = None) -> QIcon:
        """Return a crisp semantic icon for the given tab path and lock state."""
        if not path:
            return get_symbol_icon("folder", size=16)
        if path.startswith("search://"):
            return get_symbol_icon("search", size=16)
        if tab and getattr(tab, "lock_mode", "normal") != "normal":
            return get_symbol_icon("lock", size=16)
        if path.startswith("vfs://"):
            return get_symbol_icon("folder", size=16)
        try:
            norm = os.path.normpath(path)
            if norm == os.path.normpath(real_home()):
                return get_symbol_icon("home", size=16)
            if norm in ("/", os.path.abspath(os.sep)):
                return get_symbol_icon("root", size=16)
        except Exception as exc:  # Generic folder icon below is a fine fallback.
            logger.debug("Failed to resolve icon for path %r: %s", path, exc)
        return get_symbol_icon("folder", size=16)

    def _get_tab_title(self, path: str, tab: FilePanelTab | None = None) -> str:
        if not path:
            return ""
        custom = getattr(tab, "custom_title", "") if tab is not None else ""
        if custom and getattr(tab, "custom_title_path", None) == path:
            title = custom
        elif path.startswith("search://"):
            sub = path[len("search://"):].strip()
            title = tr("Search Results") if not sub or sub == "Search Results" else sub
        else:
            clean_path = path.rstrip("/")
            if clean_path.startswith("vfs://"):
                name = os.path.basename(clean_path)
                if name and not name.endswith(":") and not name.startswith("vfs:"):
                    title = name
                else:
                    title = clean_path
            else:
                clean_path = path.rstrip(os.sep)
                title = os.path.basename(clean_path) or path

        limit = self._cfg.get("tabs", "limit", default=32)
        try:
            limit = int(limit)
        except (ValueError, TypeError):
            limit = 32
        if limit > 0 and len(title) > limit:
            title = title[:limit] + ".."

        if tab and getattr(tab, "lock_mode", "normal") != "normal":
            if self._cfg.get("tabs", "show_asterisk_for_locked", default=True):
                title = f"*{title}"

        return title

    def add_tab(self, path: str, tab_state: TabState | None = None, reuse_existing: bool = False,
                index: int | None = None, activate: bool = True) -> None:
        """Open a tab for *path*; ``activate=False`` adds it behind the current tab."""
        # Check if an existing unlocked tab can be reused
        if (
            reuse_existing
            and tab_state is None
            and self._cfg.get("tabs", "reuse_tab_when_possible", default=True)
            and path
            and not path.startswith("search://")
        ):
            norm_target = os.path.normpath(path)
            for existing_tab in self.tabs:
                if (
                    getattr(existing_tab, "lock_mode", "normal") == "normal"
                    and existing_tab.model
                ):
                    existing_path = (existing_tab.model.current_path if (existing_tab.model and existing_tab.model.current_path) else "") or getattr(existing_tab, "initial_path", "")
                    if existing_path and os.path.normpath(existing_path) == norm_target:
                        self.tab_widget.setCurrentWidget(existing_tab)
                        return

        tab = FilePanelTab(path, self, side=self._side, tab_state=tab_state)
        self._connect_tab_signals(tab)

        title = self._get_tab_title(path, tab=tab)
        icon = self._get_tab_icon(path, tab=tab)
        if index is None:
            index = self._new_tab_index()
        if 0 <= index < len(self.tabs):
            self.tabs.insert(index, tab)
            self.tab_widget.insertTab(index, tab, icon, title)
        else:
            self.tabs.append(tab)
            self.tab_widget.addTab(tab, icon, title)
        idx = self.tab_widget.indexOf(tab)
        if idx >= 0:
            self.tab_widget.setTabToolTip(idx, self._get_tab_tooltip(path, tab))
        if activate:
            self.tab_widget.setCurrentWidget(tab)
        elif self.tab_widget.currentWidget() is not tab:
            tab.model.set_results_visible(False)  # hidden tab: no background polling
        self._update_tab_bar_visibility()

    def _new_tab_index(self) -> int:
        """Index for a newly opened tab: right after the active one (DC ``tb_open_new_near_current``)."""
        current = self.tab_widget.currentIndex()
        if current >= 0 and self._cfg.get("tabs", "open_new_near_current", default=True):
            return current + 1
        return len(self.tabs)

    def _on_locked_navigation(self, tab: FilePanelTab, target: str) -> None:
        """A "Lock this tab" tab refused *target*: open it in a tab right after the locked one."""
        if tab not in self.tabs:
            return
        self._path_submit_token += 1
        self._pending_path_submit_tab = None
        if self.breadcrumb_bar.is_editing:
            self.cancel_edit_path(restore_focus=True)
        self.add_tab(target, reuse_existing=True, index=self.tabs.index(tab) + 1)

    def _on_locked_navigation_refused(self, tab: FilePanelTab, target: str) -> None:
        if tab is self.current_tab():
            self._path_submit_token += 1
            self._pending_path_submit_tab = None
            if self.breadcrumb_bar.is_editing:
                self.cancel_edit_path(restore_focus=True)
            self.show_status_message(tr("This tab is locked; directory changes are disabled."), timeout_ms=4000)

    def set_tab_lock_mode(self, index: int, mode: str, *, emit_command: bool = True) -> None:
        """Apply *mode* to the tab at *index* and refresh its title, icon and tooltip."""
        if not (0 <= index < len(self.tabs)):
            return
        tab = self.tabs[index]
        tab.lock_mode = mode
        self.update_tab_titles()
        path = tab.model.current_path or tab.initial_path
        self.tab_widget.setTabToolTip(index, self._get_tab_tooltip(path, tab))
        if emit_command:
            win = self.window()
            if hasattr(win, "command_executed"):
                win.command_executed.emit("cm_ToggleLockTab")

    def _get_tab_tooltip(self, path: str, tab: FilePanelTab | None) -> str:
        """Tooltip shows the lock path first for locked tabs (DC: ``'* ' + LockPath``)."""
        if tab is not None and tab.is_locked and tab.base_path and not same_path(tab.base_path, path):
            return f"* {tab.base_path}\n{path}"
        if tab is not None and tab.is_locked:
            return f"* {path}"
        return path

    def revert_tab_to_base(self, tab: FilePanelTab | None = None) -> bool:
        """Reset a "Locked, but directory changes allowed" tab to its lock path."""
        tab = tab or self.current_tab()
        return bool(tab and tab.reset_to_base())

    def _connect_tab_signals(self, tab: FilePanelTab) -> None:
        """Connect FilePanelTab signals (model, view, and lock guards) to this panel."""
        tab.path_changed.connect(self._on_tab_path_changed)
        tab.model.directory_entered.connect(lambda _path, t=tab: self._on_tab_directory_entered(t))
        tab.activated_entry.connect(self._on_entry_activated)
        tab.model.status_changed.connect(lambda msg, t=tab: self._on_tab_status_changed(t, msg))
        tab.files_dropped.connect(self.files_dropped.emit)
        if hasattr(tab, "active_item_changed"):
            tab.active_item_changed.connect(self.active_item_changed.emit)
        if hasattr(tab, "drop_requested"):
            tab.drop_requested.connect(self.drop_requested.emit)
        tab.quick_search_triggered.connect(self._on_quick_search_triggered)
        tab.model.load_error.connect(lambda msg, t=tab: self._on_tab_load_error(t, msg))
        tab.loading_changed.connect(lambda loading, t=tab: self._on_tab_loading_changed(t, loading))
        tab.model_error.connect(lambda msg, t=tab: self._on_tab_model_error(t, msg))
        tab.locked_navigation_requested.connect(lambda target, t=tab: self._on_locked_navigation(t, target))
        tab.locked_navigation_refused.connect(lambda target, t=tab: self._on_locked_navigation_refused(t, target))
        if hasattr(tab, "open_in_new_tab_requested"):
            tab.open_in_new_tab_requested.connect(self.add_tab)
        if hasattr(tab, "eject_volume_requested"):
            tab.eject_volume_requested.connect(self._on_eject_volume_requested)
        table_view = getattr(tab, "table_view", None)
        if table_view is not None:
            table_view.fixed_widths_about_to_persist.connect(
                lambda prev_side, t=tab: self._on_tab_widths_about_to_persist(t, prev_side)
            )
            table_view.fixed_widths_persisted.connect(
                lambda _widths: self._on_tab_widths_persisted()
            )

    def flush_pending_column_widths(self) -> None:
        """Flush pending debounced column width saves across all tabs in this panel."""
        for tab in self.tabs:
            table_view = getattr(tab, "table_view", None)
            if table_view is not None and hasattr(table_view, "flush_pending_widths"):
                table_view.flush_pending_widths()

    def _on_tab_widths_about_to_persist(
        self, source_tab: FilePanelTab, prev_side: dict[str, int]
    ) -> None:
        """Freeze uncustomized sibling tabs before overwriting the side default widths."""
        for other in self.tabs:
            if other is source_tab:
                continue
            table_view = getattr(other, "table_view", None)
            if table_view is not None and hasattr(table_view, "freeze_fixed_widths"):
                table_view.freeze_fixed_widths(prev_side)

    def _on_tab_widths_persisted(self) -> None:
        """Schedule a debounced session save after a tab's fixed widths are persisted."""
        win = self.window()
        if hasattr(win, "schedule_session_save"):
            win.schedule_session_save()

    def _on_eject_volume_requested(self, path: str) -> None:
        win = self.window()
        if hasattr(win, "eject_path"):
            win.eject_path(path)
        elif hasattr(win, "cmd_Eject"):
            win.cmd_Eject()

    def refresh_sidebars(self) -> None:
        """Refresh any instantiated Finder sidebars in this panel's tabs."""
        for tab in self.tabs:
            if hasattr(tab, "refresh_sidebar"):
                tab.refresh_sidebar()

    def add_search_results_tab(self, filepaths: list[str], title: str = "Search Results") -> None:
        """Create a new tab and populate it with search results."""
        tab = FilePanelTab(f"search://{title}", self, side=self._side)
        self._connect_tab_signals(tab)

        # Ensure Path column is visible for search results
        from ..core.fs_model import COL_IDX
        path_col = COL_IDX.get("path")
        if path_col is not None and hasattr(tab.table_view, "setColumnHidden"):
            tab.table_view.setColumnHidden(path_col, False)

        tab_title = tr("Search Results") if title == "Search Results" else title
        icon = self._get_tab_icon(f"search://{title}", tab=tab)
        index = self._new_tab_index()
        self.tabs.insert(index, tab)
        self.tab_widget.insertTab(index, tab, icon, tab_title)
        idx = self.tab_widget.indexOf(tab)
        if idx >= 0:
            self.tab_widget.setTabToolTip(idx, safe_tr("%d files", len(filepaths)))
        self.tab_widget.setCurrentWidget(tab)
        self._update_tab_bar_visibility()
        tab.model.set_search_results(filepaths, search_name=title)
        self.update_mask_status()

    def _on_tab_status_changed(self, tab: FilePanelTab, msg: str) -> None:
        if tab == self.current_tab():
            self.status_label.setText(msg)
            self._sync_status_label_visibility()

    def _on_tab_load_error(self, tab: FilePanelTab, msg: str) -> None:
        if tab == self.current_tab():
            self._on_load_error(msg)

    def _on_tab_model_error(self, tab: FilePanelTab, error_msg: str) -> None:
        if tab == self.current_tab():
            self._on_model_error(error_msg)

    def _on_tab_loading_changed(self, tab: FilePanelTab, loading: bool) -> None:
        if tab == self.current_tab():
            if loading:
                self._loading_timer.start()
            else:
                self._loading_timer.stop()
                self.loading_bar.hide()
                if hasattr(tab, "model") and hasattr(tab.model, "current_path"):
                    self._update_drive_info(tab.model.current_path)
                if self._pending_path_submit_tab is tab and getattr(tab.model, "_nav_rollback", None) is None:
                    self._pending_path_submit_tab = None
                    if self.breadcrumb_bar.is_editing:
                        self.breadcrumb_bar.set_path(tab.model.current_path)
                        view = self.current_view()
                        if view is not None:
                            view.setFocus()

    def _on_model_error(self, error_msg: str) -> None:
        import logging
        from atbcmder.core.operation_log import write_log, LogCategory, LogStatus
        logger = logging.getLogger(__name__)
        logger.error("FilePanel Model Error: %s", error_msg)
        write_log(
            f"Model Error: {error_msg}",
            categories=[LogCategory.DIRECTORY_OPERATIONS],
            status=LogStatus.ERROR,
        )
        self.show_status_message(safe_tr("Error: %s", error_msg), timeout_ms=5000)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat("text/uri-list"):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat("text/uri-list"):
            try:
                modifiers = event.modifiers()
                if modifiers & Qt.KeyboardModifier.ControlModifier:   # Cmd on macOS → Move
                    event.setDropAction(Qt.DropAction.MoveAction)
                elif modifiers & Qt.KeyboardModifier.AltModifier:     # Option on macOS → Copy
                    event.setDropAction(Qt.DropAction.CopyAction)
            except TypeError:
                pass
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasFormat("text/uri-list"):
            urls = event.mimeData().urls()
            paths = [url.toLocalFile() for url in urls if url.isLocalFile()]
            if paths:
                action = event.dropAction()
                try:
                    modifiers = event.modifiers()
                    if modifiers & Qt.KeyboardModifier.ControlModifier:   # Cmd on macOS → Move
                        action = Qt.DropAction.MoveAction
                    elif modifiers & Qt.KeyboardModifier.AltModifier:     # Option on macOS → Copy
                        action = Qt.DropAction.CopyAction
                    else:
                        action = Qt.DropAction.CopyAction  # default
                except TypeError:
                    pass
                dest_dir = self.current_model().current_path if self.current_model() else ""
                self.drop_requested.emit(paths, dest_dir, action)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def close_tab(self, index: int, skip_confirm: bool = False) -> bool:
        if not (0 <= index < len(self.tabs)):
            return False
        if len(self.tabs) <= 1:
            return False  # Keep at least one tab
        tab = self.tabs[index]
        if not skip_confirm and getattr(tab, "lock_mode", "normal") != "normal":
            if self._cfg.get("tabs", "confirm_close_locked", default=True):
                title = self.tab_widget.tabText(index)
                res = QMessageBox.question(
                    self,
                    tr("Close Locked Tab"),
                    safe_tr("Tab '%s' is locked. Do you really want to close it?", title),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if res != QMessageBox.StandardButton.Yes:
                    return False
        tab = self.tabs.pop(index)
        navigation = getattr(self, "_navigation_row", None)
        if navigation and navigation.parentWidget() is tab:
            navigation.setParent(self)
        self.tab_widget.removeTab(index)
        if self.current_tab():
            self._attach_navigation_row(self.current_tab())
        if getattr(tab, "model", None):
            tab.model.shutdown()
        tab.deleteLater()
        self._update_tab_bar_visibility()
        return True

    def collect_state(self) -> PanelState:
        tabs_state = [tab.collect_tab_state() for tab in self.tabs]
        idx = self.tab_widget.currentIndex()
        if idx < 0:
            idx = 0
        return PanelState(tabs=tabs_state, active_tab=idx)

    def restore_state(self, state: PanelState) -> None:
        # Close extra tabs, keeping at least 1 to avoid destruction
        while len(self.tabs) > 1:
            self.close_tab(len(self.tabs) - 1, skip_confirm=True)

        if not state.tabs:
            return

        # First tab is already open, navigate it
        first_state = state.tabs[0]
        fv = getattr(first_state, "flat_view", False) or first_state.view_mode == "flat"
        if self.tabs:
            self.tabs[0].restore_tab_state(first_state, load_path=False)
            self.tabs[0].model.navigate_to(first_state.path, push_history=False, flat_view=fv)
        else:
            self.add_tab(first_state.path, tab_state=first_state)

        # Add remaining tabs in order without activating each one: activation
        # rebuilds the breadcrumb, queries disk usage, etc. for every tab.
        for tab_state in state.tabs[1:]:
            self.add_tab(tab_state.path, tab_state=tab_state, index=len(self.tabs), activate=False)

        # Activate the saved tab once (the last one when the index is invalid,
        # matching the old add-and-activate behaviour).
        active = state.active_tab if 0 <= state.active_tab < len(self.tabs) else len(self.tabs) - 1
        if self.tab_widget.currentIndex() == active:
            self._on_tab_changed(active)  # no currentChanged: sync the panel once by hand
        else:
            self.tab_widget.setCurrentIndex(active)

    def _on_tab_changed(self, index: int) -> None:
        self.flush_pending_column_widths()
        self._path_submit_token += 1
        self._pending_path_submit_tab = None
        tab = self.current_tab()
        shown = self.tab_widget.currentWidget()
        for other in self.tabs:  # hidden results tabs defer refreshes (issue #231)
            model = getattr(other, "model", None)
            if model is not None:
                model.set_results_visible(other is shown)
        if tab:
            tab.reset_to_base()  # DC nbPageChanged: tlsPathResets returns to LockPath
            self._attach_navigation_row(tab)
            if hasattr(self, "footer_summary"):
                self.footer_summary.set_model(tab.model)
            if ThemeManager.instance().get_theme() == "stylish":
                self._cursor_detail_controller.bind(tab)
            self.path_edit.setText(tab.model.current_path)
            self.breadcrumb_bar.set_path(tab.model.current_path)
            self.path_changed.emit(tab.model.current_path)
            self._update_drive_info(tab.model.current_path)
            tab.model._emit_selection_changed()
            self._sync_status_label_visibility()
            self.update_mask_status()
            if self.quick_search_overlay.mode == "filter":
                tab.model.set_filter(
                    self.quick_search_overlay.edit.text(),
                    self.quick_search_overlay.current_options(),
                )
            view = self.current_view()
            if view and hasattr(view, "_apply_column_widths"):
                view._apply_column_widths()
            window = self.window()
            if hasattr(window, "_update_view_actions_state"):
                window._update_view_actions_state()
            if hasattr(window, "active_panel") and window.active_panel == self:
                if view:
                    view.setFocus()
        self._schedule_card_repaint()

    def _on_tab_moved(self, from_idx: int, to_idx: int) -> None:
        """Keep self.tabs in sync when tabs are reordered in QTabBar."""
        if 0 <= from_idx < len(self.tabs) and 0 <= to_idx < len(self.tabs):
            tab = self.tabs.pop(from_idx)
            self.tabs.insert(to_idx, tab)
        self._schedule_card_repaint()
            
    def _on_tab_path_changed(self, path: str) -> None:
        sender = self.sender()
        if sender in self.tabs:
            idx = self.tabs.index(sender)
            self.tab_widget.setTabText(idx, self._get_tab_title(path, tab=sender))
            self.tab_widget.setTabIcon(idx, self._get_tab_icon(path, tab=sender))
            self.tab_widget.setTabToolTip(idx, self._get_tab_tooltip(path, sender))
            if sender == self.current_tab():
                self.path_edit.setText(path)
                preserve_edit = self._pending_path_submit_tab is sender
                self.breadcrumb_bar.set_path(path, preserve_edit_mode=preserve_edit)
                self.path_changed.emit(path)
                self._update_drive_info(path)

    def _on_path_edit_return_pressed(self) -> None:
        path = self.path_edit.text().strip()
        if path and self.current_model():
            self.current_model().navigate_to(path)
            view = self.current_view()
            if view:
                view.setFocus()

    def _on_breadcrumb_path_selected(self, path: str) -> None:
        if path and self.current_model():
            self.current_model().navigate_to(path)
            view = self.current_view()
            if view:
                view.setFocus()

    def _update_theme_style(self, theme: str | None = None) -> None:
        current_theme = theme or ThemeManager.instance().get_theme()
        # Always use MacBreadcrumbBar and MacStorageMeter across all themes
        self.path_edit.hide()
        self.breadcrumb_bar.show()
        self.drive_info_label.hide()
        if hasattr(self, "storage_meter") and self.storage_meter:
            self.storage_meter.show()

        # Refresh drive bar icons for theme color compatibility
        if hasattr(self, "new_tab_button"):
            self.new_tab_button.setIcon(get_symbol_icon("plus", size=24))
        if hasattr(self, "btn_edit_path"):
            self.btn_edit_path.setIcon(get_symbol_icon("edit_path", size=32))
        if hasattr(self, "btn_up"):
            self.btn_up.setIcon(get_symbol_icon("up", size=32))
            self.btn_home.setIcon(get_symbol_icon("home", size=32))
            self.btn_root.setIcon(get_symbol_icon("root", size=32))
            self.btn_hotlist.setIcon(get_symbol_icon("star", size=32))
            self.btn_history.setIcon(get_symbol_icon("history", size=32))
            self.btn_equal.setIcon(get_symbol_icon("equal", size=32))

        from .typography import row_height
        for tab in self.tabs:
            tab.table_view.verticalHeader().setDefaultSectionSize(row_height(tab.table_view.font()))
            tab.table_view.viewport().update()
        if current_theme == "stylish":
            for tab in self.tabs:
                tab.table_view.setItemDelegate(MacFileItemDelegate(tab.table_view))
        else:
            for tab in self.tabs:
                tab.table_view.setItemDelegate(RenameDelegate(tab.table_view))

        self._apply_header_layout(current_theme)
        if hasattr(self, "update_tab_titles"):
            self.update_tab_titles()
        if hasattr(self, "tab_bar") and self.tab_bar:
            self.tab_bar.update()

    def _on_entry_activated(self, entry: FileEntry) -> None:
        self.activated_file.emit(entry.path)

    def _on_load_error(self, msg: str) -> None:
        """Handle errors emitted when loading a directory (e.g., PermissionError).

        In the macOS App Sandbox, permission errors manifest as either
        ``[Errno 1] Operation not permitted`` or ``[Errno 13] Permission
        denied``.  When detected, we directly invoke the system
        ``NSOpenPanel`` so the user can grant access with a single click.
        The resulting security-scoped bookmark is persisted so subsequent
        launches do not require re-authorization.
        """
        from ..platform.macos_sandbox import is_sandboxed, get_bookmark_manager, is_dir_readable

        pending_submit_edit = (
            self._pending_path_submit_tab is self.current_tab()
            and self.breadcrumb_bar.is_editing
        )

        # Broad pattern match for sandbox permission errors.
        _PERMISSION_MARKERS = (
            "Errno 1",
            "Operation not permitted",
            "Permission denied",
            "Errno 13",
        )
        is_permission_error = any(m in msg for m in _PERMISSION_MARKERS)

        if is_sandboxed() and is_permission_error:
            model = self.current_model()
            if model:
                # The model rolls back to the previous directory on failure, so ask
                # for access to the directory that actually failed (issue #114).
                path = getattr(model, "last_failed_path", "") or model.current_path

                def _open_target(m) -> None:
                    if m.current_path == path:
                        m.refresh()
                    else:
                        m.navigate_to(path)

                # Fast-path: if the directory is already readable (e.g. stale
                # error or bookmark just activated), retry without showing a dialog.
                from ..platform.macos_sandbox import has_full_disk_access
                if is_dir_readable(path):
                    _open_target(model)
                    return

                # If both Full Disk Access and a Sandbox Bookmark already cover
                # this path yet reading still fails (e.g. root-owned POSIX 0700
                # directory like /var/root), the onboarding dialog has nothing
                # left to grant — fall through to status bar message and fallback.
                mgr = get_bookmark_manager()
                if not (has_full_disk_access() and mgr.has_access_to(path)):
                    from .permission_onboarding import PermissionOnboardingDialog
                    dlg = PermissionOnboardingDialog(self, target_path=path)

                    # Auto-refresh as soon as access is granted (the dialog auto-closes
                    # 400 ms later, but the refresh fires as soon as the signal is emitted).
                    def _on_access_granted(granted_path: str) -> None:
                        m = self.current_model()
                        if m and is_dir_readable(path):
                            _open_target(m)

                    dlg.access_granted.connect(_on_access_granted)
                    dlg.exec()

                    # Also refresh after dialog closes in case access became available
                    # via a path that did not emit access_granted (e.g. user granted FDA
                    # and restarted while the dialog was still open).
                    if is_dir_readable(path):
                        _open_target(model)
                        return

                    # User cancelled or did not grant access. If the model already
                    # rolled back to a readable directory, stay there.
                    if pending_submit_edit:
                        self._show_path_input_error(msg)
                        if model.current_path == path:
                            from ..core.config import _default_panel_path
                            fallback = _default_panel_path()
                            if fallback != path:
                                model.navigate_to(fallback, bypass_guard=True)
                        return
                    if model.current_path != path:
                        return
                    from ..core.config import _default_panel_path
                    fallback = _default_panel_path()
                    if fallback != path:
                        model.navigate_to(fallback, bypass_guard=True)
                    return

        # Non-sandbox error: show non-blocking status message on panel status bar
        err_msg = safe_tr("Error loading directory: %s", msg)
        self.show_status_message(err_msg, timeout_ms=5000)
        if pending_submit_edit:
            self._pending_path_submit_tab = None
            self.breadcrumb_bar.set_input_error(True, err_msg)
            return

        # Fallback panel path if the current path is a broken VFS URL and has no entries to display
        model = self.current_model()
        if model and not model.entries and not model.current_path.startswith("search://") and (model.current_path.startswith("vfs://") or not os.path.exists(model.current_path)):
            from ..core.config import _default_panel_path
            prev_history = getattr(model, "_nav_history", None)
            prev_path = prev_history.current if (prev_history and hasattr(prev_history, "current") and prev_history.current != model.current_path) else None
            fallback = prev_path or _default_panel_path()
            if model.current_path != fallback:
                model.navigate_to(fallback, push_history=False, bypass_guard=True)

    def _on_quick_search_triggered(self, text: str) -> None:
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_QuickSearch")
        mode = self._initial_quick_mode()
        if mode == "search":
            self._remember_background_filter()
        self.quick_search_overlay.show_for_mode(mode, text)

    def _initial_quick_mode(self) -> str:
        """Return the overlay mode quick search opens in ("filter" if only matches should show)."""
        return "filter" if self._cfg.get("quick_search", "filter_only", default=False) else "search"

    def _on_quick_search_text_changed_overlay(self, text: str) -> None:
        options = self.quick_search_overlay.current_options()
        if self.quick_search_overlay.mode == "filter":
            model = self.current_model()
            if model:
                model.set_filter(text, options)
            self._set_quick_status(tr("FILTER"), text)
        else:
            self._set_quick_status(tr("SEARCH"), text)
            self._find_first_quick_match(text)

    def _find_first_quick_match(self, text: str) -> None:
        if not text:
            return
        model = self.current_model()
        view = self.current_view()
        if not model or not view:
            return
        n_entries = model.rowCount()
        if n_entries == 0:
            return
        options = self.quick_search_overlay.current_options()
        rows_to_check = list(range(n_entries))
        self._execute_quick_match(model, view, text, options, rows_to_check)

    def _set_quick_status(self, mode: str, text: str) -> None:
        self.quick_status_label.setText(f"({mode}: {text})")
        self.quick_status_label.setVisible(bool(text))

    def _on_quick_search_mode_changed(self, mode: str) -> None:
        model = self.current_model()
        if mode == "search" and self.quick_search_overlay.isVisible() and model:
            model.set_filter("")
            self._background_filter = None
        text = self.quick_search_overlay.edit.text()
        self._on_quick_search_text_changed_overlay(text)

    def _on_quick_search_options_changed(self, _options: QuickSearchOptions) -> None:
        text = self.quick_search_overlay.edit.text()
        self._on_quick_search_text_changed_overlay(text)

    def _execute_quick_match(
        self,
        model: FileSystemModel,
        view: QAbstractItemView,
        text: str,
        options: QuickSearchOptions,
        rows_to_check: list[int],
    ) -> None:
        for row in rows_to_check:
            entry = model.entry_at(row)
            if not entry or not item_type_matches(entry.is_dir, options.items):
                continue
            if matches_name(entry.name, text, options):
                idx = model.index(row, 0)
                # Drive the selection model directly with Current|NoUpdate so
                # the visual cursor moves without emitting selectionChanged.
                # selectionChanged can trigger connected slots that call
                # setFocus() on the view, stealing focus from the overlay.
                # view.setCurrentIndex() is intentionally NOT called here because
                # it calls viewport().setFocus() internally.
                selection_model = view.selectionModel()
                if selection_model:
                    selection_model.setCurrentIndex(
                        idx,
                        QItemSelectionModel.SelectionFlag.Current
                        | QItemSelectionModel.SelectionFlag.NoUpdate,
                    )
                model.set_active_row(row)
                view.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)
                view.viewport().update()
                return

    def _find_next_quick_match(self, text: str, direction: int) -> None:
        if not text:
            return
            
        model = self.current_model()
        view = self.current_view()
        if not model or not view:
            return
            
        start_row = view.currentIndex().row()
        if start_row < 0:
            start_row = 0
            
        n_entries = model.rowCount()
        if n_entries == 0:
            return
            
        if direction == 1:
            rows_to_check = list(range(start_row, n_entries)) + list(range(0, start_row))
        else:
            rows_to_check = list(range(start_row - 1, -1, -1)) + list(range(n_entries - 1, start_row - 1, -1))

        options = self.quick_search_overlay.current_options()
        self._execute_quick_match(model, view, text, options, rows_to_check)

    def _on_quick_search_navigate(self, direction: int) -> None:
        text = self.quick_search_overlay.edit.text()
        if not text:
            return
        model = self.current_model()
        view = self.current_view()
        if not model or not view:
            return
            
        start_row = view.currentIndex().row()
        if start_row < 0:
            start_row = 0
        n_entries = model.rowCount()
        if n_entries == 0:
            return
            
        if direction == 2:
            rows_to_check = list(range(n_entries))
        elif direction == -2:
            rows_to_check = list(range(n_entries - 1, -1, -1))
        elif direction == 1:
            rows_to_check = list(range(start_row + 1, n_entries)) + list(range(0, start_row + 1))
        else:
            rows_to_check = list(range(start_row - 1, -1, -1)) + list(range(n_entries - 1, start_row - 1, -1))

        options = self.quick_search_overlay.current_options()
        self._execute_quick_match(model, view, text, options, rows_to_check)

    def _accept_quick_search(self) -> None:
        view = self.current_view()
        if view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = self.current_model().entry_at(row)
                if entry:
                    view.activated_entry.emit(entry)
        self._cancel_quick_search()

    def _widget_in_quick_search(self, widget: QWidget | None) -> bool:
        if widget is None:
            return False
        overlay = self.quick_search_overlay
        return widget is overlay or overlay.isAncestorOf(widget)

    def _window_focus_widget(self) -> QWidget | None:
        win = self.window()
        return win.focusWidget() if win is not None else None

    def _hide_quick_search_overlay(self, *, restore_focus: bool) -> None:
        # Move focus to the panel view *before* hiding the overlay so Qt never
        # leaves MainWindow.focusWidget() pointing at a hidden QLineEdit and
        # falls through to the next widget in the focus chain (DriveComboBox /
        # header buttons) when the window reactivates.
        self.quick_search_overlay.focus_timer.stop()
        if restore_focus:
            view = self.current_view()
            if view is not None:
                view.setFocus()
        self.quick_search_overlay.hide()

    def _cancel_quick_search(self, restore_focus: bool = True) -> None:
        model = self.current_model()
        background_filter = self._background_filter
        if model and background_filter and self.quick_search_overlay.mode == "search":
            model.set_filter(background_filter[0], background_filter[1])
        elif model:
            model.set_filter("")
        self.quick_search_overlay.edit.clear()
        self._hide_quick_search_overlay(restore_focus=restore_focus)
        if background_filter and self.quick_search_overlay.mode == "search":
            self._set_quick_status("FILTER", background_filter[0])
        else:
            self.quick_status_label.hide()
        self._background_filter = None

    def clear_quick_filter(self) -> None:
        """Drop the quick filter and close quick search (issue #254).

        Used on directory change and manual refresh. Unlike
        ``_cancel_quick_search`` it never restores a background filter, and it
        only moves focus back to the view when the overlay had it.
        """
        overlay = self.quick_search_overlay
        focus = QApplication.focusWidget()
        win_focus = self._window_focus_widget()
        had_focus = self._widget_in_quick_search(focus) or self._widget_in_quick_search(win_focus)
        self._background_filter = None
        model = self.current_model()
        if model is not None and getattr(model, "_filter_text", ""):
            model.set_filter("")
        overlay.focus_timer.stop()
        overlay.timer.stop()
        overlay.edit.blockSignals(True)
        try:
            overlay.edit.clear()
        finally:
            overlay.edit.blockSignals(False)
        self._hide_quick_search_overlay(restore_focus=had_focus)
        self.quick_status_label.hide()

    def _on_tab_directory_entered(self, tab: FilePanelTab) -> None:
        if tab is self.current_tab():
            self.clear_quick_filter()

    def _leave_quick_search(self) -> None:
        self.quick_search_overlay.focus_timer.stop()
        text = self.quick_search_overlay.edit.text()
        if self.quick_search_overlay.mode == "filter" and text:
            if self._cfg.get("quick_filter", "auto_hide", default=True):
                self.quick_search_overlay.hide()
        else:
            self._cancel_quick_search(restore_focus=False)
        self.switch_panel_requested.emit()

    def _on_quick_search_focus_lost(self) -> None:
        if not self.quick_search_overlay.isVisible():
            return
        focus = QApplication.focusWidget()
        if self._widget_in_quick_search(focus):
            return
        win_focus = self._window_focus_widget()
        restore_view_focus = win_focus is None or self._widget_in_quick_search(win_focus)
        text = self.quick_search_overlay.edit.text()
        if self.quick_search_overlay.mode == "filter" and text:
            if self._cfg.get("quick_filter", "auto_hide", default=True):
                self._hide_quick_search_overlay(restore_focus=restore_view_focus)
            return
        self._cancel_quick_search(restore_focus=restore_view_focus)

    def show_quick_search(self) -> None:
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_QuickSearch")
        mode = self._initial_quick_mode()
        if mode == "search":
            self._remember_background_filter()
        self.quick_search_overlay.show_for_mode(mode)

    def show_quick_filter(self) -> None:
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_QuickFilter")
        self.quick_search_overlay.show_for_mode("filter")

    def set_file_mask(self, mask: str) -> None:
        """Show only files matching *mask* in the current tab ("" = all files)."""
        model = self.current_model()
        if model is not None and hasattr(model, "set_file_mask"):
            model.set_file_mask(mask)
        self.update_mask_status()

    def show_all_files(self) -> None:
        """Drop the custom file mask and any quick filter on the current tab."""
        model = self.current_model()
        if model is not None and hasattr(model, "set_file_mask"):
            model.set_file_mask("")
        if self.quick_search_overlay.isVisible() or getattr(model, "_filter_text", ""):
            self._background_filter = None
            self._cancel_quick_search()
        self.update_mask_status()

    def update_mask_status(self) -> None:
        """Refresh the "Mask: ..." indicator for the current tab."""
        model = self.current_model()
        mask = getattr(model, "file_mask", "") if model is not None else ""
        if mask:
            self.mask_status_label.setText(safe_tr("Mask: %s", mask))
            self.mask_status_label.setToolTip(
                tr("Only files matching this mask are shown. Use Show > Show All Files to see everything.")
            )
        self.mask_status_label.setVisible(bool(mask))

    def toggle_quick_filter(self) -> None:
        if self.quick_search_overlay.isVisible():
            self._cancel_quick_search()
        else:
            self.show_quick_filter()

    def _remember_background_filter(self) -> None:
        model = self.current_model()
        if model and model._filter_text and not self.quick_search_overlay.isVisible():
            options = model._filter_options or QuickSearchOptions.from_config(self._cfg)
            self._background_filter = (model._filter_text, options)
        else:
            self._background_filter = None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.tab_widget:
            etype = event.type()
            if etype in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
                self._position_new_tab_button()
                self._schedule_card_repaint()
            elif etype == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                tb_geom = self.tab_bar.geometry()
                if tb_geom.top() <= pos.y() <= tb_geom.bottom() + 4:
                    self.activate()
                    path = (self.current_model().current_path if self.current_model() else "") or getattr(self.current_tab(), "initial_path", "")
                    self.add_tab(path)
                    return True
            elif etype == QEvent.Type.MouseButtonPress:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                tb_geom = self.tab_bar.geometry()
                if tb_geom.top() <= pos.y() <= tb_geom.bottom() + 4:
                    if Config().get("tabs", "activate_panel_on_click", default=True):
                        self.activate()
            elif etype == QEvent.Type.ContextMenu:
                pos = event.pos() if hasattr(event, "pos") else QPoint(0, 0)
                tb_geom = self.tab_bar.geometry()
                if pos.x() < 0 or (tb_geom.top() <= pos.y() <= tb_geom.bottom() + 4):
                    menu_pos = self.tab_bar.mapFromParent(pos) if pos.x() >= 0 else QPoint(0, 0)
                    self._show_tab_bar_context_menu(menu_pos)
                    return True
        return super().eventFilter(watched, event)

    def focusInEvent(self, event: QEvent) -> None:
        super().focusInEvent(event)
        self.focused.emit(self)

    def focusOutEvent(self, event: QEvent) -> None:
        super().focusOutEvent(event)
        self.path_edit.setObjectName("PanelPathEdit")

    def set_brief_view(self, enabled: bool) -> None:
        tab = self.current_tab()
        if tab:
            tab.set_view_mode("brief" if enabled else "columns")

    def set_thumbnail_view(self, enabled: bool) -> None:
        """Toggle thumbnail (icon grid) view mode for active tab."""
        tab = self.current_tab()
        if tab:
            tab.set_view_mode("thumbnail" if enabled else "columns")

    def set_flat_view(self, enabled: bool) -> None:
        """Toggle flat view mode for active tab."""
        tab = self.current_tab()
        if tab:
            tab.set_flat_view(enabled)

    def toggle_quick_view(self) -> None:
        """Toggle quick file preview mode: show selected file info in status bar."""
        model = self.current_model()
        if not model:
            return
        entries = model.selected_entries()
        if entries:
            e = entries[0]
            info = f"📋 {e.name}  |  {e.size_str}  |  {e.mtime_str}  |  {e.perm_str}"
            if hasattr(self, 'quick_view_active') and self.quick_view_active:
                self.quick_view_active = False
                model.status_changed.emit("")
            else:
                self.quick_view_active = True
                model.status_changed.emit(info)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        cmd = HotkeyManager().resolve_key("FilePanel", event)
        if cmd:
            window = self.window()
            if hasattr(window, "execute_command"):
                window.execute_command(cmd, event)
                event.accept()
                return

        if event.key() == Qt.Key.Key_Tab and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            count = self.tab_widget.count()
            if count > 1:
                current = self.tab_widget.currentIndex()
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    new_idx = (current - 1 + count) % count
                else:
                    new_idx = (current + 1) % count
                self.tab_widget.setCurrentIndex(new_idx)
                event.accept()
                return
        super().keyPressEvent(event)
