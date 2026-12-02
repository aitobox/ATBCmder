from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QGroupBox, QHBoxLayout, QLabel, 
    QSlider, QCheckBox, QTreeWidget, QTreeWidgetItem, QAbstractItemView,
    QLineEdit, QRadioButton, QPushButton, QComboBox, QDialog,
    QListWidget, QListWidgetItem, QToolButton, QCompleter, QDialogButtonBox,
    QFormLayout, QSplitter
)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon
from pathlib import Path

from ...core.config import Config
from ...core.toolbar_manager import ToolbarManager, ToolbarItem
from ...core.commands import get_registry
from ..utils import get_action_icon, legacy_icon
from ...core.i18n import tr
from atbcmder.core.theme_metrics import insets, space
from ..main_window_support import _safe_delete_later

class IconPickerDialog(QDialog):
    """Dialog to select an icon from resources/icons.

    Features a search/filter bar, a fixed-size icon grid (uniform rows),
    and a preview panel showing the selected icon enlarged with its name.
    """

    # Cell size = icon + padding; keep this constant so every row has the
    # same number of cells regardless of label length.
    _ICON_SIZE = 48
    _CELL_SIZE = 80  # width & height of each grid cell

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Select Icon"))
        self.resize(960, 620)
        self.setMinimumSize(720, 480)

        self.selected_icon_name: str | None = None
        self._all_icons: list[tuple[str, QIcon]] = []  # (stem, icon)

        # ── Root layout ──────────────────────────────────────────────────
        root = QVBoxLayout(self)
        root.setSpacing(space("md"))
        root.setContentsMargins(*insets("lg"))

        # ── Search bar ───────────────────────────────────────────────────
        search_row = QHBoxLayout()
        self._search_label = QLabel(tr("Search:"))
        search_row.addWidget(self._search_label)
        self._search = QLineEdit()
        self._search.setPlaceholderText(tr("Filter icons by name…"))
        self._search.setClearButtonEnabled(True)
        search_row.addWidget(self._search)
        root.addLayout(search_row)

        # ── Content: grid + preview side-by-side ─────────────────────────
        content = QHBoxLayout()
        content.setSpacing(space("lg"))

        # Grid list
        self.list_widget = QListWidget()
        self.list_widget.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_widget.setIconSize(QSize(self._ICON_SIZE, self._ICON_SIZE))
        self.list_widget.setGridSize(QSize(self._CELL_SIZE, self._CELL_SIZE))
        self.list_widget.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_widget.setMovement(QListWidget.Movement.Static)
        self.list_widget.setUniformItemSizes(True)  # key: uniform grid
        self.list_widget.setSpacing(0)
        self.list_widget.setWrapping(True)
        content.addWidget(self.list_widget, stretch=1)

        # Preview panel (fixed width on the right)
        preview_panel = QWidget()
        preview_panel.setFixedWidth(160)
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        preview_layout.setSpacing(space("md"))

        self._preview_title = QLabel(tr("Preview"))
        self._preview_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        preview_layout.addWidget(self._preview_title)

        self._preview_btn = QToolButton()
        self._preview_btn.setIconSize(QSize(96, 96))
        self._preview_btn.setEnabled(False)
        self._preview_btn.setFixedSize(QSize(112, 112))
        self._preview_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        preview_layout.addWidget(self._preview_btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        self._preview_label = QLabel("")
        self._preview_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self._preview_label.setWordWrap(True)
        preview_layout.addWidget(self._preview_label)
        preview_layout.addStretch()

        content.addWidget(preview_panel)
        root.addLayout(content, stretch=1)

        # ── Buttons ───────────────────────────────────────────────────────
        self.btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.btns.accepted.connect(self.accept)
        self.btns.rejected.connect(self.reject)
        root.addWidget(self.btns)

        # ── Load & wire ───────────────────────────────────────────────────
        self._load_icons()
        self._filter_icons("")

        self._search.textChanged.connect(self._filter_icons)
        self.list_widget.itemDoubleClicked.connect(self.accept)
        self.list_widget.currentItemChanged.connect(self._on_selection_changed)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Select Icon"))
        self._search_label.setText(tr("Search:"))
        self._search.setPlaceholderText(tr("Filter icons by name…"))
        self._preview_title.setText(tr("Preview"))

    def _load_icons(self) -> None:
        """Pre-load all icons from resources/icons and lucide/ into memory."""
        icons_dir = Path(__file__).parent.parent.parent / "resources" / "icons"
        if not icons_dir.exists():
            return

        seen = set()
        lucide_dir = icons_dir / "lucide"
        if lucide_dir.exists():
            for path in sorted(lucide_dir.glob("*.svg")):
                name = path.stem
                if name not in seen:
                    seen.add(name)
                    self._all_icons.append((name, get_action_icon(None, name)))

        for path in sorted(icons_dir.glob("*.png")):
            name = path.stem
            if name not in seen:
                seen.add(name)
                self._all_icons.append((name, legacy_icon(name) or QIcon(str(path))))

    def _filter_icons(self, query: str) -> None:
        """Repopulate the grid with icons whose name contains *query*."""
        self.list_widget.clear()
        q = query.lower().strip()
        for stem, icon in self._all_icons:
            if q and q not in stem.lower():
                continue
            list_item = QListWidgetItem(icon, stem)
            list_item.setData(Qt.ItemDataRole.UserRole, stem)
            list_item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            self.list_widget.addItem(list_item)

    def _on_selection_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        """Update the preview panel when the selected icon changes."""
        if current is None:
            self._preview_btn.setIcon(QIcon())
            self._preview_label.setText("")
            return
        self._preview_btn.setIcon(current.icon())
        self._preview_label.setText(current.data(Qt.ItemDataRole.UserRole))

    def accept(self) -> None:
        selected = self.list_widget.selectedItems()
        if selected:
            self.selected_icon_name = selected[0].data(Qt.ItemDataRole.UserRole)
        super().accept()

class ToolbarEditorBase(QWidget):
    """Base class for configuring toolbar appearance and behavior."""
    page_title: str = "Toolbar"
    toolbar_name: str = "main"
    config_section: str = "toolbar"

    def __init__(self, parent: QWidget | None = None, toolbar_mgr: ToolbarManager | None = None) -> None:
        """Initialize the Toolbar options page."""
        super().__init__(parent)
        self.cfg = Config()
        
        layout = QVBoxLayout(self)
        
        # Appearance Group
        self.app_group = QGroupBox(tr("Appearance"))
        app_layout = QVBoxLayout(self.app_group)
        
        default_bar = 24 if self.config_section == "middle_toolbar" else 42
        default_icon = 24 if self.config_section == "middle_toolbar" else 34
        if self.config_section == "toolbar":
            from ...core.toolbar_appearance import resolve_toolbar_metrics
            metrics = resolve_toolbar_metrics({"toolbar": self.cfg.get("toolbar"), "ui": self.cfg.get("ui")}, self.cfg.get("ui", "theme"))
            default_bar, default_icon = metrics.bar_size, metrics.icon_size
        self._size_dirty = False
        sliders_layout = QHBoxLayout()
        self.bar_label = QLabel(tr("Bar size:"))
        sliders_layout.addWidget(self.bar_label)
        self.bar_slider = QSlider(Qt.Orientation.Horizontal)
        self.bar_slider.setRange(16, 64)
        self.bar_slider.setValue(default_bar if self.config_section == "toolbar" else self.cfg.get(self.config_section, "bar_size", default=default_bar))
        sliders_layout.addWidget(self.bar_slider)
        
        self.icon_label = QLabel(tr("Icon size:"))
        sliders_layout.addWidget(self.icon_label)
        self.icon_slider = QSlider(Qt.Orientation.Horizontal)
        self.icon_slider.setRange(16, 64)
        self.icon_slider.setValue(default_icon if self.config_section == "toolbar" else self.cfg.get(self.config_section, "icon_size", default=default_icon))
        self.bar_slider.valueChanged.connect(self._mark_size_dirty)
        self.icon_slider.valueChanged.connect(self._mark_size_dirty)
        sliders_layout.addWidget(self.icon_slider)
        
        app_layout.addLayout(sliders_layout)
        
        checks_layout = QHBoxLayout()
        self.checks_layout = checks_layout
        self.flat_check = QCheckBox(tr("Flat buttons"))
        self.flat_check.setChecked(self.cfg.get(self.config_section, "flat_buttons", default=True))
        
        self.captions_check = QCheckBox(tr("Show captions"))
        self.captions_check.setChecked(self.cfg.get(self.config_section, "show_captions", default=False))
        
        checks_layout.addWidget(self.flat_check)
        checks_layout.addWidget(self.captions_check)
        checks_layout.addStretch()
        
        app_layout.addLayout(checks_layout)
        layout.addWidget(self.app_group)
        
        # --- Tree + buttons in a splitter so it stretches with dialog ---
        splitter = QSplitter(Qt.Orientation.Vertical)
        
        tree_container = QWidget()
        tree_layout = QHBoxLayout(tree_container)
        tree_layout.setContentsMargins(0, 0, 0, 0)
        
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(False)
        self.tree.setHeaderLabels([tr("Command Label"), tr("Command Name"), tr("Tooltip")])
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumHeight(200)
        tree_layout.addWidget(self.tree)

        buttons_layout = QVBoxLayout()
        buttons_layout.setSpacing(space("xs"))
        self.btn_add = QPushButton(tr("Add"))
        self.btn_remove = QPushButton(tr("Remove"))
        self.btn_move_up = QPushButton(tr("Move Up"))
        self.btn_move_down = QPushButton(tr("Move Down"))
        for btn in (self.btn_add, self.btn_remove, self.btn_move_up, self.btn_move_down):
            btn.setMinimumWidth(80)
            buttons_layout.addWidget(btn)
        buttons_layout.addStretch()
        tree_layout.addLayout(buttons_layout)

        splitter.addWidget(tree_container)
        splitter.setMinimumHeight(220)
        layout.addWidget(splitter, stretch=1)
        
        # --- Properties Form (QFormLayout for aligned labels) ---
        self.form_group = QGroupBox(tr("Properties"))
        form_layout = QFormLayout(self.form_group)
        form_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form_layout.setContentsMargins(*insets("lg"))
        form_layout.setSpacing(space("md"))
        self.form_group.setEnabled(False)
        
        # Type radio buttons
        type_widget = QWidget()
        type_layout = QHBoxLayout(type_widget)
        type_layout.setContentsMargins(0, 0, 0, 0)
        self.rb_sep = QRadioButton(tr("Separator"))
        self.rb_int = QRadioButton(tr("Internal command"))
        self.rb_ext = QRadioButton(tr("External command"))
        self.rb_menu = QRadioButton(tr("Menu"))
        for rb in (self.rb_sep, self.rb_int, self.rb_ext, self.rb_menu):
            type_layout.addWidget(rb)
        self.rb_menu.hide()
        type_layout.addStretch()
        self._type_label = QLabel(tr("Type:"))
        form_layout.addRow(self._type_label, type_widget)
        
        # Command ID fields
        self.command_id_widget = QWidget()
        cmd_id_layout = QHBoxLayout(self.command_id_widget)
        cmd_id_layout.setContentsMargins(0, 0, 0, 0)
        
        self.command_id_int = QComboBox()
        self.command_id_int.setObjectName("command_id_int")
        self.command_id_int.setEditable(True)
        self.command_id_int.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        reg = get_registry()
        cmds = reg.list_implemented()
        self.command_id_int.addItems(cmds)
        completer = QCompleter(cmds, self.command_id_int)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.command_id_int.setCompleter(completer)
        cmd_id_layout.addWidget(self.command_id_int)
        
        self.command_id_ext = QLineEdit()
        self.command_id_ext.setObjectName("command_id_ext")
        cmd_id_layout.addWidget(self.command_id_ext)
        self._cmd_label = QLabel(tr("Command:"))
        form_layout.addRow(self._cmd_label, self.command_id_widget)
        
        # Command Args
        self.command_args_edit = QLineEdit()
        self.command_args_edit.setObjectName("command_args_edit")
        self._args_label = QLabel(tr("Args:"))
        form_layout.addRow(self._args_label, self.command_args_edit)
        
        # Icon
        self.icon_name_widget = QWidget()
        icon_layout = QHBoxLayout(self.icon_name_widget)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        self.icon_preview = QToolButton()
        self.icon_preview.setIconSize(QSize(24, 24))
        self.icon_preview.setEnabled(False)
        icon_layout.addWidget(self.icon_preview)
        self.icon_name_edit = QLineEdit()
        self.icon_name_edit.setObjectName("icon_name_edit")
        icon_layout.addWidget(self.icon_name_edit)
        self.btn_choose = QPushButton(tr("Choose..."))
        self.icon_choose_btn = self.btn_choose
        self.icon_choose_btn.setMinimumWidth(80)
        icon_layout.addWidget(self.icon_choose_btn)
        self._icon_label = QLabel(tr("Icon:"))
        form_layout.addRow(self._icon_label, self.icon_name_widget)
        
        # Label Override
        self.label_edit = QLineEdit()
        self.label_edit.setObjectName("label_edit")
        self._label_label = QLabel(tr("Label:"))
        form_layout.addRow(self._label_label, self.label_edit)
        
        # Tooltip
        self.tooltip_edit = QLineEdit()
        self.tooltip_edit.setObjectName("tooltip_edit")
        self._tooltip_label = QLabel(tr("Tooltip:"))
        form_layout.addRow(self._tooltip_label, self.tooltip_edit)
        
        layout.addWidget(self.form_group)
        self._update_form_visibility("separator")

        self.toolbar_mgr = toolbar_mgr or ToolbarManager.instance()
        self._load_tree()
        
        # Connections
        self.tree.currentItemChanged.connect(self._on_selection_changed)
        
        self.rb_sep.toggled.connect(self._on_type_changed)
        self.rb_int.toggled.connect(self._on_type_changed)
        self.rb_ext.toggled.connect(self._on_type_changed)
        self.rb_menu.toggled.connect(self._on_type_changed)
        
        self.command_id_int.currentTextChanged.connect(self._on_field_edited)
        self.command_id_ext.textEdited.connect(self._on_field_edited)
        self.command_args_edit.textEdited.connect(self._on_field_edited)
        self.icon_name_edit.textEdited.connect(self._on_field_edited)
        self.label_edit.textEdited.connect(self._on_field_edited)
        self.tooltip_edit.textEdited.connect(self._on_field_edited)
        
        self.btn_add.clicked.connect(self._on_add_clicked)
        self.btn_remove.clicked.connect(self._on_remove_clicked)
        self.btn_move_up.clicked.connect(self._on_move_up_clicked)
        self.btn_move_down.clicked.connect(self._on_move_down_clicked)
        
        self.icon_choose_btn.clicked.connect(self._on_choose_icon_clicked)
        
        self._block_form_signals = False

    def _on_choose_icon_clicked(self) -> None:
        dialog = IconPickerDialog(self)
        try:
            icon_name = dialog.selected_icon_name if dialog.exec() else ""
        finally:
            _safe_delete_later(dialog)
        if icon_name:
            self.icon_name_edit.setText(icon_name)
            self._on_field_edited()

    def _load_tree(self) -> None:
        tb = self.toolbar_mgr.get_toolbar(self.toolbar_name)
        if not tb: return
        for item in tb.items:
            self._add_tree_node(self.tree, item)
        # Set sensible initial column widths after content is loaded
        self.tree.setColumnWidth(0, 220)  # Command Label
        self.tree.setColumnWidth(1, 220)  # Command Name
        self.tree.header().setStretchLastSection(True)  # Tooltip stretches

    def _update_item_text(self, node: QTreeWidgetItem, item: ToolbarItem) -> None:
        if item.item_type == "separator":
            label = tr("--- Separator ---")
            node.setText(0, label)
            node.setIcon(0, get_action_icon(None, None))
            node.setText(1, "")
            node.setText(2, "")
            return

        tooltip = item.tooltip
        if not tooltip and item.command_id:
            reg = get_registry()
            cmd_info = reg.get_info(item.command_id)
            if cmd_info and cmd_info.description:
                tooltip = tr(cmd_info.description)  # i18n: dynamic

        label = item.label_override or tooltip or item.command_id or item.item_type
            
        node.setText(0, label)
        node.setIcon(0, get_action_icon(item.command_id, item.icon_name))
        node.setText(1, item.command_id or "")
        node.setText(2, tooltip or "")
            
    def _add_tree_node(self, parent: QTreeWidget | QTreeWidgetItem, item: ToolbarItem) -> None:
        node = QTreeWidgetItem()
        self._update_item_text(node, item)
        node.setData(0, Qt.ItemDataRole.UserRole, item)
        if hasattr(parent, 'addTopLevelItem'):
            parent.addTopLevelItem(node)
        else:
            parent.addChild(node)
        for child in item.children:
            self._add_tree_node(node, child)

    def _on_selection_changed(self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None) -> None:
        if not current: 
            self.form_group.setEnabled(False)
            return
            
        self.form_group.setEnabled(True)
        item: ToolbarItem = current.data(0, Qt.ItemDataRole.UserRole)
        
        self._block_form_signals = True
        
        default_tooltip = ""
        if not item.tooltip and item.command_id:
            reg = get_registry()
            cmd_info = reg.get_info(item.command_id)
            if cmd_info and cmd_info.description:
                default_tooltip = tr(cmd_info.description)  # i18n: dynamic
                
        self.tooltip_edit.setPlaceholderText(default_tooltip)
        self.tooltip_edit.setText(item.tooltip or "")
        self.label_edit.setText(item.label_override or "")
        self.icon_name_edit.setText(item.icon_name or "")
        self.icon_preview.setIcon(get_action_icon(item.command_id, item.icon_name))
        self.command_args_edit.setText(item.command_args or "")
        
        self.rb_sep.blockSignals(True)
        self.rb_int.blockSignals(True)
        self.rb_ext.blockSignals(True)
        self.rb_menu.blockSignals(True)

        if item.item_type == "separator":
            self.rb_sep.setChecked(True)
            self.command_id_int.setCurrentText("")
            self.command_id_ext.setText("")
        elif item.item_type == "button":
            self.rb_int.setChecked(True)
            self.command_id_int.setCurrentText(item.command_id or "")
            self.command_id_ext.setText("")
        elif item.item_type == "external":
            self.rb_ext.setChecked(True)
            self.command_id_int.setCurrentText("")
            self.command_id_ext.setText(item.command_id or "")
        elif item.item_type == "menu":
            self.rb_menu.setChecked(True)
            self.command_id_int.setCurrentText("")
            self.command_id_ext.setText("")

        self.rb_sep.blockSignals(False)
        self.rb_int.blockSignals(False)
        self.rb_ext.blockSignals(False)
        self.rb_menu.blockSignals(False)
        
        self._update_form_visibility(item.item_type)
        
        self._block_form_signals = False

    def _update_form_visibility(self, item_type: str) -> None:
        is_sep = (item_type == "separator")
        is_int = (item_type == "button")
        is_ext = (item_type == "external")
        
        # Show/hide individual rows using QFormLayout row indexing.
        # Row order: Type(0), Command(1), Args(2), Icon(3), Label(4), Tooltip(5)
        form = self.form_group.layout()
        
        # Command row
        form.setRowVisible(1, is_int or is_ext)
        self.command_id_int.setVisible(is_int)
        self.command_id_ext.setVisible(is_ext)
        
        # Args row (only for external)
        form.setRowVisible(2, is_ext)
        
        # Icon / Label / Tooltip rows — hide for separators
        for row_idx in (3, 4, 5):
            form.setRowVisible(row_idx, not is_sep)

    def _on_type_changed(self, checked: bool) -> None:
        if not checked or self._block_form_signals: return
        current = self.tree.currentItem()
        if not current: return
        item: ToolbarItem = current.data(0, Qt.ItemDataRole.UserRole)
        
        if self.rb_sep.isChecked():
            item.item_type = "separator"
            item.command_id = None
            item.args = None
        elif self.rb_int.isChecked():
            item.item_type = "button"
            item.command_id = self.command_id_int.currentText() or None
            item.args = None
        elif self.rb_ext.isChecked():
            item.item_type = "external"
            item.command_id = self.command_id_ext.text() or None
            item.args = self.command_args_edit.text() or None
        elif self.rb_menu.isChecked():
            item.item_type = "menu"
            item.command_id = None
            item.args = None
            
        self._update_form_visibility(item.item_type)
        self._update_item_text(current, item)
        
    def _on_field_edited(self, text: str = "") -> None:
        if self._block_form_signals: return
        current = self.tree.currentItem()
        if not current: return
        item: ToolbarItem = current.data(0, Qt.ItemDataRole.UserRole)
        
        item.tooltip = self.tooltip_edit.text() or None
        item.label_override = self.label_edit.text() or None
        item.icon_name = self.icon_name_edit.text() or None
        item.command_args = self.command_args_edit.text() or ""
        
        if item.item_type == "button":
            item.command_id = self.command_id_int.currentText() or None
        elif item.item_type == "external":
            item.command_id = self.command_id_ext.text() or None
        else:
            item.command_id = None
            
        default_tooltip = ""
        if not item.tooltip and item.command_id:
            reg = get_registry()
            cmd_info = reg.get_info(item.command_id)
            if cmd_info and cmd_info.description:
                default_tooltip = tr(cmd_info.description)  # i18n: dynamic
        self.tooltip_edit.setPlaceholderText(default_tooltip)
            
        self.icon_preview.setIcon(get_action_icon(item.command_id, item.icon_name))
        
        self._update_item_text(current, item)
        
    def _on_add_clicked(self) -> None:
        new_item = ToolbarItem(item_type="button", command_id="cm_About")
        node = QTreeWidgetItem()
        self._update_item_text(node, new_item)
        node.setData(0, Qt.ItemDataRole.UserRole, new_item)
        
        current = self.tree.currentItem()
        if current:
            parent = current.parent()
            if parent:
                parent.insertChild(parent.indexOfChild(current) + 1, node)
            else:
                self.tree.insertTopLevelItem(self.tree.indexOfTopLevelItem(current) + 1, node)
        else:
            self.tree.addTopLevelItem(node)
            
        self.tree.setCurrentItem(node)
        
    def _on_remove_clicked(self) -> None:
        current = self.tree.currentItem()
        if not current: return
        parent = current.parent()
        if parent:
            parent.removeChild(current)
        else:
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(current))
            
    def _on_move_up_clicked(self) -> None:
        current = self.tree.currentItem()
        if not current: return
        parent = current.parent()
        if parent:
            idx = parent.indexOfChild(current)
            if idx > 0:
                node = parent.takeChild(idx)
                parent.insertChild(idx - 1, node)
                self.tree.setCurrentItem(node)
        else:
            idx = self.tree.indexOfTopLevelItem(current)
            if idx > 0:
                node = self.tree.takeTopLevelItem(idx)
                self.tree.insertTopLevelItem(idx - 1, node)
                self.tree.setCurrentItem(node)
                
    def _on_move_down_clicked(self) -> None:
        current = self.tree.currentItem()
        if not current: return
        parent = current.parent()
        if parent:
            idx = parent.indexOfChild(current)
            if idx < parent.childCount() - 1:
                node = parent.takeChild(idx)
                parent.insertChild(idx + 1, node)
                self.tree.setCurrentItem(node)
        else:
            idx = self.tree.indexOfTopLevelItem(current)
            if idx < self.tree.topLevelItemCount() - 1:
                node = self.tree.takeTopLevelItem(idx)
                self.tree.insertTopLevelItem(idx + 1, node)
                self.tree.setCurrentItem(node)

    def _extract_tree_node(self, node: QTreeWidgetItem) -> ToolbarItem:
        item: ToolbarItem = node.data(0, Qt.ItemDataRole.UserRole)
        item.children = []
        for i in range(node.childCount()):
            child_node = node.child(i)
            item.children.append(self._extract_tree_node(child_node))
        return item

    def _mark_size_dirty(self) -> None:
        self._size_dirty = True

    def save_settings(self) -> None:
        """Save settings from the UI to the global configuration and apply updates."""
        if self._size_dirty:
            self.cfg.set(self.config_section, "bar_size", self.bar_slider.value())
            self.cfg.set(self.config_section, "icon_size", self.icon_slider.value())
            self.cfg.set(self.config_section, "custom_size_set", True)
            self._size_dirty = False
        self.cfg.set(self.config_section, "flat_buttons", self.flat_check.isChecked())
        self.cfg.set(self.config_section, "show_captions", self.captions_check.isChecked())
        
        tb = self.toolbar_mgr.get_toolbar(self.toolbar_name)
        if tb:
            tb.items = []
            for i in range(self.tree.topLevelItemCount()):
                item_node = self.tree.topLevelItem(i)
                tb.items.append(self._extract_tree_node(item_node))
            self.toolbar_mgr.save(self.toolbar_name)
        
        # Apply appearance updates to MainWindow
        from PySide6.QtWidgets import QApplication
        for top_widget in QApplication.topLevelWidgets():
            self._apply_appearance(top_widget)

    def retranslate_ui(self) -> None:
        self.app_group.setTitle(tr("Appearance"))
        self.bar_label.setText(tr("Bar size:"))
        self.icon_label.setText(tr("Icon size:"))
        self.flat_check.setText(tr("Flat buttons"))
        self.captions_check.setText(tr("Show captions"))
        self.tree.setHeaderLabels([tr("Command Label"), tr("Command Name"), tr("Tooltip")])
        self.btn_add.setText(tr("Add"))
        self.btn_remove.setText(tr("Remove"))
        self.btn_move_up.setText(tr("Move Up"))
        self.btn_move_down.setText(tr("Move Down"))
        self.form_group.setTitle(tr("Properties"))
        self.rb_sep.setText(tr("Separator"))
        self.rb_int.setText(tr("Internal command"))
        self.rb_ext.setText(tr("External command"))
        self.rb_menu.setText(tr("Menu"))
        self._type_label.setText(tr("Type:"))
        self._cmd_label.setText(tr("Command:"))
        self._args_label.setText(tr("Args:"))
        self._icon_label.setText(tr("Icon:"))
        self._label_label.setText(tr("Label:"))
        self._tooltip_label.setText(tr("Tooltip:"))
        self.icon_choose_btn.setText(tr("Choose..."))

        def _refresh_node(node: QTreeWidgetItem) -> None:
            item = node.data(0, Qt.ItemDataRole.UserRole)
            if item:
                self._update_item_text(node, item)
            for i in range(node.childCount()):
                _refresh_node(node.child(i))

        for i in range(self.tree.topLevelItemCount()):
            _refresh_node(self.tree.topLevelItem(i))

    def _apply_appearance(self, main_window) -> None:
        pass

