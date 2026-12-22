"""The main window title names the open folders, not the app (issue #453)."""
import os
from unittest.mock import patch

import pytest

from atbcmder.ui.window_title import MAX_NAME_CHARS, folder_title, is_local_folder, window_title


@pytest.mark.parametrize(("path", "expected"), [
    ("/Users/ana/Documents", "Documents"),
    ("/Users/ana/Documents/", "Documents"),
    ("/", "/"),
    ("vfs:///Users/ana/backup.zip/photos", "photos"),
    ("sftp://ana:secret@example.com/home/ana/www", "www"),
    ("sftp://ana:secret@example.com/", "example.com"),
    ("vfs://ftp://bob:hunter2@ftp.example.org/pub", "pub"),
    ("webdav://carol@dav.example.net", "dav.example.net"),
    ("smb://dave:pw@nas.local/share", "share"),
])
def test_folder_title(path, expected):
    assert folder_title(path) == expected


@pytest.mark.parametrize("path", [
    "sftp://ana:secret@example.com/home/ana/www",
    "sftp://ana:secret@example.com/",
    "vfs://ftp://bob:hunter2@ftp.example.org/pub",
    "smb://dave:pw@nas.local/",
])
def test_network_titles_never_include_credentials(path):
    title = window_title(path, "left")
    for secret in ("secret", "hunter2", "pw@", "ana:", "bob", "dave"):
        assert secret not in title


def test_title_includes_active_side_badge():
    assert window_title("/a/Projects", "left") == "[Left] Projects"
    assert window_title("/b/Downloads", "right") == "[Right] Downloads"
    assert window_title("/a/Projects") == "Projects"
    assert window_title("", "left") == "ATBCmder"
    assert window_title("") == "ATBCmder"


def test_long_names_are_shortened_in_the_middle():
    name = "a" * 30 + "-middle-" + "z" * 30
    short = folder_title(f"/tmp/{name}")
    assert len(short) == MAX_NAME_CHARS
    assert short.startswith("aaaa") and short.endswith("zzzz") and "…" in short


def test_search_results_title():
    assert folder_title("search://") == "Search Results"


def test_is_local_folder():
    assert is_local_folder("/Users/ana")
    assert not is_local_folder("vfs:///x.zip/a")
    assert not is_local_folder("sftp://host/dir")
    assert not is_local_folder("search://")
    assert not is_local_folder("")


@pytest.fixture
def main_win(qapp, tmp_path):
    from atbcmder.core.config import Config
    from atbcmder.ui.main_window import MainWindow
    left, right = tmp_path / "LeftFolder", tmp_path / "RightFolder"
    left.mkdir()
    right.mkdir()
    cfg = Config()
    with patch.object(cfg, "save"):
        cfg.set("panels", "left_path", str(left))
        cfg.set("panels", "right_path", str(right))
        win = MainWindow()
        yield win, left, right
        win.close()


def _wait_panel_paths(qtbot, win, left, right) -> None:
    left_norm = os.path.normpath(str(left))
    right_norm = os.path.normpath(str(right))
    qtbot.waitUntil(
        lambda: (
            bool(win.left_panel.current_model().current_path)
            and os.path.normpath(win.left_panel.current_model().current_path) == left_norm
            and bool(win.right_panel.current_model().current_path)
            and os.path.normpath(win.right_panel.current_model().current_path) == right_norm
        ),
        timeout=3000,
    )


def test_main_window_title_follows_navigation(main_win, qtbot):
    win, left, right = main_win
    win.left_panel.current_model().navigate_to(str(left))
    win.right_panel.current_model().navigate_to(str(right))
    qtbot.waitUntil(lambda: win.windowTitle() == "[Left] LeftFolder", timeout=3000)
    sub = left / "Inner"
    sub.mkdir()
    win.left_panel.current_model().navigate_to(str(sub))
    qtbot.waitUntil(lambda: win.windowTitle() == "[Left] Inner", timeout=3000)
    right_sub = right / "Other"
    right_sub.mkdir()
    win.right_panel.current_model().navigate_to(str(right_sub))
    qtbot.waitUntil(
        lambda: os.path.basename(win.right_panel.current_model().current_path) == "Other",
        timeout=3000,
    )
    assert win.windowTitle() == "[Left] Inner"
    assert win.windowTitle() != "ATBCmder"


