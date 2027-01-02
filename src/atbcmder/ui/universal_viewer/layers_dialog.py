"""LayersDialog — the layer tree of a Photoshop file."""
from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import QDialog, QHeaderView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr

from .psd_layers import PsdLayer


class LayersDialog(QDialog):
    """Read-only; hidden layers are dimmed."""

    def __init__(self, layers: list[PsdLayer], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Layers"))
        self.resize(560, 480)
        layout = QVBoxLayout(self)
        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels([tr("Name"), tr("Visible"), tr("Opacity"), tr("Blend Mode"), tr("Size")])
        self.tree.setUniformRowHeights(True)
        self._add(layers, self.tree.invisibleRootItem())
        self.tree.expandToDepth(1)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.tree)

    def _add(self, layers: list[PsdLayer], parent: QTreeWidgetItem) -> None:
        dimmed = self.palette().placeholderText()
        for layer in layers:
            size = f"{layer.width} × {layer.height}" if layer.width and layer.height else ""
            item = QTreeWidgetItem(parent, [
                layer.name, tr("Yes") if layer.visible else tr("No"), f"{layer.opacity}%", layer.blending, size])
            if not layer.visible:
                for column in range(self.tree.columnCount()):
                    item.setForeground(column, dimmed)
            self._add(layer.children, item)