class ToolbarOptionsPage(ToolbarEditorBase):
    page_title = "Toolbar"
    toolbar_name = "main"
    config_section = "toolbar"
    
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.show_status_capsule_check = QCheckBox(tr("Show system status capsule"))
        self.show_status_capsule_check.setToolTip(
            tr("Display compact system resource monitor (CPU, RAM, Network) on the main toolbar")
        )
        self.show_status_capsule_check.setChecked(
            self.cfg.get("ui", "status_widget_visible", default=True)
        )
        if hasattr(self, "checks_layout") and self.checks_layout:
            stretch_idx = self.checks_layout.count() - 1
            if stretch_idx >= 0:
                self.checks_layout.insertWidget(stretch_idx, self.show_status_capsule_check)
            else:
                self.checks_layout.addWidget(self.show_status_capsule_check)

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        self.show_status_capsule_check.setText(tr("Show system status capsule"))
        self.show_status_capsule_check.setToolTip(
            tr("Display compact system resource monitor (CPU, RAM, Network) on the main toolbar")
        )

    def save_settings(self) -> None:
        self.cfg.set("ui", "status_widget_visible", self.show_status_capsule_check.isChecked())
        super().save_settings()
        self.cfg.save()

    def _apply_appearance(self, main_window) -> None:
        if hasattr(main_window, "set_status_widget_visible"):
            main_window.set_status_widget_visible(self.show_status_capsule_check.isChecked())
        if hasattr(main_window, "apply_toolbar_appearance"):
            main_window.apply_toolbar_appearance()

