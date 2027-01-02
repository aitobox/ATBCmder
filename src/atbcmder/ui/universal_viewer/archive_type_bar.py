"""Bar showing which kinds of files fill an archive, with buttons that filter by kind and size."""
from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import QEvent, QRectF, Signal
from PySide6.QtGui import QColor, QHelpEvent, QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import QComboBox, QPushButton, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import font_px, space
from . import archive_types
from .archive_types import KindShare, kind_of
from .flow_layout import FlowLayout
from .font_helpers import format_size
from .viewer_palette import ViewerPalette

MINIMUM_SIZES = (0, 100 * 1024, 1024 * 1024, 10 * 1024 * 1024, 100 * 1024 * 1024)
_BAR_HEIGHT = 8


def kind_title(kind: str) -> str:
    titles = {
        archive_types.IMAGES: tr("Images"), archive_types.MEDIA: f"{tr('Audio')} / {tr('Video')}",
        archive_types.DOCUMENTS: tr("Documents"), archive_types.CODE: tr("Code"),
        archive_types.ARCHIVES: tr("Archives"), archive_types.PROGRAMS: tr("Programs"),
    }
    return titles.get(kind, tr("Others"))


class _ShareBar(QWidget):
    """One segment for each kind, as wide as its part of the uncompressed size."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._segments: list[tuple[float, QColor, str]] = []
        self.setFixedHeight(_BAR_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_segments(self, segments: list[tuple[float, QColor, str]]) -> None:
        """Part of the whole, colour and description of each segment."""
        self._segments = segments
        self.setAccessibleDescription("; ".join(text for _part, _color, text in segments))
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(self.rect()), _BAR_HEIGHT / 2, _BAR_HEIGHT / 2)
        painter.setClipPath(outline)
        left = 0.0
        for part, color, _text in self._segments:
            width = part * self.width()
            painter.fillRect(QRectF(left, 0, width + 0.5, self.height()), color)
            left += width

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            right = 0.0
            for part, _color, text in self._segments:
                right += part * self.width()
                if event.pos().x() <= right:
                    QToolTip.showText(event.globalPos(), text, self)
                    break
            return True
        return super().event(event)


class ArchiveTypeBar(QWidget):
    """The bar above its buttons.  :attr:`changed` asks the panel to filter its rows again."""

    changed = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._shares: list[KindShare] = []
        self._colors: dict[str, QColor] = {}
        self._chips: dict[str, QPushButton] = {}
        self._palette: ViewerPalette | None = None
        #: Chosen kinds; empty means all.
        self._kinds: set[str] = set()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("sm"))
        self.bar = _ShareBar(self)
        layout.addWidget(self.bar)
        self._chip_area = QWidget(self)
        self._flow = FlowLayout(self._chip_area, margin=0, h_spacing=6, v_spacing=4)
        layout.addWidget(self._chip_area)
        self.size_combo = QComboBox(self._chip_area)
        self._label_sizes()
        self.size_combo.currentIndexChanged.connect(lambda _index: self.changed.emit())
        self._flow.addWidget(self.size_combo)
        self.hide()

    @property
    def is_filtering(self) -> bool:
        return bool(self._kinds) or self.size_combo.currentIndex() > 0

    def accepts(self, name: str, size: int) -> bool:
        """True when a file of this name and size should be shown."""
        return size >= MINIMUM_SIZES[max(0, self.size_combo.currentIndex())] and (
            not self._kinds or kind_of(name) in self._kinds)

    def chip(self, kind: str) -> QPushButton:
        return self._chips[kind]

    def set_shares(self, shares: Sequence[KindShare]) -> None:
        """Describe another archive; the filters start over."""
        self.reset()
        for chip in self._chips.values():
            self._flow.removeWidget(chip)
            chip.hide()
            chip.deleteLater()
        self._chips = {}
        self._shares = list(shares)
        self._flow.removeWidget(self.size_combo)
        for share in self._shares:
            chip = QPushButton(self._chip_area)
            chip.setCheckable(True)
            chip.toggled.connect(lambda checked, kind=share.kind: self._on_toggled(kind, checked))
            self._flow.addWidget(chip)
            self._chips[share.kind] = chip
        self._flow.addWidget(self.size_combo)
        self._refresh()
        self.setVisible(bool(self._shares))

    def reset(self) -> None:
        self._kinds.clear()
        for chip in self._chips.values():
            chip.blockSignals(True)
            chip.setChecked(False)
            chip.blockSignals(False)
        self.size_combo.blockSignals(True)
        self.size_combo.setCurrentIndex(0)
        self.size_combo.blockSignals(False)

    def _on_toggled(self, kind: str, checked: bool) -> None:
        if checked:
            self._kinds.add(kind)
        else:
            self._kinds.discard(kind)
        self.changed.emit()

    def _label_sizes(self) -> None:
        labels = [tr("Any Size"), *(f"≥ {format_size(size)}" for size in MINIMUM_SIZES[1:])]
        for index, label in enumerate(labels):
            if index < self.size_combo.count():
                self.size_combo.setItemText(index, label)
            else:
                self.size_combo.addItem(label)

    def apply_palette(self, palette: ViewerPalette) -> None:
        self._palette = palette
        accent = QColor(palette.accent)
        hue = max(0, accent.hslHue())
        light = QColor(palette.canvas_bg).lightness() >= 128
        count = len(archive_types.KINDS)
        self._colors = {
            kind: QColor.fromHsl((hue + index * 360 // count) % 360, 150, 120 if light else 150)
            for index, kind in enumerate(archive_types.KINDS[:-1])}
        self._colors[archive_types.OTHERS] = QColor(palette.secondary_fg)
        self._refresh()

    def _refresh(self) -> None:
        palette = self._palette
        if palette is None:
            return
        total = sum(share.size for share in self._shares)
        segments = []
        for share in self._shares:
            title, color = kind_title(share.kind), self._colors[share.kind]
            part = share.size / total if total else 1 / len(self._shares)
            text = f"{title}: {share.files} • {format_size(share.size)} • {part:.0%}"
            segments.append((part, color, text))
            chip = self._chips[share.kind]
            chip.setText(f"{title} {share.files}")
            chip.setToolTip(text)
            chip.setStyleSheet(
                f"QPushButton {{ background: {palette.btn_bg}; color: {palette.body_fg}; padding: 2px 8px; "
                f"border: 1px solid {palette.btn_border}; border-left: 4px solid {color.name()}; "
                f"border-radius: 4px; font-size: {font_px('caption')}px; }} "
                f"QPushButton:hover {{ background: {palette.btn_hover}; }} "
                f"QPushButton:checked {{ background: {palette.accent}; color: {palette.on_accent}; }}")
        self.bar.set_segments(segments)

    def retranslate_ui(self) -> None:
        self._label_sizes()
        self._refresh()