def test_window_file_path_tracks_active_local_folder(main_win, qtbot):
    win, left, right = main_win
    win.left_panel.current_model().navigate_to(str(left))
    win.right_panel.current_model().navigate_to(str(right))
    win._set_active_panel(win.right_panel)
    qtbot.waitUntil(lambda: win.windowTitle() == "[Right] RightFolder", timeout=3000)
    qtbot.waitUntil(lambda: os.path.normpath(win.windowFilePath()) == os.path.normpath(str(right)), timeout=3000)
    win.toggle_panel_focus()
    qtbot.waitUntil(lambda: win.windowTitle() == "[Left] LeftFolder", timeout=3000)
    qtbot.waitUntil(lambda: os.path.normpath(win.windowFilePath()) == os.path.normpath(str(left)), timeout=3000)
    win.active_panel = win.right_panel
    assert win.windowTitle() == "[Right] RightFolder"


def test_window_title_side_badge_is_localized(main_win, qtbot):
    from atbcmder.core import i18n

    win, left, right = main_win
    prev_lang = i18n.current_language()
    try:
        i18n.set_language("zh_CN")
        win.left_panel.current_model().navigate_to(str(left))
        win.right_panel.current_model().navigate_to(str(right))
        _wait_panel_paths(qtbot, win, left, right)
        win._set_active_panel(win.left_panel)
        win.retranslate_ui()
        assert win.windowTitle() == "[左] LeftFolder"
        win._set_active_panel(win.right_panel)
        assert win.windowTitle() == "[右] RightFolder"
    finally:
        i18n.set_language(prev_lang)


def test_sync_macos_centered_title_returns_false_off_darwin_or_headless(monkeypatch):
    from atbcmder.platform import macos

    class DummyWindow:
        def winId(self):
            return 123

    monkeypatch.setattr(macos.sys, "platform", "linux")
    assert macos.sync_macos_centered_title(DummyWindow(), title="[Left] Docs") is False

    monkeypatch.setattr(macos.sys, "platform", "darwin")
    monkeypatch.setattr(macos, "_is_headless_or_testing", lambda: True)
    assert macos.sync_macos_centered_title(DummyWindow(), title="[Left] Docs") is False