class MiddleToolbarOptionsPage(ToolbarEditorBase):
    page_title = "Middle Toolbar"
    toolbar_name = "middle"
    config_section = "middle_toolbar"
    
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.show_toolbar_check = QCheckBox(tr("Show vertical toolbar (restart required)"))
        self.show_toolbar_check.setToolTip(
            tr("Show vertical toolbar between file panels. Requires restarting ATBCmder to take effect.")
        )
        
        cfg_val = self.cfg.get("middle_toolbar", "show_toolbar", default=None)
        if cfg_val is not None:
            initial_checked = bool(cfg_val)
        else:
            classic_val = self.cfg.get("middle_toolbar", "use_classic_splitter", default=None)
            if classic_val is not None:
                initial_checked = not bool(classic_val)
            else:
                initial_checked = True
            
        self.show_toolbar_check.setChecked(initial_checked)
        self.use_classic_check = self.show_toolbar_check
        
        # Add checkbox to the top of the appearance group
        if hasattr(self, 'app_group') and self.app_group.layout():
            self.app_group.layout().insertWidget(0, self.show_toolbar_check)

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        self.show_toolbar_check.setText(tr("Show vertical toolbar (restart required)"))
        self.show_toolbar_check.setToolTip(
            tr("Show vertical toolbar between file panels. Requires restarting ATBCmder to take effect.")
        )

    def save_settings(self) -> None:
        is_shown = self.show_toolbar_check.isChecked()
        self.cfg.set("middle_toolbar", "show_toolbar", is_shown)
        self.cfg.set("middle_toolbar", "use_classic_splitter", not is_shown)
        super().save_settings()
        self.cfg.save()

    def _apply_appearance(self, main_window) -> None:
        if hasattr(main_window, "apply_middle_toolbar_appearance"):
            main_window.apply_middle_toolbar_appearance()
