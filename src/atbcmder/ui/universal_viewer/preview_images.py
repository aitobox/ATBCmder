"""Pictures of a rendered document: found safely, decoded off the GUI thread.

A worker looks up every relative image of the page with :func:`find_images` and
reads only its dimensions.  :class:`ImageTextBrowser` reserves that space, decodes
the pictures in the background and paints each one when it is ready, so the text
neither waits for the pictures nor moves when they arrive.
"""
from __future__ import annotations

import html
import os
import re
import stat
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional
from urllib.parse import unquote

from PySide6.QtCore import QSize, QUrl
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader, QTextDocument
from PySide6.QtWidgets import QTextBrowser, QWidget

from .panel_job import JobContext, PanelJobSlot

MAX_IMAGES = 2_000
MAX_IMAGE_BYTES = 64 * 1024 * 1024
MAX_IMAGE_PIXELS = 100_000_000
#: Decoded pictures kept for the current and recently shown documents.
CACHE_BYTES = 96 * 1024 * 1024
#: Space around the text of a rendered page.
PAGE_MARGIN = 104

_IMG_SRC_RE = re.compile(r"""<img\b[^>]*?\ssrc="([^"]+)\"""", re.IGNORECASE)


@dataclass(frozen=True)
class ImageRef:
    """A picture that may be shown: its real path, dimensions and file stamp."""

    path: str
    width: int
    height: int
    stamp: tuple[int, int]
    #: The camera was held sideways; *width* and *height* are as displayed.
    sideways: bool = False


def document_root(document_path: str) -> str:
    """The folder a document's pictures may come from.

    That is the Git working tree around the document, so that ``docs/guide.md`` can
    show ``../images/logo.png``, or otherwise the document's own folder.
    """
    folder = os.path.dirname(os.path.realpath(document_path))
    home = os.path.realpath(os.path.expanduser("~"))
    probe = folder
    while True:
        if probe != home and os.path.exists(os.path.join(probe, ".git")):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            return folder
        probe = parent


def resolve_image(src: str, document_path: str, root: str) -> Optional[str]:
    """The real path of the relative reference *src*, or None when it leaves *root*.

    A leading ``/`` means the root of the project, as it does on GitHub.
    """
    if re.match(r"[a-zA-Z][a-zA-Z0-9+.\-]*:|//|\\\\", src):
        return None
    relative = unquote(re.split(r"[?#]", src, maxsplit=1)[0])
    if not relative or "\0" in relative:
        return None
    if relative.startswith("/"):
        candidate = os.path.join(root, relative.lstrip("/"))
    else:
        candidate = os.path.join(os.path.dirname(os.path.abspath(document_path)), relative)
    real = os.path.realpath(candidate)
    try:
        return real if os.path.commonpath([real, root]) == root else None
    except ValueError:  # different drives
        return None


def find_images(body: str, document_path: str, check: Callable[[], None] = lambda: None) -> dict[str, ImageRef]:
    """Dimensions of the pictures used in *body*, by the URL the browser asks for."""
    found: dict[str, ImageRef] = {}
    root = ""
    base = QUrl.fromLocalFile(os.path.dirname(os.path.abspath(document_path)) + "/")
    for match in _IMG_SRC_RE.finditer(body):
        if len(found) >= MAX_IMAGES:
            break
        check()
        src = html.unescape(match.group(1))
        root = root or document_root(document_path)
        path = resolve_image(src, document_path, root)
        ref = _measure(path) if path is not None else None
        if ref is not None:
            found[base.resolved(QUrl.fromEncoded(src.encode("utf-8"))).toString()] = ref
    return found


def _measure(path: str) -> Optional[ImageRef]:
    try:
        info = os.stat(path)
    except OSError:  # a missing picture shows its alternative text
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_IMAGE_BYTES:
        return None
    reader = QImageReader(path)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > MAX_IMAGE_PIXELS or size.isEmpty():
        return None
    sideways = bool(reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90)
    if sideways:
        size.transpose()
    return ImageRef(path, size.width(), size.height(), (info.st_mtime_ns, info.st_size), sideways)


