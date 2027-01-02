"""ComicPanel — pages of a comic book archive, one or two at a time."""
from __future__ import annotations

from collections import OrderedDict
from typing import Any, Optional

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, Qt, QTimer
from PySide6.QtGui import QImage, QImageReader, QKeyEvent, QPainter, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.archive_drivers import ArchivePasswordError, ArchiveWrongPassword
from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import insets, space

from .base_panel import ViewerCapabilities
from .comic_reader import COMIC_EXTENSIONS, ComicBook, open_comic, read_member, title_of
from .image_panel import InteractiveImageView
from .panel_job import JobContext, PanelJobSlot
from .structured_panel import StructuredPanel
from .viewer_palette import ViewerPalette

#: Pixels of decoded pages kept around the current one.
CACHE_BYTES = 192 * 1024 * 1024
#: Pages with more pixels are refused; they would need more than a gigabyte.
MAX_PIXELS = 250_000_000


def decode_page(data: bytes) -> QImage:
    """Decode an image in memory; a null image if it is damaged."""
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and size.width() * size.height() > MAX_PIXELS:
        return QImage()
    image = reader.read()
    if not image.isNull():
        return image
    try:
        import io

        from PIL import Image
        with Image.open(io.BytesIO(data)) as picture:
            if picture.width * picture.height > MAX_PIXELS:
                return QImage()
            rgba = picture.convert("RGBA")
            return QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()
    except (ImportError, OSError, ValueError, SyntaxError):  # a page no decoder can read
        return QImage()


def join_pages(left: QImage, right: QImage) -> QImage:
    """Both pages side by side at the height of the taller one."""
    if left.isNull() or right.isNull():
        return right if left.isNull() else left
    height = max(left.height(), right.height())
    smooth = Qt.TransformationMode.SmoothTransformation
    left, right = (p if p.height() == height else p.scaledToHeight(height, smooth) for p in (left, right))
    spread = QImage(left.width() + right.width(), height, QImage.Format.Format_RGB32)
    spread.fill(Qt.GlobalColor.black)
    painter = QPainter(spread)
    painter.drawImage(0, 0, left)
    painter.drawImage(left.width(), 0, right)
    painter.end()
    return spread


