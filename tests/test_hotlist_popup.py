from PySide6.QtWidgets import QWidget
from atbcmder.ui.hotlist_popup import HotlistPopup
from atbcmder.core.hotlist_config import HotlistConfig

def test_hotlist_popup_filtering(qtbot, tmp_path):
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    cfg.set("items", [
        {"name": "Downloads", "path": "/Users/foo/Downloads"},
        {"name": "Docs", "path": "/Users/foo/Documents"}
    ])
    
    parent = QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)
    
    assert popup.list_widget.count() == 2
    
    # Filter by name
    popup.search_edit.setText("down")
    assert popup.list_widget.item(0).isHidden() is False
    assert popup.list_widget.item(1).isHidden() is True
    
    # Filter by path
    popup.search_edit.setText("doc")
    assert popup.list_widget.item(0).isHidden() is True
    assert popup.list_widget.item(1).isHidden() is False

def test_hotlist_popup_default_config(qtbot):
    HotlistConfig._reset_instance()
    parent = QWidget()
    popup = HotlistPopup(current_path="/current/path", parent=parent)
    qtbot.addWidget(popup)
    assert isinstance(popup._cfg, HotlistConfig)


def test_hotlist_popup_pageup_pagedown(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    items = [{"name": f"Item {i}", "path": f"/path/{i}"} for i in range(30)]
    cfg.set("items", items)

    parent = QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)
    popup.show()

    assert popup.list_widget.currentRow() == 0

    # Pressing PageDown in search_edit should move selection down in list_widget
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_PageDown)
    assert popup.list_widget.currentRow() > 0

    row_after_pagedown = popup.list_widget.currentRow()

    # Pressing PageUp in search_edit should move selection back up in list_widget
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_PageUp)
    assert popup.list_widget.currentRow() < row_after_pagedown


def test_hotlist_popup_home_end(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    items = [{"name": f"Item {i}", "path": f"/path/{i}"} for i in range(30)]
    cfg.set("items", items)

    parent = QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)
    popup.show()

    assert popup.list_widget.currentRow() == 0

    # Unmodified End / Home belong to search_edit cursor navigation, not list selection
    popup.search_edit.setText("Item")
    popup.search_edit.setCursorPosition(2)
    popup.list_widget.setCurrentRow(3)
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Home)
    assert popup.search_edit.cursorPosition() == 0
    assert popup.list_widget.currentRow() == 3

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_End)
    assert popup.search_edit.cursorPosition() == 4
    assert popup.list_widget.currentRow() == 3

    popup.search_edit.clear()

    # macOS Cmd+Right / Cmd+Down / Cmd+End should jump to last item
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Right, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 29

    # macOS Cmd+Left / Cmd+Up / Cmd+Home should jump to first item
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Left, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 0

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Down, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 29

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Up, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 0

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_End, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 29

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Home, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 0


def test_hotlist_popup_cmd_jump_skips_hidden_items(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    items = [{"name": f"Item {i}", "path": f"/path/{i}"} for i in range(30)]
    cfg.set("items", items)

    parent = QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)
    popup.show()

    for hidden_idx in (0, 1, 2, 27, 28, 29):
        popup.list_widget.item(hidden_idx).setHidden(True)
    popup.list_widget.setCurrentRow(10)

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Down, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 26

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Up, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 3

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_End, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 26

    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Home, Qt.KeyboardModifier.MetaModifier)
    assert popup.list_widget.currentRow() == 3

def test_hotlist_popup_chinese_search(qtbot, tmp_path):
    """Searching with Chinese (or any CJK) text should filter bookmarks correctly."""
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    cfg.set("items", [
        {"name": "下载", "path": "/Users/foo/Downloads"},
        {"name": "文档", "path": "/Users/foo/Documents"},
        {"name": "项目", "path": "/Users/foo/Projects"},
    ])

    parent = __import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)

    # Chinese name search — only "文档" should be visible
    popup.search_edit.setText("文")
    assert popup.list_widget.item(0).isHidden() is True   # 下载
    assert popup.list_widget.item(1).isHidden() is False  # 文档
    assert popup.list_widget.item(2).isHidden() is True   # 项目

    # Searching "下" should reveal only 下载
    popup.search_edit.setText("下")
    assert popup.list_widget.item(0).isHidden() is False  # 下载
    assert popup.list_widget.item(1).isHidden() is True
    assert popup.list_widget.item(2).isHidden() is True

    # Empty text shows all
    popup.search_edit.setText("")
    for i in range(3):
        assert popup.list_widget.item(i).isHidden() is False


def test_hotlist_popup_unicode_path_search(qtbot, tmp_path):
    """Paths containing Unicode characters (Chinese folder names) are searchable."""
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    cfg.set("items", [
        {"name": "Work", "path": "/Users/foo/工作"},
        {"name": "Personal", "path": "/Users/foo/个人"},
    ])

    parent = __import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)

    popup.search_edit.setText("工作")
    assert popup.list_widget.item(0).isHidden() is False  # path contains 工作
    assert popup.list_widget.item(1).isHidden() is True


