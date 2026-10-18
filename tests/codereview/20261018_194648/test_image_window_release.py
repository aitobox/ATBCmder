"""Accepted image-window close releases display owners; rejected close does not."""

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMainWindow, QWidget
from pytestqt.qtbot import QtBot
from shiboken6 import isValid

from atbcmder.ui.image_viewer import ImageViewerDialog


def make_images(tmp_path: Path) -> tuple[str, str]:
    static = tmp_path / "static.png"
    animated = tmp_path / "animated.gif"
    Image.new("RGB", (64, 48), "red").save(static)
    Image.new("RGB", (32, 24), "red").save(
        animated, save_all=True, append_images=[Image.new("RGB", (32, 24), "blue")],
        duration=50, loop=0,
    )
    return str(static), str(animated)


@pytest.mark.parametrize("animated", [False, True])
def test_accepted_close_releases_label_and_movie(
    qtbot: QtBot, tmp_path: Path, animated: bool
) -> None:
    paths = make_images(tmp_path)
    owner = QWidget()
    qtbot.addWidget(owner)
    active = ImageViewerDialog(paths[0], parent=owner)
    for _ in range(20):
        viewer = ImageViewerDialog(paths[int(animated)], parent=owner)
        movie = getattr(viewer, "_movie", None)
        viewer.close()
        viewer.close()
        assert viewer._pixmap.isNull()
        assert viewer.image_label.pixmap().isNull()
        assert viewer.image_label.movie() is None
        assert getattr(viewer, "_movie", None) is None
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        if movie is not None:
            assert not isValid(movie)
        assert not active.image_label.pixmap().isNull()
    active.close()


@pytest.mark.parametrize("animated", [False, True])
def test_rejected_close_preserves_pixels_or_running_animation(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, animated: bool
) -> None:
    paths = make_images(tmp_path)
    viewer = ImageViewerDialog(paths[int(animated)])
    qtbot.addWidget(viewer)
    movie = getattr(viewer, "_movie", None)
    with monkeypatch.context() as scope:
        scope.setattr(QMainWindow, "closeEvent", lambda window, event: event.ignore())
        event = QCloseEvent()
        viewer.closeEvent(event)
        assert not event.isAccepted()
        if movie is not None:
            assert viewer._movie is movie
            assert viewer.image_label.movie() is movie
            assert movie.state() == movie.MovieState.Running
        else:
            assert not viewer._pixmap.isNull()
            assert not viewer.image_label.pixmap().isNull()
    viewer.close()


def test_static_animation_navigation_after_close_and_reload(qtbot: QtBot, tmp_path: Path) -> None:
    static, animated = make_images(tmp_path)
    viewer = ImageViewerDialog(static, [static, animated], 0)
    qtbot.addWidget(viewer)
    viewer._next_image()
    movie = viewer._movie
    assert viewer.image_label.movie() is movie
    viewer._prev_image()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(movie)
    assert viewer.image_label.movie() is None
    assert not viewer.image_label.pixmap().isNull()
    viewer.close()
    viewer._load_current()
    assert not viewer._pixmap.isNull()
    assert not viewer.image_label.pixmap().isNull()
    viewer.close()
