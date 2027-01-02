"""Object tree of the SQLite viewer: overview, tables, views, indexes, and triggers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem, QWidget

from atbcmder.core.i18n import safe_tr, tr

from .sqlite_inspector import TableSchema

KIND_OVERVIEW = "overview"
KIND_TABLE = "table"
KIND_VIEW = "view"
KIND_INDEX = "index"
KIND_TRIGGER = "trigger"
KIND_COLUMN = "column"
KIND_GROUP = "group"

_KIND = Qt.ItemDataRole.UserRole
_NAME = Qt.ItemDataRole.UserRole + 1
#: Table an index, trigger or column belongs to.
_OWNER = Qt.ItemDataRole.UserRole + 2


@dataclass(frozen=True)
class TreeObject:
    kind: str
    name: str
    #: Owning table of an index or trigger.
    owner: str = ""


class SqliteObjectTree(QTreeWidget):
    """Lists database objects; columns are read only when a table is expanded."""

    #: (kind, name, owner) of an object the user selected
    object_selected = Signal(str, str, str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqliteObjectTree")
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.schema_loader: Callable[[str], Optional[TableSchema]] = lambda _name: None
        self._objects: list[TreeObject] = []
        self._counts: dict[str, int] = {}
        self._approximate: set[str] = set()
        self._filter = ""
        self._groups: dict[str, QTreeWidgetItem] = {}
        self.currentItemChanged.connect(self._on_current_changed)
        self.itemExpanded.connect(self._load_children)

    # -- content -------------------------------------------------------

    def set_objects(self, objects: Sequence[TreeObject]) -> None:
        """Replace the tree without emitting a selection."""
        self._objects = list(objects)
        self._counts = {}
        self._approximate = set()
        self._rebuild()

    def set_filter(self, text: str) -> None:
        """Show only objects whose name contains *text*; the current object stays selected."""
        self._filter = text.strip().lower()
        self._rebuild()

    def set_row_count(self, name: str, count: int, *, approximate: bool = False) -> None:
        self._counts[name] = count
        (self._approximate.add if approximate else self._approximate.discard)(name)
        item = self._find(name)
        if item is not None:
            item.setText(0, self._label(name))

    def _label(self, name: str) -> str:
        count = self._counts.get(name, -1)
        mark = "~" if name in self._approximate else ""
        return f"{name} ({mark}{count:,})" if count >= 0 else name

    def _rebuild(self) -> None:
        current = self.current_object()
        self.blockSignals(True)
        try:
            self.clear()
            self._groups = {}
            if not self._objects:
                return
            overview = QTreeWidgetItem(self)
            overview.setData(0, _KIND, KIND_OVERVIEW)
            for kind in (KIND_TABLE, KIND_VIEW, KIND_INDEX, KIND_TRIGGER):
                shown = [o for o in self._objects if o.kind == kind and self._filter in o.name.lower()]
                if not shown:
                    continue
                group = QTreeWidgetItem(self)
                group.setData(0, _KIND, KIND_GROUP)
                group.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self._groups[kind] = group
                for obj in shown:
                    item = QTreeWidgetItem(group, [self._label(obj.name)])
                    item.setData(0, _KIND, kind)
                    item.setData(0, _NAME, obj.name)
                    item.setData(0, _OWNER, obj.owner)
                    item.setToolTip(0, obj.owner or obj.name)
                    if kind in (KIND_TABLE, KIND_VIEW):
                        item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
                group.setExpanded(kind in (KIND_TABLE, KIND_VIEW))
            self.retranslate_ui()
            if current is not None:
                self._select(current.kind, current.name)
        finally:
            self.blockSignals(False)

    def _load_children(self, item: QTreeWidgetItem) -> None:
        if item.data(0, _KIND) not in (KIND_TABLE, KIND_VIEW) or item.childCount():
            return
        name = item.data(0, _NAME)
        schema = self.schema_loader(name)
        references = {fk.from_col: fk for fk in schema.foreign_keys} if schema else {}
        for column in schema.columns if schema else ():
            text = f"{column.name}  {column.col_type}".rstrip()
            if column.pk:
                text += "  [PK]"
            fk = references.get(column.name)
            if fk is not None:
                text += f"  [FK → {fk.target_table}]"
            child = QTreeWidgetItem(item, [text])
            child.setData(0, _KIND, KIND_COLUMN)
            child.setData(0, _NAME, column.name)
            child.setData(0, _OWNER, name)
        if not item.childCount():
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicator)

    # -- lookup and selection ------------------------------------------

    def _items(self, kind: str) -> list[QTreeWidgetItem]:
        group = self._groups.get(kind)
        return [group.child(i) for i in range(group.childCount())] if group is not None else []

    def _find(self, name: str) -> Optional[QTreeWidgetItem]:
        for item in [*self._items(KIND_TABLE), *self._items(KIND_VIEW)]:
            if item.data(0, _NAME) == name:
                return item
        return None

    def table_names(self) -> list[str]:
        """Names of the listed (not filtered out) tables and views, in display order."""
        return [i.data(0, _NAME) for i in [*self._items(KIND_TABLE), *self._items(KIND_VIEW)]]

    def table_texts(self) -> list[str]:
        return [i.text(0) for i in [*self._items(KIND_TABLE), *self._items(KIND_VIEW)]]

    def item_for(self, name: str) -> Optional[QTreeWidgetItem]:
        """Tree item of the table or view *name*, unless filtered out."""
        return self._find(name)

    def object_at(self, item: Optional[QTreeWidgetItem]) -> Optional[TreeObject]:
        kind = item.data(0, _KIND) if item is not None else None
        if item is None or kind in (None, KIND_GROUP):
            return None
        return TreeObject(kind, item.data(0, _NAME) or "", item.data(0, _OWNER) or "")

    def current_object(self) -> Optional[TreeObject]:
        return self.object_at(self.currentItem())

    def show_current(self, kind: str, name: str = "") -> None:
        """Move the selection to what the panel displays, without emitting."""
        blocked = self.blockSignals(True)
        try:
            if not self._select(kind, name):
                self.setCurrentItem(None)
        finally:
            self.blockSignals(blocked)
        self.viewport().update()

    def _select(self, kind: str, name: str) -> bool:
        if kind == KIND_OVERVIEW:
            item = self.topLevelItem(0)
        elif kind in (KIND_TABLE, KIND_VIEW):
            item = self._find(name)
        else:
            item = next((i for i in self._items(kind) if i.data(0, _NAME) == name), None)
        if item is None:
            return False
        self.setCurrentItem(item)
        return True

    def _on_current_changed(self, item: Optional[QTreeWidgetItem], _previous: object) -> None:
        obj = self.object_at(item)
        if obj is not None:
            self.object_selected.emit(obj.kind, obj.name, obj.owner)

    def retranslate_ui(self) -> None:
        if self.topLevelItemCount():
            self.topLevelItem(0).setText(0, tr("Database Overview"))
        titles = {
            KIND_TABLE: "Tables (%d)", KIND_VIEW: "Views (%d)",
            KIND_INDEX: "Indexes (%d)", KIND_TRIGGER: "Triggers (%d)",
        }
        for kind, group in self._groups.items():
            group.setText(0, safe_tr(titles[kind], group.childCount()))  # i18n: dynamic

    @staticmethod
    def _i18n_markers() -> None:
        # Titles above are looked up through a variable.
        tr("Tables (%d)")
        tr("Views (%d)")
        tr("Indexes (%d)")
        tr("Triggers (%d)")
