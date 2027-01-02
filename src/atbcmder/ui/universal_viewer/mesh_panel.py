"""MeshPanel — 3D models: measurements and a wireframe that can be turned."""
from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSplitter, QVBoxLayout, QWidget

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import insets, space

from .base_panel import ViewerCapabilities
from .fact_card import Badge, CardArea, Fact
from .mesh_reader import MAX_NAMES, MeshInfo, read_mesh
from .mesh_view import MeshView
from .panel_job import JobContext
from .structured_panel import StructuredPanel
from .viewer_palette import ViewerPalette

_Y_UP = (".glb", ".gltf", ".obj")


def _names(names: list[str]) -> str:
    """``3: wood, metal, glass``."""
    if not names:
        return ""
    more = " …" if len(names) > MAX_NAMES else ""
    return f"{len(names):,}: {', '.join(names[:MAX_NAMES])}{more}"


class MeshPanel(StructuredPanel):
    """Draws the edges without OpenGL, so it costs nothing at start-up."""

    SUPPORTED_EXTENSIONS = frozenset({".stl", ".obj", ".ply", ".glb", ".gltf"})
    CAPABILITIES = ViewerCapabilities.ZOOM
    MAX_RENDER_SIZE = MAX_RENDER_SIZE[PanelId.MESH]

    def build_ui(self, content: QWidget) -> None:
        self._shown = False
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, content)
        layout.addWidget(self.splitter)
        left = QWidget(self.splitter)
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.toolbar = QWidget(left)
        row = QHBoxLayout(self.toolbar)
        row.setContentsMargins(*insets("md", "sm"))
        row.setSpacing(space("sm"))
        self.view = MeshView(left)
        self.view_buttons: dict[str, QPushButton] = {}
        for name in ("front", "side", "top", "free"):
            button = QPushButton(self.toolbar)
            button.clicked.connect(lambda _checked=False, name=name: self.view.show_view(name))
            row.addWidget(button)
            self.view_buttons[name] = button
        row.addStretch(1)
        column.addWidget(self.toolbar)
        column.addWidget(self.view, 1)
        self.cards = CardArea(1, self.splitter)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setSizes([600, 300])
        content.setFocusProxy(self.view)

    def read_file(self, ctx: JobContext, filepath: str) -> MeshInfo:
        return read_mesh(filepath, ctx.check, ctx.publish)

    def show_result(self, result: MeshInfo) -> None:
        if self.view._edges is not result.edges:
            self.view.set_edges(result.edges, y_up=self.filepath.lower().endswith(_Y_UP), keep_view=self._shown)
            self._shown = True
        badges = [] if result.watertight is None else [
            Badge(f"{'✓' if result.watertight else '✗'} {tr('Watertight')}", "ok" if result.watertight else "info")]
        if result.simplified:
            badges.append(Badge(tr("Simplified drawing")))
        self.cards.set_card(0, os.path.basename(self.filepath), [
            Fact(tr("Vertices"), f"{result.vertices:,}" if result.vertices else ""),
            Fact(tr("Faces"), f"{result.faces:,}"),
            Fact(tr("Objects"), f"{result.parts:,}" if result.parts > 1 else ""),
            Fact(tr("Size"), " × ".join(f"{length:.6g}" for length in result.size)),
            Fact(tr("Surface Area"), f"{result.area:.6g}" if result.area else ""),
            Fact(tr("Volume"), f"{result.volume:.6g}" if result.volume is not None else ""),
            Fact(tr("Materials"), _names(result.materials)),
            Fact(tr("Nodes"), _names(result.nodes)),
        ], badges)

    def clear_content(self) -> None:
        self._shown = False
        self.view.set_edges(None)
        self.cards.clear_cards()

    # -- view --------------------------------------------------------------

    def zoom_in(self) -> None:
        self.view.zoom_by(1.25)

    def zoom_out(self) -> None:
        self.view.zoom_by(0.8)

    def reset_zoom(self) -> None:
        self.view.show_view("free")

    def focus_content(self) -> None:
        self.view.setFocus()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.cards.apply_palette(pal)
        self.toolbar.setStyleSheet(f"background: {pal.header_bg};")
        self.view.set_colors(pal.body_fg, pal.canvas_bg)

    def retranslate_ui(self) -> None:
        texts: dict[str, Any] = {"front": tr("Front"), "side": tr("Side"), "top": tr("Top"), "free": "3D"}
        for name, button in self.view_buttons.items():
            button.setText(texts[name])
        self.view.setAccessibleName("3D")
        super().retranslate_ui()