def test_sync_macos_centered_title_layout_and_updates(monkeypatch, tmp_path):
    import contextlib
    import sys
    import types
    from atbcmder.platform import macos

    class FakeConstraint:
        def __init__(self, kind, anchor=None, constant=0.0):
            self.kind = kind
            self.anchor = anchor
            self.constant = constant
            self.priority = None
            self.active = False

        def setPriority_(self, priority):
            self.priority = priority

        def setActive_(self, active):
            self.active = active

    class FakeAnchor:
        def __init__(self, name):
            self.name = name

        def constraintEqualToAnchor_(self, other):
            return FakeConstraint("eq", other)

        def constraintEqualToConstant_(self, constant):
            return FakeConstraint("const", constant=constant)

        def constraintGreaterThanOrEqualToAnchor_constant_(self, other, constant):
            return FakeConstraint("gte", other, constant)

        def constraintLessThanOrEqualToAnchor_constant_(self, other, constant):
            return FakeConstraint("lte", other, constant)

    class FakeView:
        def __init__(self, name="view"):
            self.name = name
            self._superview = None
            self.subviews = []
            self.hidden = False
            self.image = None
            self.alpha = 1.0
            self.text = ""
            self.color = None
            self.font = None
            self.line_break = None
            self.orientation = None
            self.alignment = None
            self.spacing = None
            self.detaches_hidden = None
            self.translates = None
            self.arranged = []
            self.hit_tests_when_transparent = None

        def setHitTestsWhenTransparent_(self, val):
            self.hit_tests_when_transparent = val

        def superview(self):
            return self._superview

        def addSubview_(self, child):
            child._superview = self
            self.subviews.append(child)

        def removeFromSuperview(self):
            if self._superview and self in self._superview.subviews:
                self._superview.subviews.remove(self)
            self._superview = None

        def respondsToSelector_(self, _sel):
            return True

        def setHidden_(self, hidden):
            self.hidden = hidden

        def setImage_(self, img):
            self.image = img

        def setAlphaValue_(self, alpha):
            self.alpha = alpha

        def setStringValue_(self, text):
            self.text = text

        def setTextColor_(self, color):
            self.color = color

        def setFont_(self, font):
            self.font = font

        def setLineBreakMode_(self, mode):
            self.line_break = mode

        def setOrientation_(self, orientation):
            self.orientation = orientation

        def setAlignment_(self, alignment):
            self.alignment = alignment

        def setSpacing_(self, spacing):
            self.spacing = spacing

        def setDetachesHiddenViews_(self, detaches):
            self.detaches_hidden = detaches

        def setTranslatesAutoresizingMaskIntoConstraints_(self, translates):
            self.translates = translates

        def setAccessibilityElement_(self, _val):
            pass

        def setContentCompressionResistancePriority_forOrientation_(self, _prio, _orient):
            pass

        def addArrangedSubview_(self, child):
            self.arranged.append(child)

        def centerXAnchor(self):
            return FakeAnchor(f"{self.name}.centerX")

        def centerYAnchor(self):
            return FakeAnchor(f"{self.name}.centerY")

        def leadingAnchor(self):
            return FakeAnchor(f"{self.name}.leading")

        def trailingAnchor(self):
            return FakeAnchor(f"{self.name}.trailing")

        def widthAnchor(self):
            return FakeAnchor(f"{self.name}.width")

        def heightAnchor(self):
            return FakeAnchor(f"{self.name}.height")

    class FakeStackView(FakeView):
        @classmethod
        def alloc(cls):
            return cls("stack")

        def initWithFrame_(self, _frame):
            return self

    class FakeImageView(FakeView):
        @classmethod
        def alloc(cls):
            return cls("icon")

        def initWithFrame_(self, _frame):
            return self

    class FakeLabel(FakeView):
        @classmethod
        def labelWithString_(cls, text):
            inst = cls("label")
            inst.text = text
            return inst

    class FakeIcon:
        def __init__(self, path):
            self.path = path
            self.size = None

        def setSize_(self, size):
            self.size = size

    titlebar_container = FakeView("titlebar_container")
    titlebar = FakeView("titlebar")
    titlebar_container.addSubview_(titlebar)
    close_btn = FakeView("close")
    zoom_btn = FakeView("zoom")
    doc_btn = FakeView("doc")
    titlebar.addSubview_(close_btn)
    titlebar.addSubview_(zoom_btn)
    titlebar.addSubview_(doc_btn)
    activated_constraints = []

    class FakeNSWindow:
        def __init__(self):
            self.title_visibility = None

        def respondsToSelector_(self, _sel):
            return True

        def setTitleVisibility_(self, val):
            self.title_visibility = val

        def standardWindowButton_(self, btn_id):
            return {
                0: close_btn,
                2: zoom_btn,
                4: doc_btn,
            }.get(btn_id)

    ns_window = FakeNSWindow()

    class FakeNSView:
        def window(self):
            return ns_window

    class FakeConstraintCls:
        @staticmethod
        def activateConstraints_(constraints):
            activated_constraints.extend(constraints)

    fake_appkit = types.SimpleNamespace(
        NSWindowTitleHidden=1,
        NSWindowCloseButton=0,
        NSWindowZoomButton=2,
        NSWindowDocumentIconButton=4,
        NSZeroRect=(0, 0, 0, 0),
        NSUserInterfaceLayoutOrientationHorizontal=0,
        NSLayoutAttributeCenterY=11,
        NSLayoutConstraintOrientationHorizontal=0,
        NSLineBreakByTruncatingMiddle=5,
        NSStackView=FakeStackView,
        NSImageView=FakeImageView,
        NSTextField=FakeLabel,
        NSFont=types.SimpleNamespace(titleBarFontOfSize_=lambda _sz: "titleBarFont"),
        NSColor=types.SimpleNamespace(
            windowFrameTextColor=lambda: "active_color",
            secondaryLabelColor=lambda: "inactive_color",
        ),
        NSWorkspace=types.SimpleNamespace(
            sharedWorkspace=lambda: types.SimpleNamespace(iconForFile_=lambda p: FakeIcon(p))
        ),
        NSMakeSize=lambda w, h: (w, h),
        NSLayoutConstraint=FakeConstraintCls,
    )

    class FakeNoClassError(Exception):
        pass

    fake_objc = types.SimpleNamespace(
        nosuchclass_error=FakeNoClassError,
        lookUpClass=lambda _name: (_ for _ in ()).throw(FakeNoClassError()),
        autorelease_pool=contextlib.nullcontext,
        objc_object=lambda c_void_p: FakeNSView(),
    )

    class DummyWindow:
        def winId(self):
            return 42

    win = DummyWindow()
    folder = tmp_path / "Docs"
    folder.mkdir()

    monkeypatch.setattr(macos.sys, "platform", "darwin")
    monkeypatch.setattr(macos, "_is_headless_or_testing", lambda: False)
    monkeypatch.setitem(sys.modules, "AppKit", fake_appkit)
    monkeypatch.setitem(sys.modules, "objc", fake_objc)
    monkeypatch.delattr(macos._centered_title_view_class, "_cls", raising=False)

    assert macos.sync_macos_centered_title(win, title="[Left] Docs", file_path=str(folder), active=True) is True
    assert ns_window.title_visibility == 1
    assert doc_btn.hidden is True
    assert titlebar_container.hit_tests_when_transparent is True
    assert len(titlebar.subviews) == 4  # close, zoom, doc, centered stack
    state = win._macos_centered_title_state
    assert state["label"].text == "[Left] Docs"
    assert state["icon_view"].hidden is False
    assert state["icon_view"].image.path == str(folder)
    assert state["icon_view"].image.size == (16.0, 16.0)
    assert state["label"].color == "active_color"
    assert state["icon_view"].alpha == 1.0

    cx = next(c for c in activated_constraints if c.anchor and c.anchor.name == "titlebar.centerX")
    cy = next(c for c in activated_constraints if c.anchor and c.anchor.name == "titlebar.centerY")
    leading = next(c for c in activated_constraints if c.anchor and c.anchor.name == "zoom.trailing")
    trailing = next(c for c in activated_constraints if c.anchor and c.anchor.name == "titlebar.trailing")
    assert cx.priority == 500.0
    assert cy.kind == "eq"
    assert leading.kind == "gte" and leading.constant == 12.0
    assert trailing.kind == "lte" and trailing.constant == -12.0

    # Idempotent update: no duplicate stack view, updates text/icon/active state.
    assert macos.sync_macos_centered_title(win, title="[Right] Remote", file_path="", active=False) is True
    assert len(titlebar.subviews) == 4
    assert state["label"].text == "[Right] Remote"
    assert state["icon_view"].hidden is True
    assert state["icon_view"].image is None
    assert state["label"].color == "inactive_color"
    assert state["icon_view"].alpha == 0.5


