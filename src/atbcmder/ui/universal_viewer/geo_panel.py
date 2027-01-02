"""GeoPanel — tracks, routes and shapes drawn offline, with distance and elevation."""
from __future__ import annotations

import os

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import QLineEdit, QSplitter, QTabWidget, QVBoxLayout, QWidget

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import tr

from .base_panel import ViewerCapabilities
from .fact_card import CardArea, Fact
from .geo_reader import GeoDocument, MapColors, read_geo, render_svg
from .panel_job import JobContext, PanelJobSlot
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, ViewerFileError
from .viewer_palette import ViewerPalette, viewer_palette

#: Rows of the coordinate table; longer tracks are cut there.
MAX_COORDINATE_ROWS = 200_000


def format_distance(metres: object) -> str:
    if not isinstance(metres, (int, float)) or not metres:
        return ""
    return f"{metres / 1000:,.2f} km" if metres >= 1000 else f"{metres:.0f} m"


def _kind_text(kind: object) -> str:
    return {"point": tr("Point"), "line": tr("Line"), "area": tr("Area")}.get(str(kind), str(kind))


def _degrees(value: object) -> str:
    return f"{value:.6f}" if isinstance(value, float) else ""


class GeoPanel(StructuredPanel):
    """No map tiles and no network: only the shapes stored in the file are drawn."""

    SUPPORTED_EXTENSIONS = frozenset({".geojson", ".gpx", ".kml"})
    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.GEO]
    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.EDIT_HANDOFF

    def build_ui(self, content: QWidget) -> None:
        self._draw_job = PanelJobSlot(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Vertical, content)
        top = QSplitter(Qt.Orientation.Horizontal, self.splitter)
        self.map = QSvgWidget(top)
        self.map.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.map.setMinimumSize(120, 120)
        self.cards = CardArea(1, top)
        top.setStretchFactor(0, 3)
        top.setStretchFactor(1, 2)
        top.setSizes([480, 320])
        self.tabs = QTabWidget(self.splitter)
        self.tabs.setDocumentMode(True)
        self.features = RecordTable([
            Column(lambda: tr("Name"), stretch=True),
            Column(lambda: tr("Type"), text=_kind_text),
            Column(lambda: tr("Points"), text=lambda value: f"{value:,}", numeric=True),
            Column(lambda: tr("Length"), text=format_distance, numeric=True),
            Column(lambda: tr("Latitude"), text=_degrees, numeric=True),
            Column(lambda: tr("Longitude"), text=_degrees, numeric=True),
            Column(lambda: tr("Details")),
        ], self.tabs)
        self.features.current_changed.connect(self._select_feature)
        self.coordinates = RecordTable([
            Column(lambda: "#", numeric=True),
            Column(lambda: tr("Latitude"), text=_degrees, numeric=True),
            Column(lambda: tr("Longitude"), text=_degrees, numeric=True),
            Column(lambda: tr("Elevation"), text=lambda v: "" if v is None else f"{v:.1f} m", numeric=True),
            Column(lambda: tr("Time"), stretch=True),
        ], self.tabs)
        self.tabs.addTab(self.features, "")
        self.tabs.addTab(self.coordinates, "")
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([360, 240])
        layout.addWidget(self.splitter)
        self._selected = -1

    # -- loading -----------------------------------------------------------

    @property
    def is_loading(self) -> bool:
        return self._job.is_running or self._draw_job.is_running

    def read_file(self, ctx: JobContext, filepath: str) -> GeoDocument:
        if os.path.getsize(filepath) > self.MAX_RENDER_SIZE:
            raise ViewerFileError(tr("File too large"))
        with open(filepath, "rb") as handle:
            data = handle.read(self.MAX_RENDER_SIZE)
        return read_geo(data, os.path.splitext(filepath)[1].lower(), ctx)

    def show_result(self, result: GeoDocument) -> None:
        kinds = {kind: sum(f.kind == kind for f in result.features) for kind in ("line", "area", "point")}
        facts = [
            Fact(tr("Features"), f"{len(result.features):,}"),
            Fact(tr("Points"), f"{result.points:,}"),
            Fact(tr("Segments"), f"{result.segments:,}" if result.segments else ""),
            Fact(tr("Distance"), format_distance(result.distance) if kinds["line"] else ""),
        ]
        if result.elevation is not None:
            low, high, gain = result.elevation
            facts += [Fact(tr("Elevation"), f"{low:,.0f} – {high:,.0f} m"),
                      Fact(tr("Elevation gain"), f"{gain:,.0f} m" if gain else "")]
        if result.bounds is not None:
            west, south, east, north = result.bounds
            facts += [Fact(tr("Latitude"), f"{south:.6f} … {north:.6f}"),
                      Fact(tr("Longitude"), f"{west:.6f} … {east:.6f}")]
        facts += [Fact(tr("Started"), result.started), Fact(tr("Finished"), result.finished)]
        self.cards.set_card(0, result.title or os.path.basename(self.filepath), facts)
        rows = []
        for feature in result.features:
            first = next((segment[0] for segment in feature.segments if segment), (None, None, None))
            rows.append((feature.name, feature.kind, feature.point_count,
                         feature.length, first[1], first[0], feature.details))
        self.features.set_rows(rows)
        if not result.points:
            self.show_banner(tr("This file contains no readable map data."))
        elif not result.geographic:
            self.show_banner(tr("The coordinates are not degrees, so distances cannot be calculated."))
        else:
            self.show_banner("")
        self._draw()
        if result.features:
            self._show_coordinates(max(0, self._selected))

    def _select_feature(self, position: int) -> None:
        if position >= 0 and self._result is not None and position != self._selected:
            self._selected = position
            self._show_coordinates(position)
            self._draw()

    def _show_coordinates(self, position: int) -> None:
        feature = self._result.features[position]
        points = [point for segment in feature.segments for point in segment][:MAX_COORDINATE_ROWS]
        times = feature.times if len(feature.times) >= len(points) else [""] * len(points)
        self.coordinates.set_rows([
            (number, latitude, longitude, elevation, time)
            for number, ((longitude, latitude, elevation), time) in enumerate(zip(points, times, strict=False), 1)])

    def _draw(self) -> None:
        document = self._result
        if document is None:
            return
        pal = viewer_palette()
        colors = MapColors(line=pal.link_fg, area=pal.success_fg, point=pal.warn_fg, selected=pal.err_fg)
        selected = self._selected
        self._draw_job.start(
            lambda _ctx: render_svg(document, colors, selected), on_done=lambda svg: self.map.load(QByteArray(svg)))

    def clear_content(self) -> None:
        self._draw_job.cancel()
        self._selected = -1
        self.map.load(QByteArray(b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>'))
        self.cards.clear_cards()
        self.features.set_rows([])
        self.coordinates.set_rows([])

    # -- appearance --------------------------------------------------------

    @property
    def filter_edit(self) -> QLineEdit:
        return (self.tabs.currentWidget() or self.features).filter_edit  # type: ignore[attr-defined]

    def show_search_bar(self) -> None:
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.cards.apply_palette(pal)
        self.features.apply_theme()
        self.coordinates.apply_theme()
        self._draw()

    def focus_content(self) -> None:
        self.features.view.setFocus()

    def retranslate_ui(self) -> None:
        self.map.setAccessibleName(tr("Map"))
        self.tabs.setTabText(0, tr("Features"))
        self.tabs.setTabText(1, tr("Coordinates"))
        self.features.retranslate_ui()
        self.coordinates.retranslate_ui()
        super().retranslate_ui()