def test_hotlist_popup_casefold_search(qtbot, tmp_path):
    """casefold() should match German ß as 'ss' and handle Unicode case folding."""
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    cfg.set("items", [
        {"name": "Straße", "path": "/home/strasse"},
        {"name": "Other", "path": "/home/other"},
    ])

    parent = __import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)

    # "ss" should match "ß" via casefold (ß.casefold() == "ss")
    popup.search_edit.setText("strasse")
    assert popup.list_widget.item(0).isHidden() is False  # Straße matches
    assert popup.list_widget.item(1).isHidden() is True


def test_hotlist_popup_window_flags_and_ime_attributes(qtbot, tmp_path):
    """Popup must use Tool window type and have WA_InputMethodEnabled for IME support."""
    from PySide6.QtCore import Qt
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"

    parent = __import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)

    # Must be Tool | FramelessWindowHint (NOT Popup, which blocks canBecomeKeyWindow on macOS)
    assert popup.windowType() == Qt.WindowType.Tool
    assert popup.windowType() != Qt.WindowType.Popup
    assert popup.testAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)


def test_hotlist_popup_ime_composition_and_escape(qtbot, tmp_path):
    """IME composition must update _is_composing and prevent Escape from closing popup."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QInputMethodEvent
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"

    parent = __import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget()
    popup = HotlistPopup(cfg, "/current/path", parent)
    qtbot.addWidget(popup)
    popup.show()

    assert popup._is_composing is False

    # Simulate IME composition start ("zhong")
    ev_comp = QInputMethodEvent("zhong", [])
    parent.window().findChild(type(popup.search_edit))
    __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.sendEvent(popup.search_edit, ev_comp)
    assert popup._is_composing is True

    # Pressing Escape during IME composition must NOT close the popup
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Escape)
    assert popup.isVisible() is True

    # Simulate IME commit ("中")
    ev_commit = QInputMethodEvent()
    ev_commit.setCommitString("中")
    __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.sendEvent(popup.search_edit, ev_commit)
    assert popup._is_composing is False

    # Pressing Escape when NOT composing MUST close the popup
    qtbot.keyClick(popup.search_edit, Qt.Key.Key_Escape)
    assert popup.isVisible() is False


def test_hotlist_popup_outside_click_dismissal(qtbot, tmp_path):
    """Clicking outside the popup card must automatically close it."""
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QWidget
    HotlistConfig._reset_instance()
    cfg = HotlistConfig()
    cfg._get_file_path = lambda: tmp_path / "atbhotlist.xml"

    main_win = QWidget()
    main_win.resize(600, 500)
    main_win.show()
    qtbot.addWidget(main_win)

    popup = HotlistPopup(cfg, "/current/path", main_win)
    qtbot.addWidget(popup)
    popup.move(50, 50)
    popup.resize(320, 200)
    popup.show()
    assert popup.isVisible() is True

    # Simulate clicking far away from popup (e.g. at 500, 450)
    press_ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPoint(500, 450),
        QPoint(500, 450),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier
    )
    QApplication.sendEvent(main_win, press_ev)
    assert popup.isVisible() is False


def test_hotlist_navigation_expands_tilde_to_real_user_home_in_sandbox(qtbot, tmp_path, monkeypatch):
    """Clicking Home (~) in hotlist under macOS sandbox must expand to real user home, not container."""
    from collections import namedtuple
    from unittest.mock import patch
    import os
    from atbcmder.utils.path_utils import expand_path

    fake_pw = namedtuple("struct_passwd", ["pw_dir"])("/Users/brainzhang")
    container_home = "/Users/brainzhang/Library/Containers/com.aitobox.atbcmder/Data"

    with patch.dict(os.environ, {
        "APP_SANDBOX_CONTAINER_ID": "com.aitobox.atbcmder",
        "HOME": container_home,
    }):
        with patch("sys.platform", "darwin"):
            with patch("pwd.getpwuid", return_value=fake_pw):
                with patch("os.path.isdir", side_effect=lambda p: p == "/Users/brainzhang" or os.path.isdir(p)):
                    # Test hotlist default ~ path expansion
                    assert os.path.normpath(expand_path("~/")) == "/Users/brainzhang"
                    assert os.path.normpath(expand_path("~")) == "/Users/brainzhang"
                    assert os.path.normpath(expand_path("~/Downloads")) == "/Users/brainzhang/Downloads"
                    assert os.path.normpath(expand_path("~/Desktop")) == "/Users/brainzhang/Desktop"
                    assert os.path.normpath(expand_path("~/Documents")) == "/Users/brainzhang/Documents"
                    assert os.path.normpath(expand_path("~/Library/Mobile Documents/com~apple~CloudDocs")) == "/Users/brainzhang/Library/Mobile Documents/com~apple~CloudDocs"

