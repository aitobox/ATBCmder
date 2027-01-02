import pytest
from PySide6.QtWidgets import QApplication
import os
import tempfile

from atbcmder.ui.quick_view_panel import QuickViewContainer, QuickViewPropertiesWidget
from atbcmder.core.fs_model import FileEntry
from tests.viewer._loading import wait_loaded

def test_quick_view_properties_widget_load_file(qapp, tmp_path):
    test_file = tmp_path / "sample.txt"
    test_file.write_text("hello world")
    
    widget = QuickViewPropertiesWidget()
    try:
        widget.load_file(str(test_file))
        assert widget.filepath == str(test_file)
        assert widget.lbl_full_path_val.text() == str(test_file)
    finally:
        widget.cleanup()
        widget.close()

def test_quick_view_container_load_text_file(qapp, tmp_path):
    test_file = tmp_path / "test.py"
    test_file.write_text("print('hello')")
    
    container = QuickViewContainer()
    container.load_file(str(test_file))
    wait_loaded(container)
    assert container.current_filepath == str(test_file)
    container.cleanup()

def test_quick_view_container_load_image_file(qapp, tmp_path):
    from PySide6.QtGui import QImage, QColor
    img_path = tmp_path / "test_image.png"
    img = QImage(100, 100, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(img_path))
    
    container = QuickViewContainer()
    container.load_file(str(img_path))
    wait_loaded(container)
    assert container.current_filepath == str(img_path)
    from atbcmder.ui.universal_viewer.image_panel import ImagePanel
    assert isinstance(container._current_viewer_panel, ImagePanel)
    assert container._current_viewer_panel.is_loaded
    container.cleanup()

def test_quick_view_container_fallback_properties(qapp, tmp_path):
    test_dir = tmp_path / "folder"
    test_dir.mkdir()
    
    container = QuickViewContainer()
    container.load_file(str(test_dir))
    wait_loaded(container)
    assert container.current_filepath == str(test_dir)
    assert container.stack.currentIndex() == 1  # Properties view index
    container.cleanup()

