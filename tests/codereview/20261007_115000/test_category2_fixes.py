"""
Tests for Category 2 fixes:
- Cocoa autorelease pool protection in macos_color_tags and ColorTagLoader.
- Resource cleanup on close in ImageViewerDialog and EditorWindow.
"""
import os
import tempfile
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(["test", "-platform", "offscreen"])
    return app


def test_macos_color_tags_autorelease_pool(qapp):
    from atbcmder.platform.macos_color_tags import get_color_tags
    import sys

    with tempfile.NamedTemporaryFile() as tmp:
        tags = get_color_tags(tmp.name)
        assert isinstance(tags, list)


def test_color_tag_loader_with_autorelease_pool(qapp):
    from atbcmder.core.fs_model import ColorTagLoader, FileEntry

    with tempfile.NamedTemporaryFile() as tmp:
        entry = FileEntry(filepath=tmp.name)
        loader = ColorTagLoader([entry])
        tags_received = []
        loader.tags_ready.connect(lambda d: tags_received.append(d))
        loader.start()
        loader.wait(2000)
        qapp.processEvents()

        assert len(tags_received) == 1
        assert tmp.name in tags_received[0]


def test_image_viewer_cleanup_on_close(qapp):
    from atbcmder.ui.image_viewer import ImageViewerDialog
    from PIL import Image

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        img = Image.new("RGB", (100, 100), color=(255, 0, 0))
        img.save(f.name, "PNG")
        temp_path = f.name

    try:
        dlg = ImageViewerDialog(temp_path)
        assert not dlg._pixmap.isNull()
        closed_signals = []
        dlg.closed.connect(lambda: closed_signals.append(True))
        dlg.close()
        qapp.processEvents()

        assert len(closed_signals) == 1
        assert dlg._pixmap.isNull()
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