def test_panel_switch_syncs_macos_centered_title(main_win, qtbot):
    win, left, right = main_win
    win.left_panel.current_model().navigate_to(str(left))
    win.right_panel.current_model().navigate_to(str(right))
    _wait_panel_paths(qtbot, win, left, right)
    with patch.object(win, "_sync_macos_centered_title") as mock_sync:
        win._set_active_panel(win.right_panel)
        assert mock_sync.called
        assert win.windowTitle() == "[Right] RightFolder"
        mock_sync.reset_mock()
        win.toggle_panel_focus()
        assert mock_sync.called
        assert win.windowTitle() == "[Left] LeftFolder"


def test_apply_macos_titlebar_style_enables_hit_testing_when_transparent(monkeypatch):
    import sys
    import types
    from atbcmder.platform import macos

    calls = {"sep": None, "transparent": None, "bg": None, "hit_test": None}

    class FakeContainer:
        def respondsToSelector_(self, _sel):
            return True

        def setHitTestsWhenTransparent_(self, val):
            calls["hit_test"] = val

    class FakeTitlebar:
        def superview(self):
            return FakeContainer()

    class FakeCloseBtn:
        def superview(self):
            return FakeTitlebar()

    class FakeNSWindow:
        def respondsToSelector_(self, _sel):
            return True

        def setTitlebarSeparatorStyle_(self, val):
            calls["sep"] = val

        def setBackgroundColor_(self, val):
            calls["bg"] = val

        def setTitlebarAppearsTransparent_(self, val):
            calls["transparent"] = val

        def standardWindowButton_(self, _btn_id):
            return FakeCloseBtn()

    class FakeNSView:
        def window(self):
            return FakeNSWindow()

    fake_appkit = types.SimpleNamespace(
        NSWindowCloseButton=0,
        NSColor=types.SimpleNamespace(
            colorWithSRGBRed_green_blue_alpha_=lambda r, g, b, a: (r, g, b, a),
            windowBackgroundColor=lambda: "default_bg",
        ),
    )
    fake_objc = types.SimpleNamespace(objc_object=lambda c_void_p: FakeNSView())

    class DummyWindow:
        def winId(self):
            return 99

    monkeypatch.setattr(macos.sys, "platform", "darwin")
    monkeypatch.setattr(macos, "_is_headless_or_testing", lambda: False)
    monkeypatch.setitem(sys.modules, "AppKit", fake_appkit)
    monkeypatch.setitem(sys.modules, "objc", fake_objc)

    assert macos.apply_macos_titlebar_style(DummyWindow(), unified=True, background_hex="#F2F5F9") is True
    assert calls["sep"] == 1
    assert calls["transparent"] is True
    assert calls["hit_test"] is True


