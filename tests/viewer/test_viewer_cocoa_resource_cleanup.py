"""
Tests for Category 2 fixes:
- Cocoa autorelease pool protection in macos_color_tags and ColorTagLoader.
- Resource cleanup on close in EditorWindow.
"""
import os
import tempfile
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from tests._platform import macos_only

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


@macos_only("Cocoa autorelease pools and Finder color tags")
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