class ComicPanel(StructuredPanel):
    """Shows the current page and decodes its neighbours ahead."""

    SUPPORTED_EXTENSIONS = COMIC_EXTENSIONS
    CAPABILITIES = ViewerCapabilities.ZOOM

    def build_ui(self, content: QWidget) -> None:
        self._page = 0
        self._dual = False
        self._fit_width = False
        self._cache: OrderedDict[int, QImage] = OrderedDict()
        self._page_job = PanelJobSlot(self)
        self._prefetch_job = PanelJobSlot(self, priority=-10)

        self.unlock_button = QPushButton(self.banner)
        self.unlock_button.clicked.connect(self.ask_password)
        self.unlock_button.hide()
        self.banner.layout().addWidget(self.unlock_button)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = QWidget(content)
        row = QHBoxLayout(bar)
        row.setContentsMargins(*insets("sm", "xs"))
        row.setSpacing(space("sm"))
        self.previous_button = QPushButton("‹", bar)
        self.next_button = QPushButton("›", bar)
        self.page_box = QSpinBox(bar)
        self.page_box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.page_box.setKeyboardTracking(False)
        self.fit_width_button = QPushButton(bar)
        self.dual_button = QPushButton(bar)
        self.title_label = QLabel(bar)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        for widget in (self.previous_button, self.page_box, self.next_button, self.fit_width_button, self.dual_button):
            row.addWidget(widget)
        row.addWidget(self.title_label, 1)
        for button in (self.fit_width_button, self.dual_button):
            button.setCheckable(True)
        for button in (self.previous_button, self.next_button, self.fit_width_button, self.dual_button):
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        layout.addWidget(bar)
        self.view = InteractiveImageView(content)
        self.view.installEventFilter(self)
        layout.addWidget(self.view, 1)

        self.previous_button.clicked.connect(lambda: self.turn(-1))
        self.next_button.clicked.connect(lambda: self.turn(1))
        self.page_box.valueChanged.connect(lambda value: self.go_to_page(value - 1))
        self.fit_width_button.toggled.connect(self.set_fit_width)
        self.dual_button.toggled.connect(self.set_dual)

    # -- loading -----------------------------------------------------------

    def read_file(self, ctx: JobContext, filepath: str) -> ComicBook:
        return self._open(ctx, filepath, None)

    @staticmethod
    def _open(ctx: JobContext, filepath: str, password: Optional[str]) -> ComicBook:
        book = open_comic(filepath, password, ctx)
        ctx.check()
        # A password is only needed for the pages of some formats, so ask before showing anything.
        read_member(book, book.pages[0])
        return book

    def show_result(self, result: ComicBook) -> None:
        self.page_box.blockSignals(True)
        self.page_box.setRange(1, len(result.pages))
        self.page_box.setSuffix(f" / {len(result.pages)}")
        self.page_box.blockSignals(False)
        title = title_of(result)
        self.title_label.setText(f"{title} ({result.year})" if result.year else title)
        names = {"Title": tr("Title"), "Writer": tr("Author"), "Publisher": tr("Publisher"), "Summary": tr("Summary")}
        self.title_label.setToolTip("\n".join(f"{names.get(k, k)}: {v}" for k, v in result.info.items()))
        self._show_page(keep_view=False)

    def clear_content(self) -> None:
        self._page_job.cancel()
        self._prefetch_job.cancel()
        self._cache.clear()
        self._page = 0
        self.view.clear_image()
        self.title_label.clear()
        self.unlock_button.hide()

    @property
    def is_loading(self) -> bool:
        return super().is_loading or self._page_job.is_running

    def describe_error(self, error: Exception) -> str:
        if isinstance(error, ArchiveWrongPassword):
            return tr("Incorrect password. Please try again.")
        if isinstance(error, ArchivePasswordError):
            return tr("This file is password-protected.")
        return super().describe_error(error)

    def _on_error(self, error: Exception) -> None:
        super()._on_error(error)
        self.unlock_button.setVisible(isinstance(error, ArchivePasswordError))

    def ask_password(self) -> None:
        """Ask for the password of an encrypted comic and open it again."""
        import os

        from .pdf_password_dialog import PdfPasswordDialog
        dialog = PdfPasswordDialog(filename=os.path.basename(self.filepath), parent=self)
        dialog.remember_chk.hide()
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.unlock(dialog.get_password())
        finally:
            dialog.password_input.clear()
            dialog.deleteLater()

    def unlock(self, password: str) -> None:
        """Open the current file with *password*, kept only while the file is shown."""
        filepath = self.filepath
        self._reset()
        self._job.start(
            lambda ctx: self._open(ctx, filepath, password), on_done=self._on_done, on_error=self._on_error)

    # -- pages -------------------------------------------------------------

    @property
    def page(self) -> int:
        return self._page

    def _spread(self, page: int) -> list[int]:
        """Pages on screen with *page*: the cover is alone, then 2-3, 4-5 and so on."""
        count = len(self._result.pages) if self._result else 0
        if not self._dual or page == 0:
            return [page]
        first = page if page % 2 else page - 1
        return [number for number in (first, first + 1) if number < count]

    def turn(self, step: int) -> None:
        """Go one page or spread forward (1) or back (-1)."""
        spread = self._spread(self._page)
        self.go_to_page(spread[-1] + 1 if step > 0 else spread[0] - 1)

    def go_to_page(self, page: int) -> None:
        if self._result is None or not 0 <= page < len(self._result.pages) or page == self._page:
            return
        self._page = page
        self._show_page(keep_view=False)

    def _show_page(self, *, keep_view: bool) -> None:
        book: ComicBook = self._result
        self.page_box.blockSignals(True)
        self.page_box.setValue(self._page + 1)
        self.page_box.blockSignals(False)
        spread = self._spread(self._page)
        self.previous_button.setEnabled(spread[0] > 0)
        self.next_button.setEnabled(spread[-1] + 1 < len(book.pages))
        self._prefetch_job.cancel()
        missing = [number for number in spread if number not in self._cache]
        if not missing:
            self._page_job.cancel()
            self._paint(spread, keep_view)
            return
        self._page_job.start(
            lambda ctx: self._decode(ctx, book, missing),
            on_done=lambda pages: self._on_pages(pages, spread, keep_view),
            on_error=lambda error: self.show_banner(self.describe_error(error), error=True),
        )

    @staticmethod
    def _decode(ctx: JobContext, book: ComicBook, numbers: list[int]) -> dict[int, QImage]:
        pages = {}
        for number in numbers:
            ctx.check()
            pages[number] = decode_page(read_member(book, book.pages[number]))
        return pages

    def _on_pages(self, pages: dict[int, QImage], spread: list[int], keep_view: bool) -> None:
        self._remember(pages)
        self._paint(spread, keep_view)

    def _remember(self, pages: dict[int, QImage]) -> None:
        self._cache.update(pages)
        total = sum(image.sizeInBytes() for image in self._cache.values())
        shown = self._spread(self._page)
        for number in sorted(self._cache, key=lambda n: -abs(n - self._page)):
            if total <= CACHE_BYTES:
                break
            if number not in shown:
                total -= self._cache.pop(number).sizeInBytes()

    def _paint(self, spread: list[int], keep_view: bool) -> None:
        images = [self._cache[number] for number in spread]
        if self._result.right_to_left:
            images.reverse()
        image = images[0] if len(images) == 1 else join_pages(*images)
        self.show_banner(tr("This page cannot be decoded.") if image.isNull() else "", error=image.isNull())
        if image.isNull():
            self.view.clear_image()
        else:
            self.view.set_pixmap(QPixmap.fromImage(image), source_image=image, preserve_view=keep_view)
            self._fit()
        QTimer.singleShot(0, self, self._prefetch)

    def _prefetch(self) -> None:
        """Decode the pages that one key press would show."""
        book = self._result
        if book is None or self.is_loading:
            return
        spread = self._spread(self._page)
        wanted = [number for edge in (spread[-1] + 1, spread[0] - 1) if 0 <= edge < len(book.pages)
                  for number in self._spread(edge) if number not in self._cache]
        if wanted:
            self._prefetch_job.start(
                lambda ctx: self._decode(ctx, book, wanted), on_done=self._remember, on_error=lambda _error: None)

    # -- view modes --------------------------------------------------------

    def set_dual(self, dual: bool) -> None:
        self._dual = dual
        if self._result is not None:
            self._show_page(keep_view=False)

    def set_fit_width(self, fit: bool) -> None:
        self._fit_width = fit
        if self.view.has_image():
            self._fit()

    def _fit(self) -> None:
        if not self._fit_width:
            self.view.fit_to_window()
            return
        rect = self.view.scene_obj.sceneRect()
        self.view.set_zoom(self.view.viewport().width() / max(1.0, rect.width()))
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().minimum())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._fit_width and self.view.has_image():
            self._fit()

    def zoom_in(self) -> None:
        self.view.zoom_in()

    def zoom_out(self) -> None:
        self.view.zoom_out()

    def reset_zoom(self) -> None:
        self._fit()

    def view_state(self) -> object:
        return self._dual, self._fit_width

    def restore_view_state(self, state: object) -> None:
        if isinstance(state, tuple) and len(state) == 2:
            self.dual_button.setChecked(bool(state[0]))
            self.fit_width_button.setChecked(bool(state[1]))

    # -- keys --------------------------------------------------------------

    def _scroll_or_turn(self, step: int) -> None:
        """Scroll by a screen; turn the page at its end."""
        bar = self.view.verticalScrollBar()
        if bar.value() == (bar.maximum() if step > 0 else bar.minimum()):
            self.turn(step)
        else:
            bar.setValue(bar.value() + step * int(self.view.viewport().height() * 0.9))

    def handle_key_event(self, event: QKeyEvent) -> bool:
        key, modifiers = event.key(), event.modifiers()
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if self._result is None or modifiers & ~(
                Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier):
            return super().handle_key_event(event)
        if key == Qt.Key.Key_Right:
            self.turn(1)
        elif key == Qt.Key.Key_Left:
            self.turn(-1)
        elif key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space) and not shift:
            self._scroll_or_turn(1)
        elif key in (Qt.Key.Key_PageUp, Qt.Key.Key_Space):
            self._scroll_or_turn(-1)
        elif key == Qt.Key.Key_Home:
            self.go_to_page(0)
        elif key == Qt.Key.Key_End:
            self.go_to_page(len(self._result.pages) - 1)
        else:
            return super().handle_key_event(event)
        return True

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # The image view would use these keys for scrolling.
        if watched is self.view and event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            return self.handle_key_event(event)
        return super().eventFilter(watched, event)

    def focus_content(self) -> None:
        self.view.setFocus()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.title_label.setStyleSheet(f"color: {pal.secondary_fg};")

    def retranslate_ui(self) -> None:
        self.unlock_button.setText(tr("Unlock…"))
        self.fit_width_button.setText(tr("Fit Width"))
        self.dual_button.setText(tr("Dual View"))
        self.dual_button.setToolTip(tr("Two-Page Spread View"))
        self.previous_button.setToolTip(tr("Previous Page"))
        self.next_button.setToolTip(tr("Next Page"))
        super().retranslate_ui()

    def cached_pages(self) -> list[int]:
        return sorted(self._cache)

    def release_caches(self) -> None:
        shown: Any = self._spread(self._page) if self._result else []
        self._cache = OrderedDict((n, image) for n, image in self._cache.items() if n in shown)