@pytest.mark.parametrize(("pref", "expected_result", "expected_call"), [
    ("Maximize", True, "zoom"),
    (None, True, "zoom"),
    ("Minimize", True, "miniaturize"),
    ("None", False, None),
])
def test_perform_macos_titlebar_double_click_respects_user_default(
    monkeypatch, pref, expected_result, expected_call
):
    import sys
    import types
    from atbcmder.platform import macos

    called = []

    class FakeNSWindow:
        def zoom_(self, _sender):
            called.append("zoom")

        def miniaturize_(self, _sender):
            called.append("miniaturize")

    class FakeNSView:
        def window(self):
            return FakeNSWindow()

    fake_appkit = types.SimpleNamespace(
        NSUserDefaults=types.SimpleNamespace(
            standardUserDefaults=lambda: types.SimpleNamespace(
                stringForKey_=lambda _key: pref
            )
        )
    )
    fake_objc = types.SimpleNamespace(objc_object=lambda c_void_p: FakeNSView())

    class DummyWindow:
        def winId(self):
            return 77

    monkeypatch.setattr(macos.sys, "platform", "darwin")
    monkeypatch.setattr(macos, "_is_headless_or_testing", lambda: False)
    monkeypatch.setitem(sys.modules, "AppKit", fake_appkit)
    monkeypatch.setitem(sys.modules, "objc", fake_objc)

    assert macos.perform_macos_titlebar_double_click(DummyWindow()) is expected_result
    assert called == ([expected_call] if expected_call else [])


def test_toolbar_double_click_triggers_only_on_spacer_or_blank_area(qtbot, monkeypatch):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QToolBar, QToolButton, QWidget
    from atbcmder.ui.main_window_toolbar import _MacToolbarTitlebarDoubleClickFilter

    host = QWidget()
    qtbot.addWidget(host)
    toolbar = QToolBar(host)
    btn = QToolButton(toolbar)
    btn.setText("Refresh")
    toolbar.addWidget(btn)
    spacer = QWidget(toolbar)
    spacer.setProperty("toolbar_spacer_widget", True)
    spacer.setMinimumWidth(80)
    toolbar.addWidget(spacer)
    toolbar.resize(300, 40)
    host.show()

    dbl_filter = _MacToolbarTitlebarDoubleClickFilter(host, toolbar)
    toolbar.installEventFilter(dbl_filter)
    spacer.installEventFilter(dbl_filter)

    calls = []
    monkeypatch.setattr(
        "atbcmder.platform.macos.perform_macos_titlebar_double_click",
        lambda w: calls.append(w) or True,
    )

    def _dbl(pos: QPointF) -> QMouseEvent:
        return QMouseEvent(
            QEvent.Type.MouseButtonDblClick,
            pos,
            pos,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )

    # Double-clicking spacer triggers titlebar action.
    assert dbl_filter.eventFilter(spacer, _dbl(QPointF(10, 10))) is True
    assert calls == [host]

    # Double-clicking toolbar button does NOT trigger titlebar action.
    calls.clear()
    btn_center = QPointF(btn.geometry().center())
    assert dbl_filter.eventFilter(toolbar, _dbl(btn_center)) is False
    assert calls == []
