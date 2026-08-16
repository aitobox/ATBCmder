from __future__ import annotations
import json
from PySide6.QtWidgets import QVBoxLayout, QTreeWidget, QTreeWidgetItem
from .base_panel import BaseViewerPanel
from atbcmder.core.i18n import tr

MAX_JSON_DEPTH = 50

class DataPanel(BaseViewerPanel):
    SUPPORTED_EXTENSIONS = frozenset({".json"})

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels([tr("Key"), tr("Value")])
        self.layout.addWidget(self.tree)

    def retranslate_ui(self) -> None:
        self.tree.setHeaderLabels([tr("Key"), tr("Value")])

    def load(self, filepath: str) -> None:
        self._is_loaded = True
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        self.tree.clear()
        self._build_tree(data, self.tree.invisibleRootItem(), 0)
        self.tree.expandToDepth(2)

    def _build_tree(self, data, parent_item, depth):
        if depth > MAX_JSON_DEPTH:
            return
            
        if isinstance(data, dict):
            for k, v in data.items():
                item = QTreeWidgetItem(parent_item, [str(k), ""])
                self._build_tree(v, item, depth + 1)
        elif isinstance(data, list):
            for i, v in enumerate(data):
                item = QTreeWidgetItem(parent_item, [f"[{i}]", ""])
                self._build_tree(v, item, depth + 1)
        else:
            item = QTreeWidgetItem(parent_item, ["", str(data)])
