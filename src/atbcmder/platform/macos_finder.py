"""macOS specific implementation of FinderBridge protocol using PyObjC."""

import os
from typing import Callable
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication

from atbcmder.platform.finder_bridge import FinderBridge

try:
    import objc
    from AppKit import (
        NSApplication,
        NSImage,
        NSObject,
        NSPasteboard,
        NSURL,
        NSWorkspace,
    )

    HAS_APPKIT = True

    class ATBCmderServiceHandler(NSObject):
        """Service provider for macOS Services menu integration."""

        # Class-level callback set by MacOSFinder.register_services
        _on_open_files: Callable[[list[str]], None] | None = None

        @objc.typedSelector(b"v@:@@o^@")
        def openFiles_userData_error_(self, pasteboard, userData, error):
            types = pasteboard.types()
            if types and types.containsObject_("public.file-url"):
                classes = [NSURL]
                options = {}
                urls = pasteboard.readObjectsForClasses_options_(classes, options)
                if urls:
                    paths = [url.path() for url in urls if url.path()]
                    if paths and self._on_open_files is not None:
                        self._on_open_files(paths)
            return None

except ImportError:
    HAS_APPKIT = False


class MacOSFinder(FinderBridge):
    """macOS Finder integration bridge powered by PyObjC / AppKit."""

    def __init__(self) -> None:
        self._service_handler: object | None = None

    def read_clipboard_files(self) -> list[tuple[str, bool]]:
        """Return list of (path, is_cut) from macOS general pasteboard."""
        if not HAS_APPKIT:
            from atbcmder.platform.stub_finder import StubFinder

            return StubFinder().read_clipboard_files()

        pb = NSPasteboard.generalPasteboard()
        types = pb.types()
        if not types or not types.containsObject_("public.file-url"):
            return []

        classes = [NSURL]
        options = {}
        urls = pb.readObjectsForClasses_options_(classes, options)
        if not urls:
            return []

        is_cut = bool(types.containsObject_("org.nspasteboard.CutBuffer"))

        results = []
        for url in urls:
            path = url.path()
            if path:
                results.append((path, is_cut))
        return results

    def write_clipboard_files(self, paths: list[str], cut: bool = False) -> None:
        """Write file URLs to macOS general pasteboard. Set CutBuffer marker if cut=True."""
        if not HAS_APPKIT:
            from atbcmder.platform.stub_finder import StubFinder

            return StubFinder().write_clipboard_files(paths, cut)

        pb = NSPasteboard.generalPasteboard()
        pb.clearContents()

        urls = [NSURL.fileURLWithPath_(p) for p in paths if os.path.exists(p)]
        if urls:
            pb.writeObjects_(urls)
            if cut:
                pb.setString_forType_("Y", "org.nspasteboard.CutBuffer")

    def get_file_icon_pixmap(self, path: str, size: int = 32) -> QPixmap | None:
        """Get macOS system icon for path as QPixmap."""
        if not HAS_APPKIT or not os.path.exists(path):
            return None

        workspace = NSWorkspace.sharedWorkspace()
        icon = workspace.iconForFile_(path)
        if not icon:
            return None

        icon.setSize_((size, size))
        tiff_data = icon.TIFFRepresentation()
        if not tiff_data:
            return None

        image = QImage.fromData(bytes(tiff_data))
        if not image.isNull():
            pix = QPixmap.fromImage(image)
            if pix.width() > size or pix.height() > size:
                pix = pix.scaled(
                    size, size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            return pix
        return None

    def register_services(
        self,
        app: QApplication | None = None,
        on_open_files: Callable[[list[str]], None] | None = None,
    ) -> None:
        """Register macOS Services menu provider.

        Args:
            app: QApplication instance (unused, kept for signature compatibility).
            on_open_files: Optional callback invoked with a list of file paths
                when the user triggers the Services → Open Files action.
        """
        if not HAS_APPKIT or "ATBCmderServiceHandler" not in globals():
            return

        # Store callback on the class so the ObjC handler can reach it
        ATBCmderServiceHandler._on_open_files = on_open_files  # type: ignore[assignment]

        ns_app = NSApplication.sharedApplication()
        self._service_handler = ATBCmderServiceHandler.alloc().init()
        ns_app.setServicesProvider_(self._service_handler)