def decode_image(ref: ImageRef, width: int) -> QImage:
    """Decode *ref*, scaled to *width*; null when it cannot be read.  Any thread."""
    reader = QImageReader(ref.path)
    reader.setAutoTransform(True)
    if width < ref.width:
        size = QSize(width, max(1, round(ref.height * width / ref.width)))
        reader.setScaledSize(size.transposed() if ref.sideways else size)
    return reader.read()


class ImageTextBrowser(QTextBrowser):
    """A text browser that shows only the pictures it was given, without blocking.

    Anything else a document refers to, such as an absolute path or a path that
    leaves the project, is not loaded.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._refs: Mapping[str, ImageRef] = {}
        self._cache: OrderedDict[tuple[ImageRef, int], QImage] = OrderedDict()
        self._cached_bytes = 0
        #: Pictures the document has asked for: URL and target width.
        self._wanted: dict[str, int] = {}
        self._queue: deque[tuple[str, ImageRef, int]] = deque()
        self._lock = threading.Lock()
        self._slot = PanelJobSlot(self)

    @property
    def is_loading_images(self) -> bool:
        return bool(self._wanted)

    def set_images(self, refs: Mapping[str, ImageRef]) -> None:
        """Allow the pictures of the document that is about to be shown."""
        self._slot.cancel()
        with self._lock:
            self._queue.clear()
        self._wanted = {}
        self._refs = refs

    def clear_images(self) -> None:
        """Forget the document's pictures and everything decoded so far."""
        self.set_images({})
        self._cache.clear()
        self._cached_bytes = 0

    def finish_images(self) -> None:
        """Decode what is still missing right away, for printing and export."""
        for url, width in list(self._wanted.items()):
            self._show(url, width, decode_image(self._refs[url], width))

    def loadResource(self, type_: int, name: QUrl) -> Any:
        if type_ != QTextDocument.ResourceType.ImageResource:
            return None
        if name.scheme() == "data":
            return super().loadResource(type_, name)
        url = name.toString()
        ref = self._refs.get(url)
        if ref is None:
            return None
        ratio = self.devicePixelRatioF()
        available = max(64, self.viewport().width() - PAGE_MARGIN)
        shown = min(ref.width, available)
        width = min(ref.width, round(shown * ratio))
        cached = self._cache.get((ref, width))
        if cached is not None:
            self._cache.move_to_end((ref, width))
            return cached
        if url not in self._wanted:
            self._wanted[url] = width
            with self._lock:
                self._queue.append((url, ref, width))
            if not self._slot.is_running:
                self._start()
        # Transparent, one byte per pixel, and of the final size: nothing moves later.
        blank = QImage(shown, max(1, round(ref.height * shown / ref.width)), QImage.Format.Format_Alpha8)
        blank.fill(0)
        return blank

    def _start(self) -> None:
        self._slot.start(self._decode_queue, on_partial=lambda item: self._show(*item), on_done=self._on_idle)

    def _decode_queue(self, context: JobContext) -> None:
        while True:
            context.check()
            with self._lock:
                if not self._queue:
                    return
                url, ref, width = self._queue.popleft()
            context.publish((url, width, decode_image(ref, width)))

    def _on_idle(self, _result: object) -> None:
        if self._queue:
            self._start()

    def _show(self, url: str, width: int, image: QImage) -> None:
        if self._wanted.pop(url, None) is None or image.isNull():
            return
        ref = self._refs[url]
        shown = min(ref.width, max(64, self.viewport().width() - PAGE_MARGIN))
        if width > shown:
            image.setDevicePixelRatio(width / shown)
        self._remember((ref, width), image)
        self.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl(url), image)
        self.viewport().update()

    def _remember(self, key: tuple[ImageRef, int], image: QImage) -> None:
        self._cache[key] = image
        self._cached_bytes += image.sizeInBytes()
        while self._cached_bytes > CACHE_BYTES and len(self._cache) > 1:
            _key, dropped = self._cache.popitem(last=False)
            self._cached_bytes -= dropped.sizeInBytes()
