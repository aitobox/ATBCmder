"""Disposable application viewers release their Qt window, not only its pixels."""
from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QMainWindow
from pytestqt.qtbot import QtBot
from shiboken6 import isValid

from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.image_viewer import ImageViewerDialog
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.image_panel import ImagePanel


def drain() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


def make_file(tmp_path: Path, kind: str) -> Path:
    path = tmp_path / ("sample.txt" if kind == "text" else "sample.gif" if kind == "gif" else "sample.png")
    if kind == "text":
        path.write_text("current file\n", encoding="utf-8")
    elif kind == "gif":
        Image.new("RGB", (32, 24), "red").save(
            path, save_all=True, append_images=[Image.new("RGB", (32, 24), "blue")],
            duration=50, loop=0,
        )
    else:
        Image.new("RGB", (64, 48), "red").save(path)
    return path


@pytest.mark.parametrize("kind", ["image", "gif", "universal_image", "text"])
def test_managed_viewers_do_not_accumulate_closed_windows(
    qtbot: QtBot, tmp_path: Path, kind: str
) -> None:
    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner._open_viewers = []
    path = make_file(tmp_path, kind)
    viewer_type = ImageViewerDialog if kind in {"image", "gif"} else UniversalViewerDialog
    other = ImageViewerDialog(str(make_file(tmp_path, "image")), parent=owner)
    MainWindow._show_viewer(owner, other)
    for _ in range(20):
        viewer = viewer_type(str(path), parent=owner)
        MainWindow._show_viewer(owner, viewer)
        assert viewer.close()
        assert viewer not in owner._open_viewers
        drain()
        assert not isValid(viewer)
        assert other.isVisible()
        assert owner.findChildren(viewer_type) == ([other] if viewer_type is ImageViewerDialog else [])
    other.close()
    drain()
    assert not owner._open_viewers


@pytest.mark.parametrize("viewer_type", [ImageViewerDialog, UniversalViewerDialog])
def test_rejected_managed_close_preserves_content_and_tracking(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, viewer_type: type
) -> None:
    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner._open_viewers = []
    viewer = viewer_type(str(make_file(tmp_path, "image")), parent=owner)
    MainWindow._show_viewer(owner, viewer)
    panel = viewer.stack.currentWidget() if isinstance(viewer, UniversalViewerDialog) else None
    with monkeypatch.context() as scope:
        scope.setattr(QMainWindow, "closeEvent", lambda window, event: event.ignore())
        assert not viewer.close()
        drain()
        assert isValid(viewer)
        assert viewer.isVisible()
        assert viewer in owner._open_viewers
        if panel is not None:
            assert isinstance(panel, ImagePanel)
            assert isValid(panel)
            assert panel.view.has_image()
        else:
            assert not viewer.image_label.pixmap().isNull()
    viewer.close()
    drain()
    assert not isValid(viewer)


def test_unmanaged_image_viewer_remains_explicitly_reusable(qtbot: QtBot, tmp_path: Path) -> None:
    viewer = ImageViewerDialog(str(make_file(tmp_path, "image")))
    qtbot.addWidget(viewer)
    viewer.close()
    drain()
    assert isValid(viewer)
    viewer._load_current()
    assert not viewer.image_label.pixmap().isNull()
    viewer.close()


def test_managed_destruction_runs_existing_temporary_file_cleanup(
    qtbot: QtBot, tmp_path: Path
) -> None:
    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner._open_viewers = []
    path = make_file(tmp_path, "image")
    viewer = ImageViewerDialog(str(path), parent=owner)
    viewer.destroyed.connect(lambda: path.unlink())
    MainWindow._show_viewer(owner, viewer)
    viewer.close()
    drain()
    assert not path.exists()