def test_file_panel_quick_view_mode(qapp, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    
    panel = FilePanel(str(tmp_path), side="left")
    assert not panel.is_quick_view_active()
    
    # Enable quick view
    panel.set_quick_view_mode(True)
    assert panel.is_quick_view_active()
    assert panel._quick_view_container is not None
    assert panel.main_stack.currentWidget() == panel._quick_view_container
    
    # Update quick view
    test_file = tmp_path / "test.txt"
    test_file.write_text("content")
    panel.update_quick_view(str(test_file))
    assert panel._quick_view_container.current_filepath == str(test_file)
    
    # Disable quick view
    panel.set_quick_view_mode(False)
    assert panel._quick_view_container is None
    assert panel.main_stack.currentWidget() == panel.tab_widget
    panel.close()

def test_main_window_quick_view_command(qapp, tmp_path):
    from atbcmder.ui.main_window import MainWindow
    
    test_dir = tmp_path / "main_win"
    test_dir.mkdir()
    file1 = test_dir / "file1.txt"
    file1.write_text("file1 content")
    
    win = MainWindow()
    win.left_panel.current_model().navigate_to(str(test_dir))
    win.right_panel.current_model().navigate_to(str(test_dir))
    
    # Ensure left is active
    win._set_active_panel(win.left_panel)
    assert not win.right_panel.is_quick_view_active()
    
    # Trigger command
    win.execute_command("cm_QuickView")
    assert win.right_panel.is_quick_view_active()
    
    # Switch focus to right panel -> symmetric flip
    win._set_active_panel(win.right_panel)
    assert not win.right_panel.is_quick_view_active()
    assert win.left_panel.is_quick_view_active()
    
    win.execute_command("cm_QuickView")
    assert not win.left_panel.is_quick_view_active()
    win.close()

def test_quick_view_menu_action_and_i18n(qapp):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.i18n import setup, tr
    
    setup(language='zh_CN')
    assert tr('&Quick View Panel') == '快速查看面板(&Q)'

    win = MainWindow()
    assert hasattr(win, 'act_quick')
    assert win.act_quick.text() == '快速查看面板(&Q)'
    win.close()

def test_quick_view_ignore_inner_control_focus(qapp, tmp_path):
    from atbcmder.ui.main_window import MainWindow
    from PySide6.QtWidgets import QPushButton
    
    win = MainWindow()
    win._set_active_panel(win.left_panel)
    win.execute_command("cm_QuickView")
    assert win.right_panel.is_quick_view_active()
    
    # Focus inner control inside QuickViewContainer
    container = win.right_panel._quick_view_container
    inner_btn = QPushButton(container)
    win._on_focus_changed(win.left_panel, inner_btn)
    
    # Left panel must remain active; QuickView must not flip
    assert not win.left_panel.is_quick_view_active()
    win.close()

def test_quick_view_ignore_combobox_popup_focus(qapp, tmp_path):
    from atbcmder.ui.main_window import MainWindow
    from PySide6.QtWidgets import QComboBox

    win = MainWindow()
    win._set_active_panel(win.left_panel)
    win.execute_command("cm_QuickView")
    assert win.right_panel.is_quick_view_active()

    container = win.right_panel._quick_view_container
    combo = QComboBox(container)
    combo.addItems(["Default Theme", "Sepia Theme", "Night Theme"])
    combo.showPopup()
    popup_view = combo.view()
    # In Qt, popup_view's window is a Qt.Popup, so container.isAncestorOf(popup_view) is False
    assert not container.isAncestorOf(popup_view)

    win._on_focus_changed(win.left_panel, popup_view)
    assert win.right_panel.is_quick_view_active()
    assert not win.left_panel.is_quick_view_active()

    combo.hidePopup()
    win._on_focus_changed(popup_view, combo)
    assert win.right_panel.is_quick_view_active()
    assert not win.left_panel.is_quick_view_active()
    win.close()

def test_media_panel_fullscreen_controls_restore(qapp):
    from atbcmder.ui.universal_viewer.media_panel import MediaPanel
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import QEvent
    
    win = QWidget()
    panel = MediaPanel(win)
    panel.controls_widget.hide()
    assert panel.controls_widget.isHidden()

    # Trigger WindowStateChange event when window is normal
    event = QEvent(QEvent.Type.WindowStateChange)
    panel.eventFilter(win, event)
    
    # Controls widget must be visible again
    assert not panel.controls_widget.isHidden()
    panel.cleanup()
    win.deleteLater()


# --- Shared panel factory, panel reuse, fallbacks, archive preview, hashing ---

@pytest.mark.parametrize("name,content,panel_name", [
    ("notes.md", "# Title\n", "MarkdownPanel"),
    ("book.ipynb", '{"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}', "NotebookPanel"),
    ("mail.eml", "From: a@example.com\nSubject: hi\n\nbody\n", "EmailPanel"),
])
def test_quick_view_supports_all_registry_panels(qapp, tmp_path, name, content, panel_name):
    f = tmp_path / name
    f.write_text(content, encoding="utf-8")
    container = QuickViewContainer()
    try:
        container.load_file(str(f))
        wait_loaded(container)
        assert type(container._current_viewer_panel).__name__ == panel_name
    finally:
        container.cleanup()


def test_quick_view_reuses_panel_for_same_kind(qapp, tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("a")
    b.write_text("b")
    container = QuickViewContainer()
    try:
        container.load_file(str(a))
        wait_loaded(container)
        first = container._current_viewer_panel
        container.load_file(str(b))
        wait_loaded(container)
        assert container._current_viewer_panel is first  # no flicker on cursor moves
    finally:
        container.cleanup()


def test_quick_view_falls_back_to_text_panel_when_panel_fails(qapp, tmp_path, monkeypatch):
    from atbcmder.ui.universal_viewer.data_panel import DataPanel
    from atbcmder.ui.universal_viewer.text_panel import TextPanel

    def boom(self, filepath):
        raise RuntimeError("corrupt")

    monkeypatch.setattr(DataPanel, "load", boom)
    f = tmp_path / "broken.json"
    f.write_text("{", encoding="utf-8")
    container = QuickViewContainer()
    try:
        container.load_file(str(f))
        wait_loaded(container)
        assert isinstance(container._current_viewer_panel, TextPanel)
    finally:
        container.cleanup()


def test_quick_view_previews_archive_members(qapp, tmp_path):
    import zipfile
    archive = tmp_path / "pack.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("inner/readme.txt", "inside the zip\n")
    uri = f"vfs://{archive}/inner/readme.txt"
    entry = FileEntry.virtual("readme.txt", is_dir=False, size=15, path=uri)
    container = QuickViewContainer()
    try:
        container.load_file(uri, entry)
        wait_loaded(container)
        panel = container._current_viewer_panel
        assert panel is not None and panel.is_loaded
        preview_dir = container._archive_preview_dir
        assert os.path.isdir(preview_dir)
    finally:
        container.cleanup()
    assert not os.path.exists(preview_dir)


def test_large_files_are_hashed_only_on_request(qapp, tmp_path, monkeypatch):
    import atbcmder.ui.quick_view_panel as qv
    monkeypatch.setattr(qv, "AUTO_HASH_LIMIT", 10)
    f = tmp_path / "big.bin"
    f.write_bytes(b"x" * 100)
    widget = QuickViewPropertiesWidget()
    try:
        widget.load_file(str(f))
        assert widget._hash_worker is None
        assert widget.btn_calc_hash.isVisibleTo(widget)
        widget.btn_calc_hash.click()
        assert widget._hash_worker is not None
        widget._hash_worker.wait(3000)
        QApplication.processEvents()
        assert widget._hash_state == "done"
    finally:
        widget.cleanup()
        widget.close()


def test_stale_hash_result_is_ignored(qapp, tmp_path):
    from atbcmder.ui.quick_view_panel import HashWorker
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("a")
    b.write_text("b")
    widget = QuickViewPropertiesWidget()
    try:
        widget.load_file(str(b))
        stale = HashWorker(str(a))
        stale.finished_hash.connect(widget._on_hash_finished)
        stale.finished_hash.emit("stale-md5", "stale-sha")
        assert widget.lbl_md5_val.text() != "stale-md5"
    finally:
        widget.cleanup()
        widget.close()
