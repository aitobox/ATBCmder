"""
Automated Demo Recording and Showcase Script for ATBCmder.

Drives the interactive onboarding tutorial alongside real file operations
(copy, thumbnails, F3 viewer, F4 editor, dual panels) inside a 1080p sandboxed
environment for screen recording and promotional video editing.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

DEMO_ARTIFACT_NAMES = {
    "demo_project",
    "ATBCmderScreenshot.zip",
}


class DemoHUDOverlay(QWidget):
    """
    Non-blocking transparent HUD overlay displaying:
    1. Pre-recording countdown in the center of the window.
    2. Subtle top-right recording / paused badge.
    """

    def __init__(self, parent: QWidget | None = None, lang: str = "en") -> None:
        super().__init__(parent)
        self._lang: str = lang
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._countdown_remaining: int = 0
        self._on_countdown_finished: Optional[Callable[[], None]] = None
        self._countdown_timer: QTimer = QTimer(self)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)

        self._is_paused: bool = False
        self._status_text: str = ""
        self._current_action_title: str = ""
        self._current_action_shortcut: Optional[str] = None

        if parent:
            self.setGeometry(parent.rect())
            parent.installEventFilter(self)

        self.hide()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parent() and event.type() == QEvent.Type.Resize:
            if isinstance(self.parent(), QWidget):
                self.setGeometry(self.parent().rect())
        return super().eventFilter(watched, event)

    def start_countdown(
        self,
        seconds: int = 5,
        on_finished: Optional[Callable[[], None]] = None,
        tick_ms: int = 1000,
    ) -> None:
        """Start the countdown timer, rendering on-screen digits before callback."""
        if seconds <= 0:
            if on_finished:
                on_finished()
            return

        self._countdown_remaining = seconds
        self._on_countdown_finished = on_finished
        self.show()
        self.raise_()
        self.update()
        self._countdown_timer.start(tick_ms)

    def _on_countdown_tick(self) -> None:
        self._countdown_remaining -= 1
        if self._countdown_remaining <= 0:
            self._countdown_timer.stop()
            if not self._is_paused and not self._current_action_title:
                self.hide()
            self.update()
            if self._on_countdown_finished:
                cb = self._on_countdown_finished
                self._on_countdown_finished = None
                cb()
        else:
            self.update()

    def set_paused(self, paused: bool) -> None:
        """Toggle paused state and display pause pill badge."""
        self._is_paused = paused
        if paused:
            self.show()
            self.raise_()
        elif self._countdown_remaining <= 0 and not self._current_action_title:
            self.hide()
        self.update()

    def set_status_text(self, text: str) -> None:
        self._status_text = text
        self.update()

    def set_current_action(self, title: str, shortcut: Optional[str] = None) -> None:
        """Update floating action ticker banner."""
        self._current_action_title = title
        self._current_action_shortcut = shortcut
        if title:
            self.show()
            self.raise_()
        elif not self._is_paused and self._countdown_remaining <= 0:
            self.hide()
        self.update()

    def paintEvent(self, event: QEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        is_zh = self._lang == "zh_CN"

        # 1. Paint center countdown card if active
        if self._countdown_remaining > 0:
            center_x = self.width() // 2
            center_y = self.height() // 2
            card_w = 440 if not is_zh else 400
            card_h = 240
            card_rect = QRect(center_x - card_w // 2, center_y - card_h // 2, card_w, card_h)

            # Dark translucent card background
            painter.setPen(QPen(QColor(255, 255, 255, 50), 2))
            painter.setBrush(QBrush(QColor(15, 23, 42, 220)))  # slate-900 with alpha
            painter.drawRoundedRect(card_rect, 16, 16)

            # Subtitle
            painter.setPen(QPen(QColor(148, 163, 184, 240)))  # slate-400
            font_sub = QFont()
            font_sub.setPointSize(16)
            font_sub.setBold(True)
            painter.setFont(font_sub)
            sub_text = "准备录制 · 即将开拍" if is_zh else "Ready to Record · Starting Soon"
            painter.drawText(
                QRect(card_rect.left(), card_rect.top() + 30, card_w, 36),
                Qt.AlignmentFlag.AlignCenter,
                sub_text,
            )

            # Big countdown digit
            painter.setPen(QPen(QColor(56, 189, 248, 255)))  # sky-400
            font_digit = QFont()
            font_digit.setPointSize(68)
            font_digit.setBold(True)
            painter.setFont(font_digit)
            painter.drawText(
                QRect(card_rect.left(), card_rect.top() + 75, card_w, 110),
                Qt.AlignmentFlag.AlignCenter,
                str(self._countdown_remaining),
            )

            # Bottom hint
            painter.setPen(QPen(QColor(100, 116, 139, 200)))
            font_hint = QFont()
            font_hint.setPointSize(12)
            painter.setFont(font_hint)
            hint_text = "请在录屏软件中开启录制" if is_zh else "Start screen recording in your capture app"
            painter.drawText(
                QRect(card_rect.left(), card_rect.bottom() - 35, card_w, 25),
                Qt.AlignmentFlag.AlignCenter,
                hint_text,
            )

        # 2. Paint floating action ticker banner (top-center capsule)
        if self._current_action_title and self._countdown_remaining <= 0:
            font_title = QFont()
            font_title.setPointSize(13)
            font_title.setBold(True)
            painter.setFont(font_title)

            metrics = painter.fontMetrics()
            text_width = metrics.horizontalAdvance(self._current_action_title)

            shortcut_w = 0
            if self._current_action_shortcut:
                shortcut_w = metrics.horizontalAdvance(self._current_action_shortcut) + 20

            pill_w = max(260, text_width + shortcut_w + 64)
            pill_h = 40
            pill_x = (self.width() - pill_w) // 2
            pill_y = 16
            pill_rect = QRect(pill_x, pill_y, pill_w, pill_h)

            # Translucent dark rounded pill background with sky-blue border
            painter.setPen(QPen(QColor(56, 189, 248, 160), 1.5))
            painter.setBrush(QBrush(QColor(15, 23, 42, 230)))
            painter.drawRoundedRect(pill_rect, 20, 20)

            # Glowing action dot
            dot_rect = QRect(pill_x + 14, pill_y + 15, 10, 10)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(34, 197, 94)))  # green-500
            painter.drawEllipse(dot_rect)

            # Action title text
            painter.setPen(QPen(QColor(241, 245, 249)))
            painter.setFont(font_title)
            painter.drawText(
                QRect(pill_x + 32, pill_y, text_width + 10, pill_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self._current_action_title,
            )

            # Keyboard shortcut key badge if present
            if self._current_action_shortcut:
                badge_x = pill_x + pill_w - shortcut_w - 12
                key_rect = QRect(badge_x, pill_y + 8, shortcut_w, 24)
                painter.setPen(QPen(QColor(148, 163, 184, 140), 1))
                painter.setBrush(QBrush(QColor(51, 65, 85, 220)))  # slate-700
                painter.drawRoundedRect(key_rect, 6, 6)

                painter.setPen(QPen(QColor(56, 189, 248)))  # sky-400
                font_key = QFont()
                font_key.setPointSize(11)
                font_key.setBold(True)
                painter.setFont(font_key)
                painter.drawText(
                    key_rect,
                    Qt.AlignmentFlag.AlignCenter,
                    self._current_action_shortcut,
                )

        # 3. Paint paused badge if paused
        if self._is_paused:
            badge_text = (
                self._status_text
                if self._status_text
                else ("⏸ 录制已暂停 (按空格继续)" if is_zh else "⏸ Paused (Press Space to Resume)")
            )
            badge_w = 300 if not is_zh else 260
            badge_h = 40
            badge_rect = QRect(self.width() - badge_w - 24, 16, badge_w, badge_h)

            painter.setPen(QPen(QColor(239, 68, 68, 180), 1.5))  # red-500 border
            painter.setBrush(QBrush(QColor(30, 41, 59, 230)))
            painter.drawRoundedRect(badge_rect, 20, 20)

            painter.setPen(QPen(QColor(248, 113, 113)))
            font_badge = QFont()
            font_badge.setPointSize(13)
            font_badge.setBold(True)
            painter.setFont(font_badge)
            painter.drawText(
                badge_rect,
                Qt.AlignmentFlag.AlignCenter,
                badge_text,
            )


from dataclasses import dataclass
import time


@dataclass
class DemoAction:
    """Atomic step in the demo recording timeline."""
    name: str
    dwell_ms: int
    action_fn: Callable[[], None]
    banner_title: str = ""
    banner_shortcut: Optional[str] = None


class DemoDirector(QObject):
    """
    Choreography coordinator that executes actions sequentially with
    configurable speed multiplier and interactive pause/resume/abort controls.
    """

    def __init__(
        self,
        main_window: Optional[QWidget] = None,
        speed: float = 1.0,
        hud: Optional[DemoHUDOverlay] = None,
        parent: Optional[QObject] = None,
        auto_exit: bool = False,
    ) -> None:
        super().__init__(parent or main_window)
        self.main_window = main_window
        self.speed = max(0.01, speed)
        self.hud = hud
        self.auto_exit: bool = auto_exit

        self._queue: list[DemoAction] = []
        self._current_idx: int = -1
        self._is_running: bool = False
        self._is_paused: bool = False
        self._is_finished: bool = False

        self._step_timer: QTimer = QTimer(self)
        self._step_timer.setSingleShot(True)
        self._step_timer.timeout.connect(self._run_next_action)

        self._pending_dwell_ms: int = 0
        self._step_start_time: float = 0.0

        if main_window:
            main_window.installEventFilter(self)

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    @property
    def is_finished(self) -> bool:
        return self._is_finished

    def add_action(
        self,
        name: str,
        dwell_ms: int,
        fn: Callable[[], None],
        banner_title: str = "",
        banner_shortcut: Optional[str] = None,
    ) -> None:
        """Register a timed action in the queue with optional HUD banner text."""
        self._queue.append(
            DemoAction(
                name=name,
                dwell_ms=dwell_ms,
                action_fn=fn,
                banner_title=banner_title,
                banner_shortcut=banner_shortcut,
            )
        )

    def start(self) -> None:
        """Begin queue execution from the first action."""
        if not self._queue:
            self._is_finished = True
            return
        self._is_running = True
        self._is_paused = False
        self._is_finished = False
        self._current_idx = -1
        self._run_next_action()

    def toggle_pause(self) -> None:
        """Toggle pause/resume state."""
        if not self._is_running or self._is_finished:
            return
        self._is_paused = not self._is_paused
        if self.hud:
            self.hud.set_paused(self._is_paused)

        now = time.time()
        if self._is_paused:
            elapsed_ms = int((now - self._step_start_time) * 1000)
            self._pending_dwell_ms = max(0, self._pending_dwell_ms - elapsed_ms)
            self._step_timer.stop()
        else:
            self._step_start_time = now
            scaled_ms = max(10, int(self._pending_dwell_ms))
            self._step_timer.start(scaled_ms)

    def abort(self) -> None:
        """Abort the demo and close the main window."""
        self._is_running = False
        self._step_timer.stop()
        if self.main_window:
            self.main_window.close()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            from PySide6.QtGui import QKeyEvent
            if isinstance(event, QKeyEvent):
                if event.key() == Qt.Key.Key_Space:
                    self.toggle_pause()
                    return True
                elif event.key() == Qt.Key.Key_Escape:
                    self.abort()
                    return True
        return super().eventFilter(watched, event)

    def _run_next_action(self) -> None:
        if self._is_paused:
            return
        self._current_idx += 1
        if self._current_idx >= len(self._queue):
            self._is_running = False
            self._is_finished = True
            if self.auto_exit and self.main_window:
                delay = max(400, int(1500 / self.speed))
                QTimer.singleShot(delay, self.main_window.close)
            return

        action = self._queue[self._current_idx]
        if self.hud:
            banner_text = action.banner_title if action.banner_title else action.name
            self.hud.set_current_action(banner_text, action.banner_shortcut)

        try:
            action.action_fn()
        except Exception as e:
            print(f"[Demo] Error executing action '{action.name}': {e}")

        scaled_ms = max(10, int(action.dwell_ms / self.speed))
        self._pending_dwell_ms = scaled_ms
        self._step_start_time = time.time()
        self._step_timer.start(scaled_ms)


def select_entry_by_name(panel, name: str) -> bool:
    """Highlight and select entry matching name in panel table/view."""
    model = panel.current_model()
    view = panel.current_view()
    if not model or not view:
        return False
    for r in range(model.rowCount()):
        entry = model.entry_at(r)
        if entry and entry.name == name:
            idx = model.index(r, 0)
            view.setCurrentIndex(idx)
            view.selectRow(r)
            return True
    return False


def get_tutorial_engine(window):
    """Retrieve or initialize the TutorialEngine on MainWindow."""
    engine = getattr(window, "_tutorial_engine", None)
    if engine is None:
        engine = getattr(window, "tutorial_engine", None)
    if engine is None:
        try:
            from atbcmder.ui.tutorial.tutorial_engine import TutorialEngine
            engine = TutorialEngine(window)
            if hasattr(window, "command_executed"):
                window.command_executed.connect(engine.handle_command_executed)
            window._tutorial_engine = engine
        except Exception as e:
            logger.warning("Failed to initialize TutorialEngine: %s", e)
            return None
    try:
        window.tutorial_engine = engine
    except Exception:
        pass
    return engine


def show_tutorial_step(window, step_id: str) -> None:
    """Show the specific onboarding tutorial step in overlay."""
    engine = get_tutorial_engine(window)
    if not engine:
        return
    for i, step in enumerate(engine._steps):
        if step.id == step_id:
            engine.current_index = i
            engine.is_running = True
            engine._show_step(i)
            break
    hud = getattr(window, "_demo_hud", None)
    if hud and hasattr(hud, "isVisible") and hud.isVisible():
        hud.raise_()


_FIXTURE_CACHE: dict[str, str] = {}


def _resolve_preview_target(base_dir: str, subpath: str, fallback_ext: str | None = None) -> str | None:
    """
    Resolve target preview file path.
    1. If os.path.join(base_dir, subpath) exists, return it.
    2. Fallback to existing repository resources or test fixtures.
    3. Generate a lightweight, valid fallback file in cache directory so demo/tests pass reliably.
    """
    candidate = os.path.join(base_dir, subpath)
    if os.path.isfile(candidate):
        return candidate

    ext = fallback_ext or os.path.splitext(subpath)[1].lower()
    if ext in _FIXTURE_CACHE and os.path.isfile(_FIXTURE_CACHE[ext]):
        return _FIXTURE_CACHE[ext]

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    # 1. Look for known repository files
    if ext in (".sh", ".bash"):
        sh_path = os.path.join(repo_root, "scripts", "ATBCmder_py.sh")
        if os.path.isfile(sh_path):
            _FIXTURE_CACHE[ext] = sh_path
            return sh_path
    elif ext in (".xml",):
        xml_path = os.path.join(repo_root, "src", "atbcmder", "resources", "default_config.xml")
        if os.path.isfile(xml_path):
            _FIXTURE_CACHE[ext] = xml_path
            return xml_path
    elif ext in (".png", ".jpg", ".jpeg"):
        png_path = os.path.join(repo_root, "src", "atbcmder", "resources", "icons", "tray_icon.png")
        if os.path.isfile(png_path):
            _FIXTURE_CACHE[ext] = png_path
            return png_path

    # 2. Generate a valid, lightweight sample fixture in temp dir
    import tempfile
    fixtures_dir = os.path.join(tempfile.gettempdir(), "atbcmder_demo_fixtures")
    os.makedirs(fixtures_dir, exist_ok=True)
    basename = os.path.basename(subpath) or f"sample{ext}"
    sample_file = os.path.join(fixtures_dir, basename)

    if os.path.isfile(sample_file):
        _FIXTURE_CACHE[ext] = sample_file
        return sample_file

    try:
        if ext in (".jpg", ".jpeg", ".png"):
            from PySide6.QtGui import QImage, QColor
            img = QImage(200, 200, QImage.Format.Format_RGB32)
            img.fill(QColor(40, 120, 200))
            img.save(sample_file)
        elif ext == ".pdf":
            with open(sample_file, "wb") as f:
                f.write(
                    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj "
                    b"2 0 obj<</Type/Pages/Count 0/Kids[]>>endobj\n"
                    b"xref\n0 3\n0000000000 65535 f \n0000000009 00000 n \n"
                    b"0000000052 00000 n \ntrailer<</Size 3/Root 1 0 R>>\n"
                    b"startxref\n108\n%%EOF\n"
                )
        elif ext == ".epub":
            package = (
                '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
                '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                "<dc:title>Demo Showcase EPUB</dc:title><dc:language>en</dc:language></metadata>"
                '<manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                '<spine><itemref idref="c1"/></spine></package>'
            )
            with zipfile.ZipFile(sample_file, "w") as book:
                book.writestr("mimetype", "application/epub+zip")
                book.writestr("META-INF/container.xml", (
                    '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles>'
                    '<rootfile full-path="content.opf" media-type="application/oebps-package+xml"/>'
                    "</rootfiles></container>"
                ))
                book.writestr("content.opf", package)
                book.writestr("c1.xhtml", (
                    '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Chapter 1</title></head>'
                    "<body><h1>Sample EPUB</h1><p>Demo showcase content</p></body></html>"
                ))
        elif ext in (".xlsx", ".xls"):
            try:
                import openpyxl
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Showcase"
                ws.append(["Item", "Category", "Rating"])
                ws.append(["Surface Pro X", "Hardware", 4.8])
                ws.append(["Animal Farm", "Book", 5.0])
                wb.save(sample_file)
            except Exception:
                with open(sample_file, "wb") as f:
                    f.write(b"dummy xlsx")
        elif ext in (".mp3", ".wav"):
            import wave, struct
            wav_path = os.path.splitext(sample_file)[0] + ".wav"
            with wave.open(wav_path, "w") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(22050)
                w.writeframes(struct.pack("<h", 0) * 2000)
            sample_file = wav_path
        elif ext == ".mp4":
            with open(sample_file, "wb") as f:
                f.write(b"\x00\x00\x00 ftypisom\x00\x00\x02\x00isomiso2mp41\x00\x00\x00\x08free")
        elif ext == ".xml":
            with open(sample_file, "w", encoding="utf-8") as f:
                f.write('<?xml version="1.0" encoding="utf-8"?>\n<demo><viewer title="Universal File Viewer" format="xml"/></demo>\n')
        elif ext in (".sh", ".bash"):
            with open(sample_file, "w", encoding="utf-8") as f:
                f.write('#!/bin/bash\n# ATBCmder Showcase Shell Script\necho "Universal Viewer Multi-Format"\n')
        else:
            with open(sample_file, "w", encoding="utf-8") as f:
                f.write(f"Sample preview content for {ext}\n")

        _FIXTURE_CACHE[ext] = sample_file
        return sample_file
    except Exception as e:
        print(f"[Demo] Warning: Could not generate fixture for {subpath}: {e}")
        return None


_resolve_demo_file = _resolve_preview_target


def open_preview_dialog(window, filepath: str) -> QWidget | None:
    """Open a preview viewer dialog for filepath non-modally and track it on window."""
    if not filepath or not os.path.exists(filepath):
        return None

    try:
        from atbcmder.core.config import Config
        cfg = Config()
        if not cfg.get("viewer", "force_epub_reader", default=None):
            cfg.set("viewer", "force_epub_reader", "simple")

        from atbcmder.ui.universal_viewer import UniversalViewerDialog
        dlg = UniversalViewerDialog(filepath, parent=window)
        if hasattr(window, "_show_viewer"):
            window._show_viewer(dlg)
        else:
            dlg.show()
            if not hasattr(window, "_open_viewers") or not isinstance(getattr(window, "_open_viewers"), list):
                window._open_viewers = []
            window._open_viewers.append(dlg)

        hud = getattr(window, "_demo_hud", None)
        if hud and hasattr(hud, "isVisible") and hud.isVisible():
            hud.raise_()
        return dlg
    except Exception as e:
        print(f"[Demo] Error opening preview for {filepath}: {e}")
        return None


def open_sync_dialog(window, left_dir: str, right_dir: str) -> QWidget | None:
    """Open a Directory Synchronization dialog non-modally and track it on window."""
    try:
        from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog
        dlg = SyncDirsDialog(left_dir, right_dir, parent=window)
        dlg.show()
        if not hasattr(window, "_open_viewers") or not isinstance(getattr(window, "_open_viewers"), list):
            window._open_viewers = []
        window._open_viewers.append(dlg)

        hud = getattr(window, "_demo_hud", None)
        if hud and hasattr(hud, "isVisible") and hud.isVisible():
            hud.raise_()
        return dlg
    except Exception as e:
        print(f"[Demo] Error opening sync dialog for {left_dir} and {right_dir}: {e}")
        return None


def open_multi_rename_dialog(window, filepaths: list[str]) -> QWidget | None:
    """Open a Multi-Rename dialog non-modally and track it on window."""
    try:
        from atbcmder.ui.multi_rename import MultiRenameDialog
        dlg = MultiRenameDialog(filepaths, parent=window)
        dlg.show()
        if not hasattr(window, "_open_viewers") or not isinstance(getattr(window, "_open_viewers"), list):
            window._open_viewers = []
        window._open_viewers.append(dlg)

        hud = getattr(window, "_demo_hud", None)
        if hud and hasattr(hud, "isVisible") and hud.isVisible():
            hud.raise_()
        return dlg
    except Exception as e:
        print(f"[Demo] Error opening multi-rename dialog: {e}")
        return None


def ensure_demo_zip_archive(target_dir: str) -> str:
    """
    Ensure ATBCmderScreenshot.zip exists in target_dir.
    If absent, create a valid demo ZIP archive with representative files.
    """
    zip_path = os.path.join(target_dir, "ATBCmderScreenshot.zip")
    if os.path.isfile(zip_path):
        return zip_path

    os.makedirs(target_dir, exist_ok=True)
    import zipfile
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("screenshot_01.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")
        zf.writestr("screenshot_02.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")
        zf.writestr("release_notes.txt", "ATBCmder Dual-Panel File Manager Archive VFS Demo\n")
    return zip_path


def close_dialogs(window) -> None:
    """Close any open viewer or editor dialogs."""
    open_viewers = getattr(window, "_open_viewers", None)
    if isinstance(open_viewers, list):
        while open_viewers:
            v = open_viewers.pop()
            try:
                v.close()
            except Exception:
                pass

    open_editors = getattr(window, "_open_editors", None)
    if isinstance(open_editors, list):
        while open_editors:
            e = open_editors.pop()
            try:
                e.close()
            except Exception:
                pass

    audio_player = getattr(window, "_active_audio_player", None)
    if audio_player:
        try:
            audio_player.close()
        except Exception:
            pass
        window._active_audio_player = None

    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app:
            for widget in app.topLevelWidgets():
                if widget is not window and hasattr(widget, "isVisible") and widget.isVisible():
                    cls_name = widget.__class__.__name__
                    if any(k in cls_name for k in ("Viewer", "Editor", "AudioPlayer", "Dialog")):
                        try:
                            widget.close()
                        except Exception:
                            pass
    except Exception:
        pass


def build_curriculum(
    director: DemoDirector,
    window,
    left_path: str,
    right_path: str,
    act_filter: Optional[int] = None,
) -> None:
    """
    Construct the sequential queue of storyboard actions across 7 acts.
    """
    from atbcmder.core.cmd_registry import get_registry
    from PySide6.QtWidgets import QApplication

    reg = get_registry()
    is_zh = getattr(getattr(director, "hud", None), "_lang", "en") == "zh_CN"

    def run_act_1():
        director.add_action(
            "Act 1.1: Dual Panel Overview",
            2200,
            lambda: show_tutorial_step(window, "dual_panel_intro"),
            banner_title="Dual-Panel Source & Target Overview" if not is_zh else "双面板源与目标概览",
        )
        director.add_action(
            "Act 1.2: Switch Panel Step",
            1200,
            lambda: show_tutorial_step(window, "dual_panel_switch"),
            banner_title="Switch Active Panel" if not is_zh else "切换活动焦点面板",
            banner_shortcut="Tab",
        )
        director.add_action(
            "Act 1.3: Switch to Right Panel",
            1800,
            lambda: reg.execute("cm_SwitchPanel"),
            banner_title="Focus Switched to Right Panel" if not is_zh else "焦点已切换至右面板",
            banner_shortcut="Tab",
        )
        director.add_action(
            "Act 1.4: Switch back to Left Panel",
            1000,
            lambda: reg.execute("cm_SwitchPanel"),
            banner_title="Focus Returned to Left Panel" if not is_zh else "焦点切回左面板",
            banner_shortcut="Tab",
        )

    def run_act_2():
        director.add_action(
            "Act 2.1: File Ops MkDir Step",
            1500,
            lambda: show_tutorial_step(window, "file_ops_mkdir"),
            banner_title="Create New Directory" if not is_zh else "新建文件夹",
            banner_shortcut="F7",
        )
        def _do_mkdir():
            os.makedirs(os.path.join(right_path, "demo_project"), exist_ok=True)
            window.right_panel.current_model().refresh()
            select_entry_by_name(window.right_panel, "demo_project")
        director.add_action(
            "Act 2.2: Perform Live MkDir in Right Panel",
            1800,
            _do_mkdir,
            banner_title="Created 'demo_project' Folder" if not is_zh else "已创建 demo_project 演示目录",
        )
        def _prepare_copy():
            if hasattr(window, "_set_active_panel"):
                window._set_active_panel(window.left_panel)
            if hasattr(window.left_panel, "setFocus"):
                window.left_panel.setFocus()
            show_tutorial_step(window, "file_ops_copy")

        director.add_action(
            "Act 2.3: File Ops Copy Step",
            1500,
            _prepare_copy,
            banner_title="Copy to Opposite Panel" if not is_zh else "复制文件至对侧面板",
            banner_shortcut="F5",
        )
        def _do_copy():
            select_entry_by_name(window.left_panel, "ATBCmderScreenshot.zip")
            def _auto_accept():
                for top in QApplication.topLevelWidgets():
                    from atbcmder.ui.copy_dialog import CopyDialog
                    if isinstance(top, CopyDialog):
                        if hasattr(top, "_on_start"):
                            top._on_start()
                        else:
                            top.accept()
                        break
            accept_delay = max(50, int(600 / director.speed))
            refresh_delay = max(100, int(1200 / director.speed))
            QTimer.singleShot(accept_delay, _auto_accept)
            window.cmd_Copy()
            QTimer.singleShot(refresh_delay, lambda: window.right_panel.current_model().refresh())
        director.add_action(
            "Act 2.4: Execute Live Copy to Right Panel",
            2600,
            _do_copy,
            banner_title="Copying File to Destination" if not is_zh else "正在执行复制传输至目标面板",
            banner_shortcut="F5",
        )
        director.add_action(
            "Act 2.5: Move & Delete Steps",
            1600,
            lambda: show_tutorial_step(window, "file_ops_move"),
            banner_title="Move / Rename Files" if not is_zh else "移动与重命名文件",
            banner_shortcut="F6",
        )
        director.add_action(
            "Act 2.6: Delete Step",
            1600,
            lambda: show_tutorial_step(window, "file_ops_delete"),
            banner_title="Delete Files to Trash" if not is_zh else "删除文件至废纸篓",
            banner_shortcut="F8",
        )

    def run_act_3():
        director.add_action(
            "Act 3.1: Tab New Step",
            1500,
            lambda: show_tutorial_step(window, "tab_new"),
            banner_title="Open New Tab" if not is_zh else "新建文件夹标签页",
            banner_shortcut="⌘T",
        )
        director.add_action(
            "Act 3.2: Open New Tab",
            1200,
            lambda: reg.execute("cm_NewTab"),
            banner_title="Opening New Tab" if not is_zh else "打开新标签页",
            banner_shortcut="⌘T",
        )
        director.add_action(
            "Act 3.3: Navigate to Images in Tab",
            1500,
            lambda: window.left_panel.current_model().navigate_to(os.path.join(left_path, "images")),
            banner_title="Browsing images/ in New Tab" if not is_zh else "在新标签页中浏览 images 目录",
        )
        director.add_action(
            "Act 3.4: Tab Switch Step",
            1200,
            lambda: show_tutorial_step(window, "tab_switch"),
            banner_title="Cycle Between Open Tabs" if not is_zh else "轮转切换打开的标签页",
            banner_shortcut="⌃Tab",
        )
        director.add_action(
            "Act 3.5: Cycle Tab Next",
            1400,
            lambda: reg.execute("cm_NextTab"),
            banner_title="Switched to Root Tab" if not is_zh else "切换回根目录标签页",
            banner_shortcut="⌃Tab",
        )
        director.add_action(
            "Act 3.6: Cycle Tab Back",
            1400,
            lambda: reg.execute("cm_NextTab"),
            banner_title="Switched to images/ Tab" if not is_zh else "切换至 images/ 标签页",
            banner_shortcut="⌃Tab",
        )
        director.add_action(
            "Act 3.7: Tab Close Step",
            1200,
            lambda: show_tutorial_step(window, "tab_close"),
            banner_title="Close Current Tab" if not is_zh else "关闭当前活动标签页",
            banner_shortcut="⌘W",
        )
        director.add_action(
            "Act 3.8: Close Tab",
            1500,
            lambda: reg.execute("cm_CloseTab"),
            banner_title="Closed Tab (Single Tab Restored)" if not is_zh else "已关闭标签页 (恢复单标签模式)",
            banner_shortcut="⌘W",
        )
        director.add_action(
            "Act 3.9: Directory Bookmarks & Favtabs",
            1400,
            lambda: show_tutorial_step(window, "nav_hotlist"),
            banner_title="Directory Bookmarks (Hotlist)" if not is_zh else "常用目录书签与快速跳转",
            banner_shortcut="⌘D",
        )

    def run_act_4():
        director.add_action(
            "Act 4.1: Drive Selector Step",
            1400,
            lambda: show_tutorial_step(window, "nav_drive"),
            banner_title="Drive & Volume Selector" if not is_zh else "驱动器与卷切换选择器",
            banner_shortcut="⌥F1",
        )

        def _show_drive_combo_popup():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "drive_combo"):
                window.left_panel.drive_combo.showPopup()

        director.add_action(
            "Act 4.2: Open Drive Combo Dropdown",
            1800,
            _show_drive_combo_popup,
            banner_title="Drive Selector: Mounted Volumes & Disks" if not is_zh else "驱动器下拉列表：已挂载卷与磁盘",
            banner_shortcut="⌥F1",
        )

        def _switch_drive_to_root():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "drive_combo"):
                combo = window.left_panel.drive_combo
                if hasattr(combo, "hidePopup"):
                    combo.hidePopup()
                root_idx = -1
                for i in range(combo.count()):
                    data = combo.itemData(i)
                    if data == "/" or "root" in combo.itemText(i).lower():
                        root_idx = i
                        break
                if root_idx >= 0:
                    combo.setCurrentIndex(root_idx)
                elif hasattr(window.left_panel, "current_model"):
                    model = window.left_panel.current_model()
                    if model:
                        model.navigate_to("/")

        director.add_action(
            "Act 4.3: Switch Drive via Drive Combo to Root",
            2000,
            _switch_drive_to_root,
            banner_title="Drive Selector: Switched to Root Volume (/)" if not is_zh else "驱动器切换：已切换至系统根卷 (/)",
            banner_shortcut="⌥F1",
        )

        def _switch_drive_to_secondary():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "drive_combo"):
                combo = window.left_panel.drive_combo
                if hasattr(combo, "hidePopup"):
                    combo.hidePopup()
                target_idx = -1
                for i in range(combo.count()):
                    data = str(combo.itemData(i) or "")
                    if data.startswith("/Volumes") and data != "/":
                        target_idx = i
                        break
                if target_idx < 0:
                    home_dir = os.path.expanduser("~")
                    for i in range(combo.count()):
                        data = str(combo.itemData(i) or "")
                        if data == home_dir or "home" in combo.itemText(i).lower():
                            target_idx = i
                            break
                if target_idx < 0 and combo.count() > 1:
                    target_idx = 1
                if target_idx >= 0:
                    combo.setCurrentIndex(target_idx)

        director.add_action(
            "Act 4.4: Switch Drive via Drive Combo to Secondary Volume / Home",
            2200,
            _switch_drive_to_secondary,
            banner_title="Drive Selector: Dynamic Storage Capacity & Free Space" if not is_zh else "驱动器指标：动态可用空间与容量进度",
            banner_shortcut="⌥F1",
        )

        def _click_btn_home():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "btn_home"):
                window.left_panel.btn_home.click()
            elif hasattr(window, "left_panel") and hasattr(window.left_panel, "_on_btn_home_clicked"):
                window.left_panel._on_btn_home_clicked()

        director.add_action(
            "Act 4.5: Drive Bar Shortcut Button: Jump to Home",
            1800,
            _click_btn_home,
            banner_title="Drive Bar Shortcut: Jump to Home Directory (~)" if not is_zh else "驱动器快捷按钮：跳转至用户家目录 (~)",
            banner_shortcut="~",
        )

        def _click_btn_root():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "btn_root"):
                window.left_panel.btn_root.click()
            elif hasattr(window, "left_panel") and hasattr(window.left_panel, "_on_btn_root_clicked"):
                window.left_panel._on_btn_root_clicked()

        director.add_action(
            "Act 4.6: Drive Bar Shortcut Button: Jump to Root",
            1800,
            _click_btn_root,
            banner_title="Drive Bar Shortcut: Jump to Root Directory (/)" if not is_zh else "驱动器快捷按钮：跳转至系统根目录 (/)",
            banner_shortcut="⌃\\",
        )

        def _click_btn_up():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "btn_up"):
                window.left_panel.btn_up.click()
            elif hasattr(window, "left_panel") and hasattr(window.left_panel, "_on_btn_up_clicked"):
                window.left_panel._on_btn_up_clicked()

        director.add_action(
            "Act 4.7: Drive Bar Shortcut Button: Navigate to Parent",
            1500,
            _click_btn_up,
            banner_title="Drive Bar Shortcut: Navigate to Parent Directory" if not is_zh else "驱动器快捷按钮：返回上级目录",
            banner_shortcut="⌘↑",
        )

        def _restore_demo_left():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "current_model"):
                m = window.left_panel.current_model()
                if m:
                    m.navigate_to(left_path)

        director.add_action(
            "Act 4.8: Restore Demo Work Volume & Directory",
            1600,
            _restore_demo_left,
            banner_title="Restored Demo Work Volume & Directory" if not is_zh else "已切回演示工作卷目录",
        )

        def _enter_doc_subdir():
            doc_path = os.path.join(left_path, "document")
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "current_model"):
                m = window.left_panel.current_model()
                if m and os.path.isdir(doc_path):
                    m.navigate_to(doc_path)

        director.add_action(
            "Act 4.9: Enter Document Subdirectory",
            1200,
            _enter_doc_subdir,
            banner_title="Entering document/ Subdirectory" if not is_zh else "进入 document/ 子文件夹",
        )
        director.add_action(
            "Act 4.10: Navigate to Parent Step",
            1200,
            lambda: show_tutorial_step(window, "nav_parent"),
            banner_title="Go to Parent Directory" if not is_zh else "返回上级目录",
            banner_shortcut="⌘↑",
        )
        def _exec_parent():
            if hasattr(window, "execute_command"):
                try:
                    window.execute_command("cm_ChangeDirToParent")
                    return
                except Exception:
                    pass
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "current_model"):
                m = window.left_panel.current_model()
                if m:
                    m.navigate_parent()
                    return
            try:
                reg.execute("cm_ChangeDirToParent")
            except Exception:
                pass

        director.add_action(
            "Act 4.11: Go to Parent Directory",
            1500,
            _exec_parent,
            banner_title="Returned to Parent Directory" if not is_zh else "已返回上级目录",
            banner_shortcut="⌘↑",
        )
        director.add_action(
            "Act 4.12: History Back Step",
            1200,
            lambda: show_tutorial_step(window, "nav_history_prev"),
            banner_title="History Navigation Back" if not is_zh else "历史路径后退",
            banner_shortcut="⌘[",
        )

        def _exec_history_prev():
            if hasattr(window, "execute_command"):
                try:
                    window.execute_command("cm_ViewHistoryPrev")
                    return
                except Exception:
                    pass
            try:
                reg.execute("cm_ViewHistoryPrev")
            except Exception:
                pass

        director.add_action(
            "Act 4.13: History Back to Document",
            1500,
            _exec_history_prev,
            banner_title="Navigated Back to document/" if not is_zh else "已后退回到 document/ 目录",
            banner_shortcut="⌘[",
        )
        def _return_to_left_root():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "current_model"):
                m = window.left_panel.current_model()
                if m:
                    m.navigate_to(left_path)
                    return
            _exec_parent()

        director.add_action(
            "Act 4.14: Return to Left Root",
            1000,
            _return_to_left_root,
            banner_title="Return to Root" if not is_zh else "返回根目录",
        )

    def run_act_5():
        director.add_action(
            "Act 5.1: Enter Images Directory",
            1200,
            lambda: window.left_panel.current_model().navigate_to(os.path.join(left_path, "images")),
            banner_title="Entering images/ Directory" if not is_zh else "进入 images/ 目录",
        )
        director.add_action(
            "Act 5.2: Thumbnail View Step",
            1200,
            lambda: show_tutorial_step(window, "view_thumbnails"),
            banner_title="Switch to Thumbnails View" if not is_zh else "切换为缩略图视图",
            banner_shortcut="⌘⇧F1",
        )
        director.add_action(
            "Act 5.3: Switch to Thumbnails View",
            3000,
            lambda: reg.execute("cm_ThumbnailsView"),
            banner_title="Gallery: Rich Image Thumbnails" if not is_zh else "画廊：高画质图片缩略图网格",
            banner_shortcut="⌘⇧F1",
        )
        director.add_action(
            "Act 5.4: Brief View Step",
            1200,
            lambda: None,
            banner_title="Switch to Brief View" if not is_zh else "切换为紧凑多列视图",
            banner_shortcut="⌘F1",
        )
        director.add_action(
            "Act 5.5: Switch to Brief View",
            2200,
            lambda: reg.execute("cm_BriefView"),
            banner_title="Brief View: Compact Multi-Column File Listing" if not is_zh else "紧凑视图：整洁高效的多列文件名网格",
            banner_shortcut="⌘F1",
        )
        director.add_action(
            "Act 5.6: Flat View Step",
            1200,
            lambda: show_tutorial_step(window, "view_flat"),
            banner_title="Switch to Flat (Branch) View" if not is_zh else "切换为平面分支视图",
            banner_shortcut="⌘B",
        )
        director.add_action(
            "Act 5.7: Switch to Flat View",
            2200,
            lambda: reg.execute("cm_FlatView"),
            banner_title="Flat View: Unified Subdirectory Listing" if not is_zh else "平面视图：递归汇总所有子文件夹",
            banner_shortcut="⌘B",
        )
        director.add_action(
            "Act 5.8: Detailed Columns View Step",
            1200,
            lambda: show_tutorial_step(window, "view_columns"),
            banner_title="Switch to Detailed Columns View" if not is_zh else "切换为详细列表视图",
            banner_shortcut="⌘F2",
        )
        director.add_action(
            "Act 5.9: Switch to Columns View",
            1800,
            lambda: reg.execute("cm_ColumnsView"),
            banner_title="Detailed View: Attributes, Size, Dates" if not is_zh else "详细列表：完整文件属性、尺寸与日期",
            banner_shortcut="⌘F2",
        )
        director.add_action(
            "Act 5.10: Directory Tree View Step",
            1200,
            lambda: show_tutorial_step(window, "view_tree"),
            banner_title="Directory Tree Navigation" if not is_zh else "目录树形导航视图",
            banner_shortcut="⌘⇧F8",
        )
        director.add_action(
            "Act 5.11: Single Panel Tree View",
            2400,
            lambda: reg.execute("cm_TreeView"),
            banner_title="Single Panel Tree View (Directory Hierarchy)" if not is_zh else "单面板树形视图：层级目录导航",
            banner_shortcut="⌘⇧F8",
        )
        director.add_action(
            "Act 5.12: Dual-Panel Split Tree View",
            2400,
            lambda: reg.execute("cm_TreeViewBoth"),
            banner_title="Dual-Panel Split Tree View: Synchronized Trees" if not is_zh else "双侧联动树形视图：左右目录树与文件列表并存",
        )

        def _setup_asymmetric_combo():
            left_tab = window.left_panel.current_tab()
            right_tab = window.right_panel.current_tab()
            if left_tab:
                left_tab.set_tree_mode("split")
            if right_tab:
                right_tab.set_tree_mode("none")
                right_tab.set_view_mode("thumbnail")
                img_dir = os.path.join(left_path, "images")
                if os.path.isdir(img_dir):
                    window.right_panel.current_model().navigate_to(img_dir)

        director.add_action(
            "Act 5.13: Asymmetric Combo Layout",
            2800,
            _setup_asymmetric_combo,
            banner_title="Asymmetric Layout: Tree View + Gallery Grid" if not is_zh else "非对称复合布局：左侧分屏目录树 + 右侧缩略图画廊",
        )
        director.add_action(
            "Act 5.14: Horizontal / Vertical Layout Step",
            1200,
            lambda: show_tutorial_step(window, "view_layout"),
            banner_title="Toggle Horizontal / Vertical Split" if not is_zh else "切换水平/垂直面板分屏",
        )
        director.add_action(
            "Act 5.15: Split Horizontally",
            2000,
            lambda: reg.execute("cm_HorizontalPanels"),
            banner_title="Horizontal Panels Split Mode" if not is_zh else "水平上下双面板布局",
            banner_shortcut="⌘⇧H",
        )

        def _restore_normal():
            if getattr(window, "_horizontal_mode", False):
                reg.execute("cm_HorizontalPanels")
            left_tab = window.left_panel.current_tab()
            right_tab = window.right_panel.current_tab()
            if left_tab:
                left_tab.set_tree_mode("none")
                left_tab.set_view_mode("columns")
                left_tab.set_flat_view(False)
            if right_tab:
                right_tab.set_tree_mode("none")
                right_tab.set_view_mode("columns")
                right_tab.set_flat_view(False)
                if os.path.isdir(right_path):
                    window.right_panel.current_model().navigate_to(right_path)

        director.add_action(
            "Act 5.16: Restore Layout and View Modes",
            1500,
            _restore_normal,
            banner_title="Restored Vertical Split & Standard Columns View" if not is_zh else "恢复垂直双面板与标准详细列表视图",
        )

    def run_act_6():
        def _show_f3():
            target = _resolve_preview_target(left_path, "images/Surface Pro X.jpg", ".jpg")
            if target and os.path.exists(target):
                parent_d = os.path.dirname(target)
                if hasattr(window, "left_panel") and window.left_panel:
                    m = window.left_panel.current_model()
                    if m and os.path.isdir(parent_d):
                        m.navigate_to(parent_d)
                    select_entry_by_name(window.left_panel, os.path.basename(target))
            show_tutorial_step(window, "inspect_viewer")

        director.add_action(
            "Act 6.1: F3 Universal Viewer Step",
            1200,
            _show_f3,
            banner_title="Universal File Viewer (F3)" if not is_zh else "万能文件查看器 (F3)",
            banner_shortcut="F3",
        )

        def _view_image():
            target = _resolve_preview_target(left_path, "images/Surface Pro X.jpg", ".jpg")
            if target:
                open_preview_dialog(window, target)

        director.add_action(
            "Act 6.2: Open Format 1 - Image Preview",
            2400,
            _view_image,
            banner_title="Universal Viewer: Format 1 - High-Res Image Preview" if not is_zh else "万能查看器：格式 1 - 高清图片预览",
            banner_shortcut="F3",
        )

        director.add_action(
            "Act 6.3: Close Image Viewer",
            800,
            lambda: close_dialogs(window),
            banner_title="Closed Image Viewer" if not is_zh else "已关闭图片查看器",
        )

        def _view_code():
            target = _resolve_preview_target(left_path, "document/route.sh", ".sh")
            if target:
                open_preview_dialog(window, target)

        director.add_action(
            "Act 6.4: Open Format 2 - Code & Script Viewer",
            2400,
            _view_code,
            banner_title="Universal Viewer: Format 2 - Code & Script Syntax Highlighting" if not is_zh else "万能查看器：格式 2 - 代码与脚本语法高亮",
            banner_shortcut="F3",
        )

        director.add_action(
            "Act 6.5: Close Code Viewer",
            800,
            lambda: close_dialogs(window),
            banner_title="Closed Code Viewer" if not is_zh else "已关闭代码查看器",
        )

        def _view_pdf():
            target = _resolve_preview_target(left_path, "document/The-DALL·E-2-prompt-book-v1.02.pdf", ".pdf")
            if target:
                open_preview_dialog(window, target)

        director.add_action(
            "Act 6.6: Open Format 3 - PDF Document Preview",
            2400,
            _view_pdf,
            banner_title="Universal Viewer: Format 3 - Multi-Page PDF Document" if not is_zh else "万能查看器：格式 3 - 多页 PDF 文档预览",
            banner_shortcut="F3",
        )

        director.add_action(
            "Act 6.7: Close PDF Viewer",
            800,
            lambda: close_dialogs(window),
            banner_title="Closed PDF Viewer" if not is_zh else "已关闭 PDF 查看器",
        )

        def _view_epub():
            target = _resolve_preview_target(left_path, "document/Animal Farm (George Orwell) (Z-Library).epub", ".epub")
            if target:
                open_preview_dialog(window, target)

        director.add_action(
            "Act 6.8: Open Format 4 - EPUB E-Book Reader",
            2400,
            _view_epub,
            banner_title="Universal Viewer: Format 4 - EPUB E-Book Reader" if not is_zh else "万能查看器：格式 4 - EPUB 电子书阅读器",
            banner_shortcut="F3",
        )

        director.add_action(
            "Act 6.9: Close EPUB Viewer",
            800,
            lambda: close_dialogs(window),
            banner_title="Closed EPUB Viewer" if not is_zh else "已关闭 EPUB 查看器",
        )

        def _view_xlsx():
            target = _resolve_preview_target(left_path, "document/report_templates_Student Behavior Report Sheet.xlsx", ".xlsx")
            if target:
                open_preview_dialog(window, target)

        director.add_action(
            "Act 6.10: Open Format 5 - Spreadsheet Excel Grid",
            2400,
            _view_xlsx,
            banner_title="Universal Viewer: Format 5 - Spreadsheet Excel Grid" if not is_zh else "万能查看器：格式 5 - 电子表格与数据网格",
            banner_shortcut="F3",
        )

        director.add_action(
            "Act 6.11: Close Spreadsheet Viewer",
            800,
            lambda: close_dialogs(window),
            banner_title="Closed Spreadsheet Viewer" if not is_zh else "已关闭表格查看器",
        )

        def _view_audio():
            target = _resolve_preview_target(left_path, "musics/Canon_violin／piano version.mp3", ".mp3")
            if target:
                open_preview_dialog(window, target)

        director.add_action(
            "Act 6.12: Open Format 6 - Audio Player Preview",
            2400,
            _view_audio,
            banner_title="Universal Viewer: Format 6 - Audio Player Preview" if not is_zh else "万能查看器：格式 6 - 音频播放预览",
            banner_shortcut="F3",
        )

        director.add_action(
            "Act 6.13: Close Audio Player",
            800,
            lambda: close_dialogs(window),
            banner_title="Closed Audio Player" if not is_zh else "已关闭音频播放器",
        )

        def _view_video():
            target = _resolve_preview_target(left_path, "videos/tiktokio.com_Q9jgHB70JOAiFHb3xrhF.mp4", ".mp4")
            if target:
                open_preview_dialog(window, target)

        director.add_action(
            "Act 6.14: Open Format 7 - Video Player Preview",
            2400,
            _view_video,
            banner_title="Universal Viewer: Format 7 - HD Video Player Preview" if not is_zh else "万能查看器：格式 7 - 高清视频播放器",
            banner_shortcut="F3",
        )

        director.add_action(
            "Act 6.15: Close Video Player",
            800,
            lambda: close_dialogs(window),
            banner_title="Closed Video Player" if not is_zh else "已关闭视频播放器",
        )

        def _view_xml():
            target = _resolve_preview_target(left_path, "testconfig/atbvfs.xml", ".xml")
            if target:
                open_preview_dialog(window, target)

        director.add_action(
            "Act 6.16: Open Format 8 - XML Configuration Preview",
            2400,
            _view_xml,
            banner_title="Universal Viewer: Format 8 - XML Configuration Tree" if not is_zh else "万能查看器：格式 8 - XML 结构化配置树",
            banner_shortcut="F3",
        )

        director.add_action(
            "Act 6.17: Close XML Viewer",
            800,
            lambda: close_dialogs(window),
            banner_title="Closed XML Viewer" if not is_zh else "已关闭 XML 查看器",
        )

        def _prep_f4():
            target = _resolve_preview_target(left_path, "document/route.sh", ".sh")
            if target and os.path.exists(target):
                parent_d = os.path.dirname(target)
                if hasattr(window, "left_panel") and window.left_panel:
                    m = window.left_panel.current_model()
                    if m and os.path.isdir(parent_d):
                        m.navigate_to(parent_d)
                    select_entry_by_name(window.left_panel, os.path.basename(target))
            show_tutorial_step(window, "inspect_editor")

        director.add_action(
            "Act 6.18: F4 Internal Editor Step",
            1200,
            _prep_f4,
            banner_title="Internal Code & Text Editor (F4)" if not is_zh else "内置代码与文本编辑器 (F4)",
            banner_shortcut="F4",
        )

        def _do_edit():
            target = _resolve_preview_target(left_path, "document/route.sh", ".sh")
            if target and os.path.exists(target):
                selected = (
                    select_entry_by_name(window.left_panel, os.path.basename(target))
                    if hasattr(window, "left_panel") and window.left_panel
                    else False
                )
                if selected and hasattr(window, "cmd_Edit"):
                    model = window.left_panel.current_model()
                    view = window.left_panel.current_view()
                    row = view.currentIndex().row() if view else -1
                    entry = model.entry_at(row) if (model and row >= 0) else None
                    if entry and not entry.is_dir and entry.name != "..":
                        window.cmd_Edit()
                        return
                if hasattr(window, "_open_editor"):
                    window._open_editor(target)

        director.add_action(
            "Act 6.19: Open F4 Internal Editor",
            2400,
            _do_edit,
            banner_title="Internal Editor: Syntax Highlighting & Line Numbers" if not is_zh else "内置编辑器：语法高亮与行号显示",
            banner_shortcut="F4",
        )

        def _close_f4():
            close_dialogs(window)
            if hasattr(window, "left_panel") and window.left_panel:
                m = window.left_panel.current_model()
                if m and os.path.isdir(left_path):
                    m.navigate_to(left_path)

        director.add_action(
            "Act 6.20: Close F4 Editor & Return to Root",
            1000,
            _close_f4,
            banner_title="Closed Editor & Returned to Root" if not is_zh else "已关闭编辑器并返回根目录",
        )

    def run_act_7():
        director.add_action(
            "Act 7.1: Live System Status Monitor",
            2000,
            lambda: show_tutorial_step(window, "system_status"),
            banner_title="Live System Diagnostics Monitor" if not is_zh else "实时系统状态监控 (CPU/内存/网络)",
            banner_shortcut="⌘⇧M",
        )
        director.add_action(
            "Act 7.2: Disk Usage Analyzer & Tools",
            1500,
            lambda: show_tutorial_step(window, "disk_analyzer"),
            banner_title="Disk Usage Analyzer & System Suite" if not is_zh else "磁盘空间分析器与系统维护套件",
        )
        director.add_action(
            "Act 7.3: Advanced Features Portal",
            1800,
            lambda: show_tutorial_step(window, "advanced_portal"),
            banner_title="Advanced: Archiving, Sync & Remote VFS" if not is_zh else "进阶：压缩解压、目录同步与远程连接",
        )
        director.add_action(
            "Act 7.4: Grand Finale Congratulations",
            3500,
            lambda: show_tutorial_step(window, "tutorial_finish"),
            banner_title="ATBCmder Onboarding Complete!" if not is_zh else "ATBCmder 入门教程圆满完成！",
        )
        def _finish_demo():
            engine = get_tutorial_engine(window)
            if engine:
                engine.stop()
            if director.hud:
                msg = "🎬 录制圆满完成！按 Esc 退出。" if is_zh else "🎬 Demo Completed! Press Esc to exit."
                director.hud.set_status_text(msg)
                director.hud.set_paused(True)
            if getattr(director, "auto_exit", False):
                delay = max(400, int(2000 / director.speed))
                QTimer.singleShot(delay, window.close)
        director.add_action(
            "Act 7.5: Conclude Demo",
            3000,
            _finish_demo,
            banner_title="Demo Finished! Press Esc to Exit" if not is_zh else "演练完成！按 Esc 退出",
        )

    def run_act_8():
        director.add_action(
            "Act 8.1: Directory Synchronization Overview",
            1600,
            lambda: None,
            banner_title="Directory Synchronization (cm_SyncDirs)" if not is_zh else "文件夹同步对比 (cm_SyncDirs)",
            banner_shortcut="cm_SyncDirs",
        )

        active_sync_dlg: list[QWidget] = []

        def _open_sync():
            dlg = open_sync_dialog(window, left_path, right_path)
            if dlg:
                active_sync_dlg.append(dlg)

        director.add_action(
            "Act 8.2: Open Directory Synchronization Dialog",
            2000,
            _open_sync,
            banner_title="Directory Synchronization: Side-by-Side Comparison" if not is_zh else "文件夹同步对比：双侧目录差异比对",
            banner_shortcut="cm_SyncDirs",
        )

        def _run_compare():
            dlg = active_sync_dlg[0] if active_sync_dlg else None
            if dlg and hasattr(dlg, "compare_btn"):
                dlg.compare_btn.click()

        director.add_action(
            "Act 8.3: Execute Directory Comparison Scan",
            2600,
            _run_compare,
            banner_title="Scanning & Analyzing Directory Differences" if not is_zh else "正在执行双侧目录对比扫描",
            banner_shortcut="Compare",
        )

        def _toggle_filters_equal():
            dlg = active_sync_dlg[0] if active_sync_dlg else None
            if dlg and hasattr(dlg, "show_equal_cb"):
                dlg.show_equal_cb.setChecked(True)

        director.add_action(
            "Act 8.4: Filter Showcase: Show Identical / Equal Files",
            2000,
            _toggle_filters_equal,
            banner_title="Filter: Display Identical / Equal Files" if not is_zh else "对比筛选：显示相同文件 (=)",
        )

        def _toggle_filters_diffs():
            dlg = active_sync_dlg[0] if active_sync_dlg else None
            if dlg:
                if hasattr(dlg, "show_copy_right_cb"):
                    dlg.show_copy_right_cb.setChecked(True)
                if hasattr(dlg, "show_copy_left_cb"):
                    dlg.show_copy_left_cb.setChecked(True)
                if hasattr(dlg, "show_conflict_cb"):
                    dlg.show_conflict_cb.setChecked(True)
                if hasattr(dlg, "table") and dlg.table.rowCount() > 0:
                    dlg.table.selectRow(0)

        director.add_action(
            "Act 8.5: Filter Showcase: Show Differences & Directional Actions",
            2200,
            _toggle_filters_diffs,
            banner_title="Sync Actions: Directional Copy & Conflict Detection" if not is_zh else "同步操作：双向差异拷贝与冲突检测",
        )

        def _close_sync():
            close_dialogs(window)
            active_sync_dlg.clear()

        director.add_action(
            "Act 8.6: Close Directory Synchronization Dialog",
            1000,
            _close_sync,
            banner_title="Comparison Complete · Sync Dialog Closed" if not is_zh else "对比演示完成 · 同步窗口已关闭",
        )

        def _return_home():
            if hasattr(window, "left_panel") and hasattr(window.left_panel, "current_model"):
                m = window.left_panel.current_model()
                if m:
                    m.navigate_to(left_path)
            if hasattr(window, "right_panel") and hasattr(window.right_panel, "current_model"):
                m = window.right_panel.current_model()
                if m:
                    m.navigate_to(right_path)

        director.add_action(
            "Act 8.7: Return to Demo Root Directory",
            1000,
            _return_home,
            banner_title="Restored Work Directories" if not is_zh else "已恢复工作目录",
        )

    def run_act_9():
        director.add_action(
            "Act 9.1: Fast Navigation Overview",
            1600,
            lambda: None,
            banner_title="Fast Navigation: Directory Hotlist & Breadcrumbs" if not is_zh else "快捷导航：目录收藏夹与面包屑路径",
            banner_shortcut="cm_DirHotList",
        )

        active_hotlist: list[Any] = []

        def _open_hotlist():
            panel = getattr(window, "active_panel", None) or getattr(window, "left_panel", None)
            if panel and hasattr(panel, "_show_bookmarks_menu"):
                popup = panel._show_bookmarks_menu()
                if popup:
                    active_hotlist.append(popup)
                    hud = getattr(window, "_demo_hud", None)
                    if hud and hasattr(hud, "isVisible") and hud.isVisible():
                        hud.raise_()

        director.add_action(
            "Act 9.2: Open Directory Hotlist Bookmarks (⌘D)",
            2200,
            _open_hotlist,
            banner_title="Directory Hotlist: Bookmarked Locations & Search (⌘D)" if not is_zh else "目录收藏夹：常用书签与实时搜索 (⌘D)",
            banner_shortcut="⌘D",
        )

        def _search_and_select_hotlist():
            popup = active_hotlist[0] if active_hotlist else None
            if popup and hasattr(popup, "search_edit"):
                popup.search_edit.setText("Doc")
                if hasattr(popup, "list_widget") and popup.list_widget.count() > 0:
                    popup.list_widget.setCurrentRow(0)

        director.add_action(
            "Act 9.3: Search Bookmarks & Selection",
            2000,
            _search_and_select_hotlist,
            banner_title="Filter Bookmarks & Fast Jump" if not is_zh else "快速筛选书签与跳转",
        )

        def _close_hotlist():
            popup = active_hotlist[0] if active_hotlist else None
            if popup:
                try:
                    popup.close()
                except Exception:
                    pass
                active_hotlist.clear()

        director.add_action(
            "Act 9.4: Close Hotlist Popup",
            800,
            _close_hotlist,
            banner_title="Hotlist Closed" if not is_zh else "收藏夹已关闭",
        )

        active_history_menu: list[Any] = []

        def _open_history():
            panel = getattr(window, "active_panel", None) or getattr(window, "left_panel", None)
            if panel and hasattr(panel, "_show_history_popup"):
                menu = panel._show_history_popup(non_blocking=True)
                if menu:
                    active_history_menu.append(menu)
                    hud = getattr(window, "_demo_hud", None)
                    if hud and hasattr(hud, "isVisible") and hud.isVisible():
                        hud.raise_()

        director.add_action(
            "Act 9.5: Navigation History Menu (cm_DirHistory)",
            2200,
            _open_history,
            banner_title="Directory Navigation History Menu" if not is_zh else "目录访问历史记录菜单",
            banner_shortcut="cm_DirHistory",
        )

        def _close_history():
            menu = active_history_menu[0] if active_history_menu else None
            if menu:
                try:
                    menu.close()
                except Exception:
                    pass
                active_history_menu.clear()

        director.add_action(
            "Act 9.6: Close History Menu",
            800,
            _close_history,
            banner_title="History Menu Dismissed" if not is_zh else "历史菜单已关闭",
        )

        def _click_breadcrumb():
            panel = getattr(window, "active_panel", None) or getattr(window, "left_panel", None)
            if panel and hasattr(panel, "breadcrumb_bar"):
                bar = panel.breadcrumb_bar
                from atbcmder.ui.breadcrumb_bar import SegmentButton
                seg_btns = bar.findChildren(SegmentButton)
                if seg_btns and len(seg_btns) >= 2:
                    seg_btns[0].click()

        director.add_action(
            "Act 9.7: Interactive Breadcrumb Segment Navigation",
            2000,
            _click_breadcrumb,
            banner_title="Interactive Breadcrumb Bar: Click Segment to Navigate" if not is_zh else "交互式面包屑：点击路径分段快速跳转",
            banner_shortcut="Breadcrumb",
        )

        def _toggle_breadcrumb_edit():
            panel = getattr(window, "active_panel", None) or getattr(window, "left_panel", None)
            if panel and hasattr(panel, "breadcrumb_bar"):
                bar = panel.breadcrumb_bar
                if hasattr(bar, "enable_edit_mode"):
                    bar.enable_edit_mode()

        director.add_action(
            "Act 9.8: Breadcrumb Direct Path Edit Mode",
            2000,
            _toggle_breadcrumb_edit,
            banner_title="Breadcrumb Bar: Direct Path Edit Mode" if not is_zh else "面包屑栏：直接文本路径编辑模式",
        )

        def _exit_breadcrumb_edit_and_restore():
            panel = getattr(window, "active_panel", None) or getattr(window, "left_panel", None)
            if panel and hasattr(panel, "breadcrumb_bar"):
                bar = panel.breadcrumb_bar
                if hasattr(bar, "disable_edit_mode"):
                    bar.disable_edit_mode()
            if panel and hasattr(panel, "current_model"):
                m = panel.current_model()
                if m:
                    m.navigate_to(left_path)
            if hasattr(window, "right_panel") and hasattr(window.right_panel, "current_model"):
                rm = window.right_panel.current_model()
                if rm:
                    rm.navigate_to(right_path)

        director.add_action(
            "Act 9.9: Restore Navigation State",
            1000,
            _exit_breadcrumb_edit_and_restore,
            banner_title="Restored Work Directories" if not is_zh else "已恢复工作目录",
        )

    def run_act_10():
        director.add_action(
            "Act 10.1: Power Tools Showcase Overview",
            1800,
            lambda: None,
            banner_title="Power Tools: Quick Filter, Multi-Rename & Archive VFS" if not is_zh else "高级生产力工具：快速过滤、批量重命名与压缩包浏览",
            banner_shortcut="cm_QuickFilter",
        )

        def _open_quick_filter():
            if hasattr(window, "active_panel") and window.active_panel:
                window.active_panel.show_quick_filter()

        director.add_action(
            "Act 10.2: Activate Live Quick Filter",
            1600,
            _open_quick_filter,
            banner_title="Instant Quick Filter: Real-time Panel Narrowing" if not is_zh else "即时快速过滤：实时筛选面板条目",
            banner_shortcut="⌥⇧S / Alt+Shift+S",
        )

        def _type_quick_filter():
            if hasattr(window, "active_panel") and window.active_panel:
                overlay = getattr(window.active_panel, "quick_search_overlay", None)
                if overlay and hasattr(overlay, "edit"):
                    overlay.edit.setText("Surface")

        director.add_action(
            "Act 10.3: Live Keyword Filtering",
            2200,
            _type_quick_filter,
            banner_title="Filtering Directory Listing: 'Surface'" if not is_zh else "按文件名关键字过滤：'Surface'",
            banner_shortcut="Filter: Surface",
        )

        def _clear_quick_filter():
            if hasattr(window, "active_panel") and window.active_panel:
                window.active_panel._cancel_quick_search()

        director.add_action(
            "Act 10.4: Dismiss Quick Filter & Restore Listing",
            1400,
            _clear_quick_filter,
            banner_title="Dismiss Filter & Restore Full Directory View" if not is_zh else "清空过滤，恢复完整目录视图",
            banner_shortcut="Esc",
        )

        def _select_files_for_rename():
            if hasattr(window, "active_panel") and window.active_panel:
                model = window.active_panel.current_model()
                view = window.active_panel.current_view()
                if model:
                    rows = [row for row in range(model.rowCount()) if model.entry_at(row) and model.entry_at(row).name != ".."][:3]
                    if rows:
                        model.select_indices(rows)
                    if view:
                        view.viewport().update()

        director.add_action(
            "Act 10.5: Multi-Select Files for Batch Rename",
            1500,
            _select_files_for_rename,
            banner_title="Multi-Select Files for Batch Processing" if not is_zh else "选中多项文件准备批量重命名",
            banner_shortcut="Insert / ⇧↓",
        )

        active_rename_dlg: list[QWidget] = []

        def _open_multi_rename():
            paths = []
            if hasattr(window, "_get_selected_or_current_paths"):
                paths = window._get_selected_or_current_paths()
            if not paths and hasattr(window, "active_panel") and window.active_panel:
                m = window.active_panel.current_model()
                if m:
                    paths = [e.path for e in m.entries if e.name != ".."][:3]
            dlg = open_multi_rename_dialog(window, paths)
            if dlg:
                active_rename_dlg.append(dlg)

        director.add_action(
            "Act 10.6: Launch Multi-Rename Tool Dialog",
            2000,
            _open_multi_rename,
            banner_title="Batch Multi-Rename Tool: Template & Rule Engine" if not is_zh else "批量重命名工具：模板与规则重命名引擎",
            banner_shortcut="cm_MultiRename",
        )

        def _apply_rename_template():
            dlg = active_rename_dlg[0] if active_rename_dlg else None
            if dlg and hasattr(dlg, "name_mask"):
                dlg.name_mask.setText("[C]_[N]")

        director.add_action(
            "Act 10.7: Apply Pattern Template & Live Preview",
            2500,
            _apply_rename_template,
            banner_title="Live Pattern Preview: '[C]_[N]' Counter Prefix" if not is_zh else "实时规则预览：添加序号前缀 '[C]_[N]'",
            banner_shortcut="[C]_[N]",
        )

        def _close_multi_rename():
            if active_rename_dlg:
                dlg = active_rename_dlg.pop()
                try:
                    dlg.close()
                except Exception:
                    pass
            close_dialogs(window)
            if hasattr(window, "active_panel") and window.active_panel:
                m = window.active_panel.current_model()
                if m:
                    m.deselect_all()

        director.add_action(
            "Act 10.8: Safely Close Multi-Rename Dialog",
            1200,
            _close_multi_rename,
            banner_title="Closed Multi-Rename Dialog (Non-destructive)" if not is_zh else "安全退出批量重命名窗口 (未修改物理文件)",
            banner_shortcut="Esc",
        )

        def _enter_archive_vfs():
            zip_file = ensure_demo_zip_archive(left_path)
            if hasattr(window, "active_panel") and window.active_panel:
                m = window.active_panel.current_model()
                if m:
                    m.navigate_to(f"vfs://{zip_file}/")

        director.add_action(
            "Act 10.9: Transparent Archive VFS Navigation",
            2400,
            _enter_archive_vfs,
            banner_title="Transparent Archive VFS: Browse ZIP as Directory" if not is_zh else "透明压缩包虚拟文件系统：直接浏览 ZIP 内容",
            banner_shortcut="Return / Enter",
        )

        def _browse_inside_zip():
            if hasattr(window, "active_panel") and window.active_panel:
                m = window.active_panel.current_model()
                if m and m.rowCount() > 0:
                    select_entry_by_name(window.active_panel, "screenshot_01.png")

        director.add_action(
            "Act 10.10: Browse Inside Virtual ZIP Archive",
            2000,
            _browse_inside_zip,
            banner_title="Seamless File Navigation Inside Virtual Archive" if not is_zh else "压缩包内文件无缝浏览与预览",
            banner_shortcut="vfs://...",
        )

        def _exit_archive_vfs():
            if hasattr(window, "active_panel") and window.active_panel:
                m = window.active_panel.current_model()
                if m:
                    m.navigate_parent()
                    if m.current_path.startswith("vfs://"):
                        m.navigate_to(left_path)

        director.add_action(
            "Act 10.11: Exit Archive VFS to Parent Directory",
            1600,
            _exit_archive_vfs,
            banner_title="Navigate Back to Parent Directory" if not is_zh else "返回上级物理目录",
            banner_shortcut="⌫ / Backspace",
        )

    acts = [
        (1, run_act_1),
        (2, run_act_2),
        (3, run_act_3),
        (4, run_act_4),
        (5, run_act_5),
        (6, run_act_6),
        (7, run_act_7),
        (8, run_act_8),
        (9, run_act_9),
        (10, run_act_10),
    ]

    for act_num, act_func in acts:
        if act_filter is None or act_filter == act_num:
            act_func()


def clean_demo_artifacts(target_dir: str) -> list[str]:
    """
    Safely removes only demo-generated files/directories from target_dir.

    Never deletes preexisting user files. Returns the list of paths removed.
    """
    removed: list[str] = []
    if not os.path.exists(target_dir):
        return removed

    for entry in os.listdir(target_dir):
        if entry in DEMO_ARTIFACT_NAMES or entry.startswith("demo_"):
            full_path = os.path.join(target_dir, entry)
            try:
                if os.path.isdir(full_path) and not os.path.islink(full_path):
                    shutil.rmtree(full_path)
                else:
                    os.remove(full_path)
                removed.append(full_path)
            except Exception as e:
                print(f"[Demo] Warning: could not remove artifact {full_path}: {e}")

    return removed


def create_demo_config(
    config_dir: str,
    left_path: str,
    right_path: str,
    width: int = 1920,
    height: int = 1080,
    language: str = "en",
) -> str:
    """
    Generate an isolated, pristine atbcmder.xml configuration in config_dir.

    Pre-sets panel directories, window geometry, and tutorial status flags.
    """
    os.makedirs(config_dir, exist_ok=True)
    config_file = os.path.join(config_dir, "atbcmder.xml")

    xml_content = f"""<?xml version="1.0" encoding="utf-8"?>
