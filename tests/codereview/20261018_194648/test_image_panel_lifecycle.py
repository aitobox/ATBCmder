"""Image scenes, animation frames and failure state stay consistent on reuse."""

from pathlib import Path

from PIL import Image
from PySide6.QtCore import QCoreApplication, QEvent
from pytestqt.qtbot import QtBot
from shiboken6 import isValid

from atbcmder.ui.universal_viewer.image_panel import ImagePanel


def make_image(path: Path, size: tuple[int, int], animated: bool = False) -> str:
    first = Image.new("RGB", size, "red")
    if animated:
        first.save(path, save_all=True, append_images=[Image.new("RGB", size, "blue")], duration=40, loop=0)
    else:
        first.save(path)
    return str(path)


def test_cleanup_clears_scene_state_before_animated_reload(qtbot: QtBot, tmp_path: Path) -> None:
    static = make_image(tmp_path / "first.png", (64, 48))
    animated = make_image(tmp_path / "second.gif", (32, 24), True)
    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.load(static)
    item = panel.view._pixmap_item
    panel.view.rotate_image(90)
    panel.cleanup()
    panel.cleanup()
    assert not isValid(item)
    assert not panel.view.has_image()
    assert panel.view._pixmap_item is None
    assert panel.view.scene_obj.sceneRect().isEmpty()
    panel.load(animated)
    try:
        assert panel.view.has_image()
        assert isValid(panel.view._pixmap_item)
        qtbot.waitUntil(lambda: panel._movie.currentFrameNumber() == 1)
        assert panel.view._pixmap_item.pixmap().size() == panel._movie.currentPixmap().size()
    finally:
        panel.cleanup()


def test_file_switch_updates_geometry_and_keeps_slideshow(qtbot: QtBot, tmp_path: Path) -> None:
    paths = [
        make_image(tmp_path / "a.png", (64, 48)),
        make_image(tmp_path / "b.gif", (32, 24), True),
        make_image(tmp_path / "c.gif", (48, 16), True),
        make_image(tmp_path / "d.png", (20, 30)),
    ]
    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.slideshow_timer.setInterval(10000)
    panel.toggle_slideshow()
    for filepath, size in zip(paths, [(64, 48), (32, 24), (48, 16), (20, 30)]):
        old_movie = getattr(panel, "_movie", None)
        panel.load(filepath)
        assert panel._is_loaded
        rect = panel.view.scene_obj.sceneRect()
        assert (rect.width(), rect.height()) == size
        assert panel.slideshow_timer.isActive()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        if old_movie is not None:
            assert not isValid(old_movie)
    panel.view.zoom_in()
    panel.view.rotate_image(90)
    panel.view.flip_image(True, False)
    assert isValid(panel.view._pixmap_item)
    panel.cleanup()
    assert not panel.slideshow_timer.isActive()


def test_failed_load_releases_old_image_then_recovers(qtbot: QtBot, tmp_path: Path) -> None:
    valid = make_image(tmp_path / "valid.png", (64, 48))
    invalid = tmp_path / "bad.png"
    invalid.write_bytes(b"not an image")
    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.load(valid)
    panel.load(str(invalid))
    assert not panel._is_loaded
    assert not panel.view.has_image()
    assert panel.view.scene_obj.items() == []
    assert panel.info_lbl.text()
    panel.load(valid)
    assert panel._is_loaded
    assert panel.view.has_image()
    panel.cleanup()
