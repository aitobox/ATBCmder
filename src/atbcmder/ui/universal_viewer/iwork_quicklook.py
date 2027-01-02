"""Zero-dependency Apple iWork preview extractor and macOS QuickLook helper.

Handles:
- Extracting embedded ``QuickLook/Preview.pdf``, ``QuickLook/Preview.jpg``,
  ``preview.jpg``, or ``QuickLook/Thumbnail.jpg`` from ``.pages``, ``.numbers``, and ``.key`` files
  (both single-file ZIP archives and macOS package directories).
- Optional background ``qlmanage -t`` high-fidelity thumbnail rendering on macOS
  with strict timeouts, generation guards, and automatic temp-dir cleanup.
- Reusable :class:`QuickLookPreviewWidget` for displaying extracted PDFs or
  images inside Office panels.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from typing import Literal, Optional

from PySide6.QtCore import QObject, QRunnable, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QLabel,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr

_log = logging.getLogger(__name__)

IWORK_EXTENSIONS: frozenset[str] = frozenset({".pages", ".numbers", ".key"})
MAX_IWORK_PREVIEW_BYTES: int = 50 * 1024 * 1024
QLMANAGE_TIMEOUT_SECONDS: float = 15.0

# Priority order of embedded QuickLook previews inside iWork documents.
_IWORK_PREVIEW_CANDIDATES: tuple[tuple[str, Literal["pdf", "image"]], ...] = (
    ("quicklook/preview.pdf", "pdf"),
    ("quicklook/preview.jpg", "image"),
    ("quicklook/preview.jpeg", "image"),
    ("quicklook/preview.png", "image"),
    # Current versions of Pages, Numbers, and Keynote store pictures of the first page here.
    ("preview.pdf", "pdf"),
    ("preview.jpg", "image"),
    ("preview.jpeg", "image"),
    ("preview.png", "image"),
    ("preview-web.jpg", "image"),
    ("quicklook/thumbnail.jpg", "image"),
    ("quicklook/thumbnail.jpeg", "image"),
    ("quicklook/thumbnail.png", "image"),
    ("preview-micro.jpg", "image"),
)
#: Pictures and PDF files hardly shrink in an archive; anything beyond this is a trap.
MAX_COMPRESSION_RATIO = 200


@dataclass
class IWorkPreviewResult:
    """Extracted embedded preview from an Apple iWork document."""

    kind: Literal["pdf", "image"]
    preview_path: str
    temp_dir: str
    source_entry: str


def cleanup_temp_dir(path: Optional[str]) -> None:
    """Safely remove a temporary directory created for previews."""
    if not path:
        return
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.unlink(path)
    except OSError as exc:  # best-effort temp preview cleanup
        _log.debug("Failed to clean up preview temp path %s: %s", path, exc)


def _normalize_entry(name: str) -> str:
    return name.replace("\\", "/").lstrip("./").lower()


def extract_iwork_preview(filepath: str) -> Optional[IWorkPreviewResult]:
    """Extract the embedded preview from an iWork ZIP or package directory.

    Returns ``None`` if no embedded preview is found or the file cannot be read.
    Caller owns ``result.temp_dir`` and must release it via :func:`cleanup_temp_dir`.
    """
    if not filepath or not os.path.exists(filepath):
        return None

    # Case 1: macOS iWork package directory (bundle)
    if os.path.isdir(filepath):
        quicklook_dir: Optional[str] = None
        try:
            for entry in os.listdir(filepath):
                if entry.lower() == "quicklook":
                    candidate = os.path.join(filepath, entry)
                    if os.path.isdir(candidate):
                        quicklook_dir = candidate
                        break
        except OSError as exc:
            _log.debug("Could not inspect iWork bundle %s: %s", filepath, exc)
            return None

        dir_entries: dict[str, str] = {}
        try:
            for prefix, folder in (("", filepath), ("quicklook/", quicklook_dir)):
                for fname in os.listdir(folder) if folder else ():
                    full = os.path.join(folder or "", fname)
                    if os.path.isfile(full) and not os.path.islink(full):
                        dir_entries[prefix + fname.lower()] = full
        except OSError as exc:
            _log.debug("Could not read QuickLook dir in %s: %s", filepath, exc)
            return None

        for norm_key, kind in _IWORK_PREVIEW_CANDIDATES:
            src_path = dir_entries.get(norm_key)
            if not src_path:
                continue
            temp_dir: Optional[str] = None
            try:
                if os.path.getsize(src_path) > MAX_IWORK_PREVIEW_BYTES:
                    continue
                temp_dir = tempfile.mkdtemp(prefix="atb_iwork_")
                dest_name = os.path.basename(src_path)
                dest_path = os.path.join(temp_dir, dest_name)
                shutil.copy2(src_path, dest_path)
                return IWorkPreviewResult(
                    kind=kind,
                    preview_path=dest_path,
                    temp_dir=temp_dir,
                    source_entry=norm_key,
                )
            except OSError as exc:
                cleanup_temp_dir(temp_dir)
                _log.debug("Failed to copy iWork preview %s: %s", src_path, exc)
                return None
        return None

    # Case 2: Single-file ZIP iWork archive
    if not os.path.isfile(filepath):
        return None

    try:
        with zipfile.ZipFile(filepath, "r") as zf:
            members: dict[str, zipfile.ZipInfo] = {}
            for info in zf.infolist():
                if info.is_dir():
                    continue
                members[_normalize_entry(info.filename)] = info

            for norm_key, kind in _IWORK_PREVIEW_CANDIDATES:
                info = members.get(norm_key)
                if info is None:
                    continue
                if (info.file_size > MAX_IWORK_PREVIEW_BYTES
                        or info.file_size > MAX_COMPRESSION_RATIO * max(info.compress_size, 1024)):
                    continue
                with zf.open(info) as member:  # the size in the directory may be wrong
                    raw = member.read(MAX_IWORK_PREVIEW_BYTES + 1)
                if len(raw) > MAX_IWORK_PREVIEW_BYTES:
                    continue
                temp_dir = tempfile.mkdtemp(prefix="atb_iwork_")
                try:
                    ext = os.path.splitext(info.filename)[1] or (".pdf" if kind == "pdf" else ".jpg")
                    dest_path = os.path.join(temp_dir, f"preview{ext}")
                    with open(dest_path, "wb") as out:
                        out.write(raw)
                except OSError:
                    cleanup_temp_dir(temp_dir)
                    raise
                return IWorkPreviewResult(
                    kind=kind,
                    preview_path=dest_path,
                    temp_dir=temp_dir,
                    source_entry=info.filename,
                )
    except (zipfile.BadZipFile, OSError, KeyError, RuntimeError, NotImplementedError) as exc:  # or encrypted
        _log.debug("Could not extract iWork preview from %s: %s", filepath, exc)
        return None

    return None


def missing_iwork_preview_message(macos_message: str) -> str:
    """Return the message for an iWork file without an embedded preview.

    macOS keeps its QuickLook wording; elsewhere there is no QuickLook to mention,
    so the reader only learns that the file cannot be shown here.
    """
    from atbcmder.platform.capabilities import feature_available
    if feature_available("iwork_quicklook"):
        return macos_message
    return tr("This file has no embedded preview that can be shown on Linux.")


def is_qlmanage_available() -> bool:
    """Return True when macOS ``qlmanage`` is available on this system."""
    if sys.platform != "darwin":
        return False
    return os.path.isfile("/usr/bin/qlmanage") or shutil.which("qlmanage") is not None


def run_qlmanage_preview(
    filepath: str,
    *,
    size: int = 1600,
    timeout: float = QLMANAGE_TIMEOUT_SECONDS,
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Invoke macOS ``qlmanage -t`` to render a high-fidelity preview image.

    Returns ``(preview_file_path, temp_dir, error_message)``.
    When ``preview_file_path`` is ``None``, any temporary directory is already
    cleaned up.
    """
    if sys.platform != "darwin":
        return None, None, tr("QuickLook preview is only available on macOS.")
    ql_bin = "/usr/bin/qlmanage" if os.path.isfile("/usr/bin/qlmanage") else shutil.which("qlmanage")
    if not ql_bin:
        return None, None, tr("macOS QuickLook (qlmanage) is not available.")

    temp_dir = tempfile.mkdtemp(prefix="atb_ql_")
    try:
        res = subprocess.run(
            [ql_bin, "-t", "-s", str(max(256, int(size))), "-o", temp_dir, filepath],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        cleanup_temp_dir(temp_dir)
        return None, None, tr("QuickLook preview timed out.")
    except (OSError, ValueError) as exc:
        cleanup_temp_dir(temp_dir)
        return None, None, str(exc)

    if res.returncode != 0:
        cleanup_temp_dir(temp_dir)
        err = (res.stderr or "").strip() or f"qlmanage exited with status {res.returncode}"
        return None, None, err

    try:
        candidates = sorted(
            f for f in os.listdir(temp_dir)
            if os.path.isfile(os.path.join(temp_dir, f))
            and f.lower().endswith((".png", ".jpg", ".jpeg", ".pdf"))
        )
    except OSError as exc:
        cleanup_temp_dir(temp_dir)
        return None, None, str(exc)

    if not candidates:
        cleanup_temp_dir(temp_dir)
        return None, None, tr("QuickLook did not generate a preview for this file.")

    return os.path.join(temp_dir, candidates[0]), temp_dir, None


class QlmanageSignals(QObject):
    """Signals emitted by :class:`QlmanageRunnable`."""

    #: (generation, filepath, preview_path_or_None, temp_dir_or_None, error_or_None)
    finished = Signal(int, str, object, object, object)


class QlmanageRunnable(QRunnable):
    """Background worker that renders a high-fidelity QuickLook preview via ``qlmanage``."""

    def __init__(
        self,
        filepath: str,
        generation: int,
        *,
        size: int = 1600,
        cancel: Optional[threading.Event] = None,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = QlmanageSignals()
        self._filepath = filepath
        self._generation = generation
        self._size = size
        self._cancel = cancel

    def run(self) -> None:
        if self._cancel is not None and self._cancel.is_set():
            return
        preview_path, temp_dir, err = run_qlmanage_preview(self._filepath, size=self._size)
        if self._cancel is not None and self._cancel.is_set():
            cleanup_temp_dir(temp_dir)
            return
        try:
            self.signals.finished.emit(self._generation, self._filepath, preview_path, temp_dir, err)
        except RuntimeError:
            cleanup_temp_dir(temp_dir)


class QuickLookPreviewWidget(QWidget):
    """Container widget displaying an extracted PDF (via PdfPanel) or raster image preview."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._temp_dirs: list[str] = []
        self._pdf_panel: Optional[QWidget] = None
        self._current_image: Optional[QImage] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._stack = QStackedWidget(self)
        layout.addWidget(self._stack)

        # Index 0: Image scroll area
        self._scroll = QScrollArea(self._stack)
        self._scroll.setWidgetResizable(True)
        self._scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_label = QLabel(self._scroll)
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._scroll.setWidget(self._image_label)
        self._stack.addWidget(self._scroll)

        # Index 1: Message placeholder
        self._message_label = QLabel(self._stack)
        self._message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message_label.setWordWrap(True)
        self._stack.addWidget(self._message_label)

    def _register_temp_dir(self, temp_dir: Optional[str]) -> None:
        if temp_dir and temp_dir not in self._temp_dirs:
            self._temp_dirs.append(temp_dir)

    def show_message(self, text: str) -> None:
        self._message_label.setText(text)
        self._stack.setCurrentWidget(self._message_label)

    def show_preview(
        self,
        preview_path: str,
        *,
        kind: Literal["pdf", "image"] = "image",
        temp_dir: Optional[str] = None,
    ) -> bool:
        """Display *preview_path* as either an embedded PDF or scaled image."""
        self.clear_preview()
        self._register_temp_dir(temp_dir)

        if kind == "pdf":
            try:
                from .pdf_panel import PdfPanel, QTPDF_AVAILABLE
                if QTPDF_AVAILABLE:
                    if self._pdf_panel is None:
                        self._pdf_panel = PdfPanel(self._stack)
                        self._stack.addWidget(self._pdf_panel)
                    self._pdf_panel.load(preview_path)  # type: ignore[attr-defined]
                    self._stack.setCurrentWidget(self._pdf_panel)
                    return True
            except Exception as exc:  # PDF engine unavailable or failed; show fallback message below
                _log.debug("Embedded PdfPanel load failed for %s: %s", preview_path, exc)
            self.show_message(tr("PDF preview engine is not available."))
            return False

        img = QImage(preview_path)
        if img.isNull():
            self.show_message(tr("Unable to render preview image."))
            return False
        self._current_image = img
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pix = QPixmap.fromImage(img)
        if dpr > 1.0 and pix.width() > 600:
            pix.setDevicePixelRatio(dpr)
        self._image_label.setPixmap(pix)
        self._stack.setCurrentWidget(self._scroll)
        return True

    def clear_preview(self) -> None:
        """Release active PDF/image preview and remove all managed temporary directories."""
        if self._pdf_panel is not None:
            try:
                self._pdf_panel.cleanup()  # type: ignore[attr-defined]
            except Exception as exc:  # best-effort embedded PdfPanel cleanup during teardown
                _log.debug("PdfPanel cleanup inside QuickLookPreviewWidget failed: %s", exc)
        self._current_image = None
        self._image_label.clear()
        for temp_dir in self._temp_dirs:
            cleanup_temp_dir(temp_dir)
        self._temp_dirs.clear()

    def cleanup(self) -> None:
        self.clear_preview()