<doublecmd>
  <panels>
    <left_path Value="{left_path}"/>
    <right_path Value="{right_path}"/>
  </panels>
  <window>
    <width Value="{width}"/>
    <height Value="{height}"/>
    <maximized Value="False"/>
  </window>
  <tutorial>
    <completed Value="False"/>
    <welcome_shown Value="True"/>
  </tutorial>
  <middle_toolbar>
    <show_toolbar Value="True"/>
  </middle_toolbar>
  <ui>
    <theme Value="stylish"/>
    <font_size Value="14"/>
    <language Value="{language}"/>
  </ui>
  <viewer>
    <force_epub_reader Value="simple"/>
  </viewer>
</doublecmd>
"""
    with open(config_file, "w", encoding="utf-8") as f:
        f.write(xml_content)

    return config_file


def main() -> None:
    """Main entry point for automated screencast demo."""
    parser = argparse.ArgumentParser(description="ATBCmder Automated Demo Screencast Runner")
    parser.add_argument("--countdown", type=int, default=5, help="Countdown seconds before starting (default: 5)")
    parser.add_argument("--speed", type=float, default=1.0, help="Timeline speed multiplier (e.g. 0.5 faster, 1.5 slower)")
    parser.add_argument("--act", type=int, default=None, choices=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10], help="Record only a specific act (1-10)")
    parser.add_argument("--no-countdown", action="store_true", help="Skip countdown and start immediately")
    parser.add_argument("--keep-temp", action="store_true", help="Do not clean up copied files in temp on exit")
    parser.add_argument("--lang", type=str, default="en", choices=["en", "zh_CN"], help="UI language (default: en)")
    parser.add_argument("--left", type=str, default="/Volumes/NASPool/work/ATBCmderShow", help="Source directory path")
    parser.add_argument("--right", type=str, default="/Volumes/NASPool/temp", help="Destination directory path")
    parser.add_argument(
        "--auto-exit",
        action="store_true",
        default=bool(os.environ.get("ATBCMDER_DEMO_AUTO_EXIT") or os.environ.get("DEMO_AUTO_EXIT")),
        help="Automatically exit application when demo concludes",
    )
    args = parser.parse_args()

    import tempfile
    import atexit
    from PySide6.QtWidgets import QApplication

    # 1. Prepare sandbox config directory with English default
    config_dir = tempfile.mkdtemp(prefix="atbcmder_demo_")
    create_demo_config(
        config_dir=config_dir,
        left_path=args.left,
        right_path=args.right,
        width=1920,
        height=1080,
        language=args.lang,
    )

    # 2. Pre-clean temp destination
    clean_demo_artifacts(args.right)

    def _cleanup():
        if not args.keep_temp:
            clean_demo_artifacts(args.right)
        try:
            shutil.rmtree(config_dir)
        except Exception:
            pass

    atexit.register(_cleanup)

    # 3. Environment overrides to load the sandboxed config
    os.environ["ATBCMDER_CONFIG_PATH"] = config_dir
    os.environ["ATMCMDER_CONFIG_PATH"] = config_dir

    from atbcmder.core import config as cfg_module
    cfg_module._CONFIG_DIR = Path(config_dir)
    cfg_module._CONFIG_FILE = Path(config_dir) / "atbcmder.xml"
    cfg_module.Config._instance = None

    from atbcmder.core.config import Config
    cfg = Config()

    app = QApplication.instance() or QApplication(sys.argv)

    from atbcmder.core.theme_manager import ThemeManager
    ThemeManager.instance().apply("stylish")

    from atbcmder.core import i18n
    i18n.setup(language=args.lang)

    from atbcmder.ui.main_window import MainWindow
    window = MainWindow()
    window.resize(1920, 1080)

    # Center on primary screen
    screen = app.primaryScreen()
    if screen:
        geo = screen.availableGeometry()
        x = (geo.width() - 1920) // 2
        y = (geo.height() - 1080) // 2
        window.move(max(0, x), max(0, y))

    window.show()

    hud = DemoHUDOverlay(window, lang=args.lang)
    window._demo_hud = hud
    get_tutorial_engine(window)
    director = DemoDirector(window, speed=args.speed, hud=hud, auto_exit=args.auto_exit)
    build_curriculum(director, window, args.left, args.right, act_filter=args.act)

    countdown_sec = 0 if args.no_countdown else args.countdown
    if countdown_sec <= 0:
        QTimer.singleShot(600, director.start)
    else:
        QTimer.singleShot(400, lambda: hud.start_countdown(countdown_sec, on_finished=director.start))

    ret = app.exec()
    _cleanup()
    sys.exit(ret)


if __name__ == "__main__":
    main()

