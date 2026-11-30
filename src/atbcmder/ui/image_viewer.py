"""
Image viewer window — displays image files with zoom and next/prev navigation.

Non-modal: multiple instances can be open simultaneously.
Uses QLabel inside QScrollArea for scrollable image display.
Arrow keys navigate between sibling image files in the same directory.
+/- or Ctrl+wheel adjusts zoom level.
"""
from __future__ import annotations

import logging
import os
import stat
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QEvent, QTimer, Signal
from PySide6.QtGui import (
    QPixmap, QKeyEvent, QWheelEvent, QMovie, QImageReader,
    QKeySequence, QShortcut, QBrush, QColor, QPainter, QPalette
)
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea,
    QPushButton, QSizePolicy,
)

from ..core.i18n import on_language_changed, safe_tr, tr
from ..core.thumbnail_manager import SUPPORTED_EXTENSIONS
from atbcmder.core.theme_metrics import insets

logger = logging.getLogger(__name__)


IMAGE_EXTS = SUPPORTED_EXTENSIONS | {".ico", ".jfif"}


def is_image_file(filepath: str) -> bool:
    """Check if a file is an image based on its extension."""
    return Path(filepath).suffix.lower() in IMAGE_EXTS


class ImageViewerDialog(QMainWindow):
    """
    Non-modal image viewer with next/prev navigation among sibling image files.

    Multiple instances can be open at the same time.  Pass ``file_list``
    (list of image paths in the same directory) and ``current_index``
    (index of the file to show first).  If no list is passed, the window
    auto-discovers sibling images from the directory of ``filepath``.
    """

    MIN_ZOOM = 0.1
    MAX_ZOOM = 10.0
    ZOOM_STEP = 1.25

    closed = Signal()

    def __init__(
        self,
        filepath: str,
        file_list: list[str] | None = None,
        current_index: int = 0,
        parent=None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.filepath = filepath
        self.setWindowTitle(safe_tr("Image View — %s", os.path.basename(filepath)))
        self.resize(900, 700)

        # Build the list of image files to navigate
        if file_list:
            self._image_list = list(file_list)
            self._current_idx = max(0, min(current_index, len(self._image_list) - 1))
        else:
            self._image_list = []
            self._current_idx = 0
            d = os.path.dirname(filepath)
            try:
                names = sorted(os.listdir(d))
            except OSError:
                names = []
            for n in names:
                fp = os.path.join(d, n)
                if os.path.isfile(fp) and is_image_file(fp):
                    self._image_list.append(fp)
            # Find current file in list
            try:
                self._current_idx = self._image_list.index(filepath)
            except ValueError:
                if self._image_list:
                    self._current_idx = 0
                    self.filepath = self._image_list[0]
                else:
                    self._image_list = [filepath]
                    self._current_idx = 0

        self._zoom = 1.0
        self._pixmap = QPixmap()
        self._auto_fit = True  # default: auto-fit on load and resize
        self._load_error = False
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

        # Window-level ESC shortcut for uniform exit behavior
        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._esc_shortcut.activated.connect(self._handle_escape)

        # Central widget
        central = QWidget(self)
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # --- Image display area ---
        self.scroll_area = QScrollArea(central)
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # don't steal keyboard focus

        self.image_label = QLabel(central)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.image_label.setMinimumSize(1, 1)
        self.scroll_area.setWidget(self.image_label)

        layout.addWidget(self.scroll_area, 1)

        # --- Bottom bar ---
        bottom_layout = QHBoxLayout()
        bottom_layout.setContentsMargins(*insets("md", "xs"))

        self.prev_btn = QPushButton("◀ " + tr("Prev"), central)
        self.prev_btn.clicked.connect(self._prev_image)
        self.prev_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        self.next_btn = QPushButton(tr("Next") + " ▶", central)
        self.next_btn.clicked.connect(self._next_image)
        self.next_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        self.info_label = QLabel(central)
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.zoom_out_btn = QPushButton(tr("Zoom Out"), central)
        self.zoom_out_btn.clicked.connect(lambda: self._set_zoom(self._zoom / self.ZOOM_STEP))
        self.zoom_out_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        self.zoom_in_btn = QPushButton(tr("Zoom In"), central)
        self.zoom_in_btn.clicked.connect(lambda: self._set_zoom(self._zoom * self.ZOOM_STEP))
        self.zoom_in_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        self.fit_btn = QPushButton(tr("Fit"), central)
        self.fit_btn.clicked.connect(self._fit_to_window)
        self.fit_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        self.actual_btn = QPushButton(tr("1:1"), central)
        self.actual_btn.clicked.connect(lambda: self._set_zoom(1.0))
        self.actual_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        self.close_btn = QPushButton(tr("Close"), central)
        self.close_btn.clicked.connect(self.close)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        bottom_layout.addWidget(self.prev_btn)
        bottom_layout.addWidget(self.info_label, 1)
        bottom_layout.addWidget(self.next_btn)
        bottom_layout.addWidget(self.zoom_out_btn)
        bottom_layout.addWidget(self.zoom_in_btn)
        bottom_layout.addWidget(self.fit_btn)
        bottom_layout.addWidget(self.actual_btn)
        bottom_layout.addWidget(self.close_btn)

        bottom_widget = QWidget(central)
        bottom_widget.setLayout(bottom_layout)
        layout.addWidget(bottom_widget)

        # The window itself must receive all key events.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        # Install event filter on ALL child widgets so arrow keys are always
        # intercepted by the window — QScrollArea would otherwise use them for
        # scrolling, preventing image navigation.
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

        # Apply viewer settings
        self._apply_viewer_settings()

        # Load the initial image
        self._load_current()

    def _apply_viewer_settings(self) -> None:
        """Apply viewer settings from configuration."""
        try:
            from ..core.config import Config
            cfg = Config()
        except Exception:
            cfg = None

        if cfg is None:
            self._image_stretch = False
            self._image_stretch_only_large = True
            self._image_exif_rotate = True
            self._image_show_transparency = False
            self._image_center = True
            return

        self._image_stretch = bool(cfg.get("viewer", "image_stretch", default=False))
        self._image_stretch_only_large = bool(cfg.get("viewer", "image_stretch_only_large", default=True))
        self._image_exif_rotate = bool(cfg.get("viewer", "image_exif_rotate", default=True))
        self._image_show_transparency = bool(cfg.get("viewer", "image_show_transparency", default=False))
        self._image_center = bool(cfg.get("viewer", "image_center", default=True))

        align = (
            Qt.AlignmentFlag.AlignCenter
            if self._image_center
            else (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        )
        self.image_label.setAlignment(align)
        self.scroll_area.setAlignment(align)

        if self._image_show_transparency:
            pm = QPixmap(16, 16)
            pm.fill(QColor(240, 240, 240))
            p = QPainter(pm)
            p.fillRect(0, 0, 8, 8, QColor(200, 200, 200))
            p.fillRect(8, 8, 8, 8, QColor(200, 200, 200))
            p.end()
            palette = self.scroll_area.viewport().palette()
            palette.setBrush(QPalette.ColorRole.Window, QBrush(pm))
            self.scroll_area.viewport().setPalette(palette)
            self.scroll_area.viewport().setAutoFillBackground(True)
        else:
            self.scroll_area.viewport().setAutoFillBackground(False)

    # -- image loading --------------------------------------------------------

    def _show_load_error(self, path: str) -> None:
        self._pixmap = QPixmap()
        self._load_error = True
        self.image_label.clear()
        self.image_label.setScaledContents(False)
        self.image_label.setMinimumSize(1, 1)
        self.image_label.setMaximumSize(16777215, 16777215)
        self.image_label.setWordWrap(True)
        self.image_label.setText(safe_tr("Cannot load image:\n%s", path))
        self.image_label.adjustSize()

    def _load_current(self) -> None:
        """Load the image at ``self._current_idx``."""
        if not self._image_list:
            return
        self._current_idx = max(0, min(self._current_idx, len(self._image_list) - 1))
        path = self._image_list[self._current_idx]
        self.filepath = path
        self._load_error = False
        self.setWindowTitle(safe_tr("Image View — %s", os.path.basename(path)))

        if hasattr(self, '_movie') and self._movie:
            self._movie.stop()
            self.image_label.clear()
            self._movie.deleteLater()
            self._movie = None

        is_special = False
        try:
            st = os.stat(path)
            if not stat.S_ISREG(st.st_mode):
                is_special = True
        except OSError:  # Unknown file type: let the loader report its own error.
            pass

        if is_special:
            self._show_load_error(path)
            self._update_info()
            return

        reader = QImageReader(path)
        exif_rotate = getattr(self, "_image_exif_rotate", True)
        reader.setAutoTransform(exif_rotate)
        if reader.supportsAnimation():
            self.image_label.clear()
            self.image_label.setScaledContents(False)
            self.image_label.setMinimumSize(1, 1)
            self.image_label.setMaximumSize(16777215, 16777215)
            self._movie = QMovie(path)
            self._movie_original_size = QSize()
            self._movie.frameChanged.connect(self._on_movie_frame)
            self.image_label.setMovie(self._movie)
            self._movie.start()
            self._pixmap = QPixmap()
            self._auto_fit = True
        else:
            img = reader.read()
            if img.isNull():
                self._show_load_error(path)
            else:
                self.image_label.setWordWrap(False)
                self._pixmap = QPixmap.fromImage(img)
                # Always re-enable auto-fit when loading a new image
                self._auto_fit = True
                self._fit_to_window()

        self._update_info()

    def _on_movie_frame(self, frame_number: int) -> None:
        if frame_number == 0 and hasattr(self, '_movie') and self._movie:
            if not hasattr(self, '_movie_original_size') or self._movie_original_size.isEmpty():
                self._movie_original_size = self._movie.currentPixmap().size()
                if self._auto_fit:
                    self._fit_to_window()
                else:
                    self._set_zoom(self._zoom)
        # Update info if size changed
        self._update_info()

    def _update_info(self) -> None:
        total = len(self._image_list)
        cur = self._current_idx + 1 if total else 0
        name = os.path.basename(self.filepath) if self.filepath else ""
        if hasattr(self, '_movie') and self._movie and hasattr(self, '_movie_original_size') and not self._movie_original_size.isEmpty():
            w = self._movie_original_size.width()
            h = self._movie_original_size.height()
        else:
            w = self._pixmap.width() if not self._pixmap.isNull() else 0
            h = self._pixmap.height() if not self._pixmap.isNull() else 0
        zoom_pct = int(self._zoom * 100)
        self.info_label.setText(
            f"{cur}/{total}  —  {name}  —  {w}×{h}  —  {zoom_pct}%"
        )

    # -- zoom -----------------------------------------------------------------

    def _set_zoom(self, factor: float) -> None:
        factor = max(self.MIN_ZOOM, min(self.MAX_ZOOM, factor))
        self._zoom = factor

        if hasattr(self, '_movie') and self._movie:
            if hasattr(self, '_movie_original_size') and not self._movie_original_size.isEmpty():
                scaled_size = QSize(
                    max(1, int(self._movie_original_size.width() * factor)),
                    max(1, int(self._movie_original_size.height() * factor))
                )
                self.image_label.setScaledContents(True)
                self.image_label.setFixedSize(scaled_size)
            self._update_info()
            return

        if self._pixmap.isNull():
            return
            
        self.image_label.setScaledContents(False)
        self.image_label.setMinimumSize(1, 1)
        self.image_label.setMaximumSize(16777215, 16777215) # QWIDGETSIZE_MAX
        scaled = self._pixmap.scaled(
            max(1, int(self._pixmap.width() * factor)),
            max(1, int(self._pixmap.height() * factor)),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.image_label.setPixmap(scaled)
        self.image_label.resize(scaled.size())
        self._update_info()

    def _fit_to_window(self) -> None:
        if hasattr(self, '_movie') and self._movie:
            if not hasattr(self, '_movie_original_size') or self._movie_original_size.isEmpty():
                return
            pw = self._movie_original_size.width()
            ph = self._movie_original_size.height()
        else:
            if self._pixmap.isNull():
                return
            pw = self._pixmap.width()
            ph = self._pixmap.height()
            
        avail = QSize(
            self.scroll_area.viewport().width() - 20,
            self.scroll_area.viewport().height() - 20,
        )
        if pw == 0 or ph == 0:
            return
        if pw <= avail.width() and ph <= avail.height():
            if getattr(self, "_image_stretch", False):
                sx = avail.width() / pw
                sy = avail.height() / ph
                self._set_zoom(min(sx, sy))
            else:
                self._set_zoom(1.0)
            return

        if getattr(self, "_image_stretch", False) or getattr(self, "_image_stretch_only_large", True):
            sx = avail.width() / pw
            sy = avail.height() / ph
            self._set_zoom(min(sx, sy))
        else:
            self._set_zoom(1.0)

    # -- navigation -----------------------------------------------------------

    def _next_image(self) -> None:
        if len(self._image_list) <= 1:
            return
        self._current_idx = (self._current_idx + 1) % len(self._image_list)
        self._load_current()

    def _prev_image(self) -> None:
        if len(self._image_list) <= 1:
            return
        self._current_idx = (self._current_idx - 1) % len(self._image_list)
        self._load_current()

    # -- keyboard -------------------------------------------------------------

    def _handle_escape(self) -> None:
        """Handle ESC key globally to close image viewer."""
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mod = event.modifiers()

        if key in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            self._next_image()
            event.accept()
            return

        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_PageUp):
            self._prev_image()
            event.accept()
            return

        if key == Qt.Key.Key_Escape:
            self._handle_escape()
            event.accept()
            return

        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self._auto_fit = False
            self._set_zoom(self._zoom * self.ZOOM_STEP)
            event.accept()
            return

        if key == Qt.Key.Key_Minus:
            self._auto_fit = False
            self._set_zoom(self._zoom / self.ZOOM_STEP)
            event.accept()
            return

        if key == Qt.Key.Key_0:
            if mod & Qt.KeyboardModifier.ControlModifier:
                self._auto_fit = True
                self._fit_to_window()
            else:
                self._auto_fit = False
                self._set_zoom(1.0)
            event.accept()
            return

        # Ctrl+wheel zoom is handled in wheelEvent
        super().keyPressEvent(event)

    # -- mouse wheel zoom ----------------------------------------------------

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self._auto_fit = False
                self._set_zoom(self._zoom * self.ZOOM_STEP)
            elif delta < 0:
                self._auto_fit = False
                self._set_zoom(self._zoom / self.ZOOM_STEP)
            event.accept()
            return
        super().wheelEvent(event)

    # -- window resize --------------------------------------------------------

    def showEvent(self, event) -> None:
        """After the window is shown, grab focus and refit the image."""
        super().showEvent(event)
        from .accessibility import apply_accessibility
        apply_accessibility(self)
        self.setFocus()
        QTimer.singleShot(0, self._do_auto_fit)

    def _do_auto_fit(self) -> None:
        """Perform auto-fit if the flag is still set."""
        if self._auto_fit:
            has_static = not self._pixmap.isNull()
            has_movie = hasattr(self, '_movie') and self._movie and hasattr(self, '_movie_original_size') and not self._movie_original_size.isEmpty()
            if has_static or has_movie:
                self._fit_to_window()

    def resizeEvent(self, event) -> None:
        """Auto-refit the image when the window is resized."""
        super().resizeEvent(event)
        self._do_auto_fit()

    # -- event filter for child widgets ---------------------------------------

    def eventFilter(self, obj, event: QEvent) -> bool:
        """Intercept arrow key events from child widgets so they always navigate images."""
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (
                Qt.Key.Key_Left, Qt.Key.Key_Right,
                Qt.Key.Key_Up, Qt.Key.Key_Down,
                Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
                Qt.Key.Key_Space,
                Qt.Key.Key_Plus, Qt.Key.Key_Minus, Qt.Key.Key_Equal,
                Qt.Key.Key_0,
            ):
                self.keyPressEvent(event)
                return True  # consume — don't let the child process it
        return super().eventFilter(obj, event)

    def retranslate_ui(self, lang: str | None = None) -> None:
        self.setWindowTitle(safe_tr("Image View — %s", os.path.basename(self.filepath)))
        self.prev_btn.setText("◀ " + tr("Prev"))
        self.next_btn.setText(tr("Next") + " ▶")
        self.zoom_out_btn.setText(tr("Zoom Out"))
        self.zoom_in_btn.setText(tr("Zoom In"))
        self.fit_btn.setText(tr("Fit"))
        self.actual_btn.setText(tr("1:1"))
        self.close_btn.setText(tr("Close"))
        if getattr(self, "_load_error", False):
            self.image_label.setText(safe_tr("Cannot load image:\n%s", self.filepath))
            self.image_label.adjustSize()
        self._update_info()

    def _disconnect_i18n(self) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if callable(unsub):
            try:
                unsub()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Failed to unsubscribe i18n listener: %s", exc)
            self._unsubscribe_i18n = None

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self._disconnect_i18n()
        return super().event(event)

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        if not event.isAccepted():
            return

        self._disconnect_i18n()
        movie = getattr(self, "_movie", None)
        if movie is not None:
            movie.stop()
        # QLabel independently retains its displayed pixmap or movie binding.
        self.image_label.clear()
        self._pixmap = QPixmap()
        if movie is not None:
            self._movie = None
            movie.deleteLater()
        self.closed.emit()
