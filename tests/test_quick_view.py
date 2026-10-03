import pytest
from PySide6.QtWidgets import QApplication
import os
import tempfile

from atbcmder.ui.quick_view_panel import QuickViewContainer, QuickViewPropertiesWidget
from atbcmder.core.fs_model import FileEntry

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
