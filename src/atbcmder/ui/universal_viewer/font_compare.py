"""Shows the same text in two fonts next to each other."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QFont, QFontDatabase, QFontMetricsF
from PySide6.QtWidgets import (
    QFileDialog,
    QFontComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import font_px, insets, space
from .font_helpers import FontMetadata, parse_sfnt_metadata, rename_family
from .font_loader import FONT_EXTENSIONS, FontData, FontLoadError, load_error_message, read_font, register_font
from .panel_job import JobContext, PanelJobSlot
from .viewer_palette import viewer_palette

COMPARE_SIZES = (14, 20, 32, 48)
#: Family name given to a font file, which may have the same name as the font it is compared with.
_FILE_FAMILY = "ATBCmder Comparison"

MakeFont = Callable[[int], QFont]


class FontCompareView(QWidget):
    """Two columns: the font of the panel, and an installed font or a font file."""

    def __init__(self, parent: Optional[QWidget], *, prepare: Callable[[QFont], None], max_bytes: int) -> None:
        """*prepare* applies the typographic options of the panel to a font."""
        super().__init__(parent)
        self._prepare = prepare
        self._max_bytes = max_bytes
        self._make_first: Optional[MakeFont] = None
        self._file_font_id = -1
        #: Family and style of the second font when it comes from a file.
        self._file_font: tuple[str, str] = ("", "")
        self._file_title = ""
        self._error: Optional[FontLoadError] = None
        self._job = PanelJobSlot(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(*insets("xxl", "md"))
        header.setSpacing(space("sm"))
        self.first_title = QLabel("", self)
        self.first_title.setTextFormat(Qt.TextFormat.PlainText)
        header.addWidget(self.first_title, 1)
        self.second_title = QLabel("", self)
        self.second_title.setTextFormat(Qt.TextFormat.PlainText)
        self.font_combo = QFontComboBox(self)
        self.font_combo.setMinimumWidth(140)
        self.font_combo.setAccessibleName(tr("Font"))
        self.btn_choose = QPushButton(tr("Choose..."), self)
        second = QHBoxLayout()
        second.setSpacing(space("sm"))
        second.addWidget(self.font_combo)
        second.addWidget(self.btn_choose)
        second.addWidget(self.second_title, 1)
        header.addLayout(second, 1)
        outer.addLayout(header)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        content = QWidget(self._scroll)
        grid = QGridLayout(content)
        grid.setContentsMargins(*insets("xxl", "md"))
        grid.setHorizontalSpacing(space("xl"))
        grid.setVerticalSpacing(space("sm"))
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self._captions: list[QLabel] = []
        self._samples: list[tuple[int, QLabel, QLabel]] = []
        for row, size in enumerate(COMPARE_SIZES):
            caption = QLabel(f"{size} pt", content)
            grid.addWidget(caption, row * 2, 0, 1, 2)
            self._captions.append(caption)
            pair = (QLabel("", content), QLabel("", content))
            for column, label in enumerate(pair):
                label.setWordWrap(True)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setAlignment(Qt.AlignmentFlag.AlignTop)
                label.setMinimumWidth(1)
                grid.addWidget(label, row * 2 + 1, column)
            self._samples.append((size, *pair))
        self._metrics = (QLabel("", content), QLabel("", content))
        for column, label in enumerate(self._metrics):
            label.setWordWrap(True)
            label.setMinimumWidth(1)
            grid.addWidget(label, len(COMPARE_SIZES) * 2, column)
        grid.setRowStretch(len(COMPARE_SIZES) * 2 + 1, 1)
        self._scroll.setWidget(content)
        outer.addWidget(self._scroll, 1)

        self.font_combo.currentFontChanged.connect(self._on_installed_font_chosen)
        self.btn_choose.clicked.connect(self._choose_file)
        self.apply_theme()

    @property
    def is_loading(self) -> bool:
        return self._job.is_running

    def set_first(self, title: str, make_font: MakeFont) -> None:
        """Show the panel's font on the left; also after an option of it changed."""
        self.first_title.setText(title)
        self._make_first = make_font
        self._show_fonts()

    def set_text(self, text: str) -> None:
        for _size, first, second in self._samples:
            first.setText(text)
            second.setText(text)

    # -- the second font ---------------------------------------------------

    def _on_installed_font_chosen(self, _font: QFont) -> None:
        self._forget_file()
        self._show_fonts()

    def _choose_file(self) -> None:
        patterns = " ".join(f"*{extension}" for extension in FONT_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(self, tr("Compare"), "", f"{tr('Fonts')} ({patterns})")
        if path:
            self.load_second(path)

    def load_second(self, path: str) -> None:
        """Compare with the font file at *path*."""
        max_bytes = self._max_bytes

        def work(context: JobContext) -> tuple[FontData, FontMetadata]:
            data = read_font(context, path, max_bytes)
            metadata = parse_sfnt_metadata(data.sfnt) if data.sfnt else FontMetadata()
            renamed = rename_family(data.sfnt, _FILE_FAMILY)
            return FontData(data.sfnt, renamed or data.register), metadata

        def show(result: tuple[FontData, FontMetadata]) -> None:
            self._forget_file()
            data, metadata = result
            try:
                self._file_font_id, families = register_font(data, path)
            except FontLoadError as error:
                fail(error)
                return
            styles = QFontDatabase.styles(families[0])
            self._file_font = (families[0], styles[0] if styles else "")
            with QSignalBlocker(self.font_combo):
                self.font_combo.setCurrentIndex(-1)
            self._file_title = " ".join(filter(None, (metadata.family or families[0], metadata.subfamily)))
            self._show_fonts()

        def fail(error: Exception) -> None:
            self._forget_file()
            self._error = error if isinstance(error, FontLoadError) else FontLoadError("load_failed", str(error))
            self._show_fonts()

        self._job.start(work, on_done=show, on_error=fail)

    def _forget_file(self) -> None:
        self._job.cancel()
        self._error = None
        self._file_title = ""
        self._file_font = ("", "")
        if self._file_font_id >= 0:
            QFontDatabase.removeApplicationFont(self._file_font_id)
            self._file_font_id = -1

    def _second_font(self, size: int) -> QFont:
        family, style = self._file_font
        if family:
            font = QFontDatabase.font(family, style, size) if style else QFont(family, size)
        else:
            font = QFont(self.font_combo.currentFont())
            font.setPointSize(size)
        self._prepare(font)
        return font

    def _show_fonts(self) -> None:
        if self._make_first is None:
            return
        for size, first, second in self._samples:
            first.setFont(self._make_first(size))
            second.setFont(self._second_font(size))
        self._metrics[0].setText(_describe(self._make_first(100)))
        self._metrics[1].setText(_describe(self._second_font(100)))
        if self._error is not None:
            self.second_title.setText(load_error_message(self._error.kind, self._error.detail))
        else:
            self.second_title.setText(self._file_title)

    # -- panel lifecycle ---------------------------------------------------

    def cleanup(self) -> None:
        self._forget_file()
        self._make_first = None
        self.first_title.setText("")
        self.second_title.setText("")
        for _size, *labels in self._samples:
            for label in labels:
                label.setFont(self.font())
        for label in self._metrics:
            label.setText("")

    def apply_theme(self) -> None:
        palette = viewer_palette()
        self.setStyleSheet(f"FontCompareView, QScrollArea, QScrollArea > QWidget > QWidget "
                           f"{{ background-color: {palette.canvas_bg}; border: none; }}")
        for label in (self.first_title, self.second_title):
            label.setStyleSheet(f"color: {palette.title_fg}; font-weight: 600; background: transparent;")
        for _size, *labels in self._samples:
            for label in labels:
                label.setStyleSheet(f"color: {palette.title_fg}; background: transparent;")
        for label in (*self._captions, *self._metrics):
            label.setStyleSheet(
                f"color: {palette.secondary_fg}; font-size: {font_px('caption')}px; background: transparent;")

    def retranslate_ui(self) -> None:
        self.btn_choose.setText(tr("Choose..."))
        self._show_fonts()


def _describe(font: QFont) -> str:
    """Proportions of *font* in percent of its size, which make two fonts comparable."""
    metrics = QFontMetricsF(font)
    em = font.pointSizeF() * metrics.fontDpi() / 72
    if em <= 0:
        return ""
    vertical = " / ".join(f"{value / em:.0%}" for value in (metrics.ascent(), metrics.descent(), metrics.leading()))
    heights = " / ".join(f"{value / em:.0%}" for value in (metrics.xHeight(), metrics.capHeight()))
    return (f"{tr('Ascent / Descent / Line Gap')}: {vertical}<br/>"
            f"{tr('x-Height / Cap Height')}: {heights}")
