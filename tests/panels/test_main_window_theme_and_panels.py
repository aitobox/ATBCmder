"""Regression tests for Batch 5 Core Theme, MainWindow, Panels, Tables, and Action Icons."""
from __future__ import annotations

import inspect
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QRect, QSortFilterProxyModel, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QColor, QDropEvent, QImage, QKeyEvent, QMouseEvent, QPainter, QPalette, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QApplication,
    QMenu,
    QMessageBox,
    QStyle,
    QStyleOptionViewItem,
    QTextEdit,
    QToolButton,
)

from atbcmder.core import config as config_mod
from atbcmder.core.config import Config
from atbcmder.core.fs_model import FileEntry, FileSystemModel
from atbcmder.core.tab_lock import LOCK_DIRS_IN_NEW_TAB, LOCK_NO_NAVIGATION
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
from atbcmder.core.toolbar_manager import ToolbarManager
from atbcmder.ui.delegates import ColorTagDelegate
from atbcmder.ui.empty_state import EmptyStateWidget
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.file_table_view import FileTableView
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.middle_toolbar import MiddleToolBarWidget
from atbcmder.ui.thumbnail_view import ThumbnailView
from atbcmder.ui.utils import get_action_icon, invalidate_icon_cache


@pytest.fixture(autouse=True)
def _isolated_config_and_theme(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate Config persistence and restore ThemeManager state per test."""
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config_mod, "_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(config_mod, "_CONFIG_FILE", cfg_dir / "atbcmder.xml")
    Config._instance = None

    tm = ThemeManager.instance()
    prev_theme = tm.get_theme()
    yield
    tm.apply(prev_theme)
    Config._instance = None


def _collect_menu_actions(menu: QMenu) -> list:
    """Recursively collect all actions inside *menu* and any submenus."""
    found = []
    for act in menu.actions():
        found.append(act)
        sub = act.menu()
        if sub is not None:
            found.extend(_collect_menu_actions(sub))
    return found


def _icon_bytes(icon) -> bytes:
    """Return raw RGBA pixel bytes for a 24x24 icon render."""
    pixmap = icon.pixmap(24, 24)
    assert not pixmap.isNull()
    img = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    return bytes(img.constBits())


def test_p1_24_theme_manager_tokens_and_icon_cache_before_notify(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    """P1-24: ThemeManager.apply computes target tokens before notifying and clears icon cache for all themes."""
    tm = ThemeManager.instance()
    observed: list[tuple[str, str, str]] = []
    cache_clears: list[str] = []

    def on_changed(theme: str) -> None:
        tok = tm.tokens()
        observed.append((theme, tok.window, tok.surface))

    monkeypatch.setattr("atbcmder.ui.utils.invalidate_icon_cache", lambda: cache_clears.append(tm.get_theme()))
    tm.theme_changed.connect(on_changed)
    try:
        tm.apply("stylish", "dark")
        tm.apply("stylish", "light")
        tm.apply("classic")
        tm.apply("stylish", "system")
    finally:
        tm.theme_changed.disconnect(on_changed)

    dark_expected = resolve_tokens(AppearanceState(dark=True))
    light_expected = resolve_tokens(AppearanceState(dark=False))
    classic_expected = resolve_tokens(AppearanceState(dark=False), stylish=False)
    assert observed[:3] == [
        ("stylish", dark_expected.window, dark_expected.surface),
        ("stylish", light_expected.window, light_expected.surface),
        ("classic", classic_expected.window, classic_expected.surface),
    ]
    assert observed[3][0] == "stylish"
    assert observed[3][1:] == (tm.tokens().window, tm.tokens().surface)
    assert cache_clears == ["stylish", "stylish", "classic", "stylish"]


def test_p1_25_dark_qss_textedit_list_table_borders_and_palette_preserved(qapp: QApplication) -> None:
    """P1-25: Dark QSS defines borders & disabled surfaces for editors/lists/tables without clobbering editor QPalette."""
    tokens = resolve_tokens(AppearanceState(dark=True))
    qss = build_stylish_qss(tokens)

    assert "QTextEdit, QPlainTextEdit {" in qss
    assert f"border: 1px solid {tokens.border};" in qss
    assert "QTextEdit:disabled, QPlainTextEdit:disabled {" in qss
    assert f"background: {tokens.window};" in qss
    assert "QGroupBox QTextEdit, QGroupBox QPlainTextEdit {" in qss
    assert "QListWidget," in qss
    assert "QGroupBox QTableView," in qss
    assert "QGroupBox QTableWidget {" in qss

    prev_ss = qapp.styleSheet()
    try:
        qapp.setStyleSheet(qss)
        editor = QTextEdit()
        pal = editor.palette()
        pal.setColor(QPalette.ColorRole.Base, QColor("#123456"))
        editor.setPalette(pal)
        assert editor.palette().color(QPalette.ColorRole.Base).name() == "#123456"
    finally:
        qapp.setStyleSheet(prev_ss)


def test_p1_40_color_tag_delegate_paints_non_stylish_background() -> None:
    """P1-40: ColorTagDelegate paints cell background/selection under non-stylish themes."""
    tm = ThemeManager.instance()
    tm.apply("classic")

    model = QStandardItemModel(1, 1)
    item = QStandardItem()
    item.setData(["red"], Qt.ItemDataRole.DisplayRole)
    item.setData(QColor("#abcdef"), Qt.ItemDataRole.BackgroundRole)
    model.setItem(0, 0, item)

    delegate = ColorTagDelegate()
    image = QImage(48, 24, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))

    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 48, 24)
    opt.state = QStyle.StateFlag.State_Enabled

    painter = QPainter(image)
    try:
        delegate.paint(painter, opt, model.index(0, 0))
    finally:
        painter.end()

    # Corner pixel (outside centered dot) must carry the row background rather than transparent alpha=0.
    corner = image.pixelColor(2, 2)
    assert corner.alpha() == 255
    assert corner.name().lower() == "#abcdef"


def test_p1_50_empty_state_theme_tokens_and_cleanup(qtbot) -> None:
    """P1-50: EmptyStateWidget uses ThemeManager tokens (no #6E6E73/px) and disconnects on cleanup/close."""
    tm = ThemeManager.instance()
    w = EmptyStateWidget("No Results", "Try another query", icon_name="search")
    qtbot.addWidget(w)

    title_ss = w.title_label.styleSheet()
    desc_ss = w.desc_label.styleSheet()
    assert "#6E6E73" not in desc_ss
    assert "px" not in title_ss
    assert "px" not in desc_ss
    assert tm.tokens().text in title_ss
    assert tm.tokens().secondary in desc_ss

    with patch.dict(sys.modules, {"qdarktheme": MagicMock()}):
        tm.apply("dark")
        assert tm.tokens().secondary in w.desc_label.styleSheet()
        w.cleanup()
        dark_desc_ss = w.desc_label.styleSheet()
        tm.apply("light")
        # After cleanup, widget no longer mutates its stylesheet from theme_changed.
        assert w.desc_label.styleSheet() == dark_desc_ss

    w2 = EmptyStateWidget("Another", "Desc")
    w2.close()
    tm.theme_changed.emit("stylish")


def test_p1_80_middle_toolbar_non_flat_theme_aware(qtbot) -> None:
    """P1-80: MiddleToolBarWidget non-flat buttons follow ThemeManager dark/light tokens instead of #FFFFFF."""
    tm = ThemeManager.instance()
    cfg = Config()
    cfg.set("middle_toolbar", "flat_buttons", False)

    widget = MiddleToolBarWidget(None, None)
    qtbot.addWidget(widget)
    tdef = ToolbarManager().get_toolbar("middle")
    assert tdef is not None
    widget.populate(tdef, lambda *_a: None, None)

    # Non-flat buttons are a classic-theme style (stylish draws its own flat buttons).
    tm.apply("classic")
    try:
        widget.apply_appearance(cfg)
        tok = tm.tokens()
        buttons = widget.findChildren(QToolButton)
        assert len(buttons) > 0
        btn_ss = buttons[0].styleSheet()
        assert tok.surface in btn_ss
        assert tok.text in btn_ss
        assert tok.border in btn_ss
    finally:
        tm.apply("stylish")


def test_p1_52_search_results_tab_connects_lock_signals(qtbot, tmp_path: Path) -> None:
    """P1-52: FilePanel.add_search_results_tab connects locked_navigation_requested and locked_navigation_refused."""
    sample = tmp_path / "hit.txt"
    sample.write_text("ok", encoding="utf-8")
    sub = tmp_path / "subdir"
    sub.mkdir()

    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)

    panel.add_search_results_tab([str(sample)], title="Matches")
    tab = panel.current_tab()
    assert tab is not None
    initial_count = len(panel.tabs)

    with patch.object(panel, "add_tab", wraps=panel.add_tab) as mock_add:
        tab.lock_mode = LOCK_DIRS_IN_NEW_TAB
        tab.locked_navigation_requested.emit(str(sub))
        mock_add.assert_called_once()
        assert mock_add.call_args[0][0] == str(sub)
        assert len(panel.tabs) == initial_count + 1

    panel.tab_widget.setCurrentWidget(tab)
    with patch.object(panel, "show_status_message") as mock_status:
        tab.lock_mode = LOCK_NO_NAVIGATION
        tab.locked_navigation_refused.emit(str(sub))
        mock_status.assert_called_once()


def test_p1_53_shown_file_table_view_clamps_columns_to_viewport(qtbot, tmp_path: Path) -> None:
    """P1-53: Shown FileTableView in default average mode fits visible columns without horizontal overflow."""
    for i in range(6):
        (tmp_path / f"very_long_filename_sample_entry_number_{i}_padding_text.txt").write_text(
            "data", encoding="utf-8"
        )

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 6, timeout=2000)

    table = FileTableView(model)
    qtbot.addWidget(table)
    table.resize(540, 320)
    table.show()
    qtbot.waitUntil(lambda: table.viewport().width() > 0, timeout=1000)
    table._auto_fit_columns("average")
    QApplication.processEvents()

    vp_w = table.viewport().width()
    vis_sum = sum(table.columnWidth(c) for c in range(model.columnCount()) if not table.isColumnHidden(c))
    assert vis_sum <= vp_w
    assert table.horizontalScrollBar().maximum() == 0
    model.shutdown()


def test_p1_117_dirty_widths_proxy_selection_and_thumbnail_view_parity(qtbot, tmp_path: Path) -> None:
    """P1-117: FileTableView persists dirty widths on close; both views map proxy selection & align ThumbnailView."""
    for name in ("alpha.txt", "bravo.txt", "charlie.txt", "delta.txt"):
        (tmp_path / name).write_text("x", encoding="utf-8")

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 5, timeout=2000)

    proxy = QSortFilterProxyModel()
    proxy.setSourceModel(model)
    proxy.sort(0, Qt.SortOrder.DescendingOrder)

    # 1. FileTableView dirty width persistence + proxy Shift+click mapping
    table = FileTableView(model, side="left")
    qtbot.addWidget(table)
    table.setModel(proxy)
    table.resize(500, 320)
    table.show()
    QApplication.processEvents()

    model.deselect_all()
    table._anchor_row = 1
    row3_center = table.visualRect(proxy.index(3, 0)).center()
    ev = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        row3_center.toPointF(),
        row3_center.toPointF(),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
    )
    table.mousePressEvent(ev)
    expected_src = {proxy.mapToSource(proxy.index(r, 0)).row() for r in (1, 2, 3)}
    assert model.selected_indices == expected_src

    table._width_dirty = True
    with patch.object(table, "_persist_widths", wraps=table._persist_widths) as mock_persist:
        table.close()
        mock_persist.assert_called_once()

    # 2. ThumbnailView proxy Shift+click mapping, edit state, Key_Slash, rubberband ".." exclusion, and dropEvent
    thumb = ThumbnailView(model)
    qtbot.addWidget(thumb)
    thumb.setModel(proxy)
    thumb.resize(500, 320)
    thumb.show()
    QApplication.processEvents()

    model.deselect_all()
    thumb._anchor_row = 1
    t_center = thumb.visualRect(proxy.index(3, 0)).center()
    tev = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        t_center.toPointF(),
        t_center.toPointF(),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
    )
    thumb.mousePressEvent(tev)
    assert model.selected_indices == expected_src

    # Verify edit / closeEditor guards keyPressEvent via EditingState and model._is_editing
    thumb.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
    model._is_editing = False
    edit_idx = proxy.index(1, 0)
    assert thumb.edit(edit_idx, QAbstractItemView.EditTrigger.AllEditTriggers, None) is True
    assert model._is_editing is True
    assert thumb.state() == QAbstractItemView.State.EditingState
    emitted_activated: list[FileEntry] = []
    thumb.activated_entry.connect(emitted_activated.append)
    ret_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    thumb.keyPressEvent(ret_ev)
    assert emitted_activated == []
    editor_widget = thumb.indexWidget(edit_idx) or thumb.findChild(QTextEdit) or thumb
    thumb.closeEditor(editor_widget, QAbstractItemDelegate.EndEditHint.NoHint)
    assert model._is_editing is False

    slash_hits: list[str] = []
    thumb.quick_search_triggered.connect(slash_hits.append)
    slash_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Slash, Qt.KeyboardModifier.NoModifier, "/")
    thumb.keyPressEvent(slash_ev)
    assert slash_hits == ["/"]

    # Rubberband selection excludes ".." even when proxy/direct model has ".." at row 0
    thumb.setModel(model)
    QApplication.processEvents()
    model.deselect_all()
    parent_rect = thumb.visualRect(model.index(0, 0))
    file_rect = thumb.visualRect(model.index(1, 0))
    bg_pos = QPoint(thumb.viewport().width() - 5, thumb.viewport().height() - 5)
    assert not thumb.indexAt(bg_pos).isValid()
    thumb.mousePressEvent(
        QMouseEvent(
            QEvent.Type.MouseButtonPress,
            bg_pos.toPointF(),
            bg_pos.toPointF(),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    thumb.mouseMoveEvent(
        QMouseEvent(
            QEvent.Type.MouseMove,
            parent_rect.topLeft().toPointF(),
            parent_rect.topLeft().toPointF(),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert 0 not in model.selected_indices
    assert 1 in model.selected_indices
    assert file_rect.isValid()
    thumb.mouseReleaseEvent(
        QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            parent_rect.topLeft().toPointF(),
            parent_rect.topLeft().toPointF(),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert thumb._rubberband_active is False

    # Drop onto subdirectory folder card respects Cmd/Ctrl -> MoveAction and emits drop_requested
    subdir = tmp_path / "aaa_sub"
    subdir.mkdir()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: any(e.name == "aaa_sub" for e in model.entries), timeout=2000)
    sub_row = next(i for i, e in enumerate(model.entries) if e.name == "aaa_sub")
    sub_center = thumb.visualRect(model.index(sub_row, 0)).center()

    dropped: list[tuple[list[str], str, Qt.DropAction]] = []
    thumb.drop_requested.connect(lambda paths, dest, act: dropped.append((paths, dest, act)))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(tmp_path / "alpha.txt"))])
    drop_ev = QDropEvent(
        sub_center.toPointF(),
        Qt.DropAction.CopyAction | Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.ControlModifier,
    )
    thumb.dropEvent(drop_ev)
    assert len(dropped) == 1
    assert dropped[0][1] == str(subdir)
    assert dropped[0][2] == Qt.DropAction.MoveAction
    model.shutdown()


def test_p1_57_execute_command_signature_inspection_and_no_double_exec(qtbot) -> None:
    """P1-57: execute_command inspects underlying bound cmd_* signature and never double-executes on error."""
    window = MainWindow()
    qtbot.addWidget(window)

    qv_calls: list[tuple[tuple, dict]] = []
    sel_calls: list[tuple[tuple, dict]] = []
    err_calls: list[int] = []

    def fake_qv(checked: bool = False) -> None:
        qv_calls.append(((checked,), {}))

    def fake_sel(event: QKeyEvent | None = None) -> None:
        sel_calls.append(((event,), {}))

    def fake_boom() -> None:
        err_calls.append(1)
        raise RuntimeError("handler boom")

    window.cmd_QuickView = fake_qv  # type: ignore[method-assign]
    window.cmd_SelectOrDeselectFile = fake_sel  # type: ignore[method-assign]
    window._test_boom = fake_boom  # type: ignore[attr-defined]
    assert hasattr(inspect, "signature")

    key_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
    window.execute_command("cm_QuickView", event=key_ev)
    assert qv_calls == [((False,), {})]

    window.execute_command("cm_SelectOrDeselectFile", event=key_ev)
    assert sel_calls == [((key_ev,), {})]

    window.cmd_About = fake_boom  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="handler boom"):
        window.execute_command("cm_About", event=key_ev)
    assert len(err_calls) == 1

    # Also verify a TypeError raised *inside* an event-accepting handler does NOT fall back and execute twice.
    inner_calls: list[int] = []

    def fake_inner_type_error(event: QKeyEvent | None = None) -> None:
        inner_calls.append(1)
        raise TypeError("internal type mismatch")

    window.cmd_SelectOrDeselectFile = fake_inner_type_error  # type: ignore[method-assign]
    with pytest.raises(TypeError, match="internal type mismatch"):
        window.execute_command("cm_SelectOrDeselectFile", event=key_ev)
    assert len(inner_calls) == 1


def test_p1_58_active_panel_skips_quick_view_panel(qtbot) -> None:
    """P1-58: MainWindow.active_panel skips panels where Quick View is active / holds focus."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    window.active_panel = window.left_panel
    window.right_panel.set_quick_view_mode(True)
    with patch.object(QApplication, "focusWidget", return_value=window.right_panel._quick_view_container):
        assert window.active_panel is window.left_panel


def test_p1_59_context_menu_actions_show_shortcuts(qtbot, tmp_path: Path) -> None:
    """P1-59: Context menu actions with shortcuts expose setShortcutVisibleInContextMenu(True)."""
    (tmp_path / "item.txt").write_text("hi", encoding="utf-8")
    window = MainWindow()
    qtbot.addWidget(window)
    window.left_panel.current_model().navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: window.left_panel.current_model().rowCount() >= 2, timeout=2000)

    fg_menu = window.show_context_menu(QPoint(10, 10), window.left_panel, background=False, exec_menu=False)
    bg_menu = window.show_context_menu(QPoint(10, 10), window.left_panel, background=True, exec_menu=False)
    assert fg_menu is not None and bg_menu is not None

    for menu in (fg_menu, bg_menu):
        with_shortcuts = [a for a in _collect_menu_actions(menu) if not a.shortcut().isEmpty()]
        assert len(with_shortcuts) > 0
        assert all(a.isShortcutVisibleInContextMenu() for a in with_shortcuts)


def test_p1_60_vfs_temp_upload_defer_and_external_cleanup(qtbot, tmp_path: Path) -> None:
    """P1-60: VFS editor temp unlink defers during active upload; external VFS temps clean up on fail/close."""
    window = MainWindow()
    qtbot.addWidget(window)

    # 1. Deferred editor temp unlink during active upload
    editor_tmp = tmp_path / "vfs_edit.txt"
    editor_tmp.write_text("edited", encoding="utf-8")

    class FakeSig:
        def __init__(self) -> None:
            self._cbs: list = []

        def connect(self, cb) -> None:
            self._cbs.append(cb)

        def emit(self, *args) -> None:
            for cb in list(self._cbs):
                cb(*args)

    fake_editor = SimpleNamespace(file_saved=FakeSig(), closed=FakeSig())
    exists_during_upload: list[bool] = []

    def fake_upload(vfs_path: str, local_path: str) -> bool:
        fake_editor.closed.emit()
        exists_during_upload.append(editor_tmp.exists())
        return True

    with (
        patch.object(window, "_upload_vfs_temp", side_effect=fake_upload),
        patch.object(window, "_on_editor_file_saved"),
    ):
        window._wire_vfs_editor_temp_lifecycle(fake_editor, "vfs://sftp://host/file.txt", str(editor_tmp))
        fake_editor.file_saved.emit(str(editor_tmp))
        assert exists_during_upload == [True]
        assert not editor_tmp.exists()

    # 2. External VFS temp tracking: cleaned up on launch failure and on window close
    fail_tmp = tmp_path / "ext_fail.bin"
    fail_tmp.write_text("x", encoding="utf-8")
    ok_tmp = tmp_path / "ext_ok.bin"
    ok_tmp.write_text("y", encoding="utf-8")

    mock_driver = MagicMock()
    mock_driver.local_path.return_value = None

    class _FakeTmp:
        def __init__(self, path: str) -> None:
            self.name = path

        def close(self) -> None:
            return None

        def __enter__(self) -> "_FakeTmp":
            return self

        def __exit__(self, *args: object) -> bool:
            return False

    with (
        patch("atbcmder.ui.main_window.VFSSessionCache") as mock_cache,
        patch("atbcmder.core.file_type_detector.is_viewer_supported", return_value=False),
        patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=False),
        patch.object(window, "_show_panel_message") as mock_msg,
    ):
        mock_cache.get_session.return_value = None
        mock_cache.get_or_connect.return_value = mock_driver
        with patch("tempfile.NamedTemporaryFile", return_value=_FakeTmp(str(fail_tmp))):
            window._open_vfs_file("vfs://sftp://host/app.bin")
        assert not fail_tmp.exists()
        assert str(fail_tmp) not in window._external_vfs_temps
        mock_msg.assert_called_once()

    with (
        patch("atbcmder.ui.main_window.VFSSessionCache") as mock_cache,
        patch("atbcmder.core.file_type_detector.is_viewer_supported", return_value=False),
        patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True),
    ):
        mock_cache.get_session.return_value = None
        mock_cache.get_or_connect.return_value = mock_driver
        with patch("tempfile.NamedTemporaryFile", return_value=_FakeTmp(str(ok_tmp))):
            window._open_vfs_file("vfs://sftp://host/app2.bin")
        assert ok_tmp.exists()
        assert str(ok_tmp) in window._external_vfs_temps

    ev = QCloseEvent()
    window._close_event(ev)
    assert not ok_tmp.exists()
    assert window._external_vfs_temps == set()


def test_p1_61_audio_open_file_and_cmd_view_vfs_filtering(qtbot, tmp_path: Path) -> None:
    """P1-61: _open_file opens audio filepath directly; cmd_View skips None/'..' and resolves vfs:// audio."""
    song = tmp_path / "track.mp3"
    song.write_bytes(b"ID3")
    window = MainWindow()
    qtbot.addWidget(window)

    mock_player = MagicMock()
    with patch("atbcmder.ui.main_window.AudioPlayerDialog", return_value=mock_player) as mock_dlg_cls:
        window._open_file(str(song))
        mock_dlg_cls.assert_called_once_with([str(song)], 0, window)

    window._active_audio_player = None
    vfs_audio = FileEntry.virtual("remote.mp3", is_dir=False, size=10, path="vfs://sftp://host/remote.mp3")
    dotdot = FileEntry.virtual("..", is_dir=True, size=0, path=str(tmp_path.parent))
    model = window.active_panel.current_model()
    model._entries = [dotdot, vfs_audio]
    model._selected = {0, 1}

    with (
        patch.object(window, "_resolve_vfs_audio_path", return_value=str(song)) as mock_resolve,
        patch("atbcmder.ui.main_window.AudioPlayerDialog", return_value=mock_player) as mock_dlg_cls,
    ):
        window.cmd_View()
        mock_resolve.assert_called_once_with("vfs://sftp://host/remote.mp3")
        mock_dlg_cls.assert_called_once_with([str(song)], 0, window)


def test_p1_62_cmd_wipe_registers_worker_and_marks_file_op(qtbot, tmp_path: Path) -> None:
    """P1-62: cmd_Wipe registers WipeWorker in _active_workers/_worker_dialogs and enables file_op_in_progress."""
    target = tmp_path / "wipe_me.txt"
    target.write_text("secret", encoding="utf-8")
    window = MainWindow()
    qtbot.addWidget(window)
    window.left_panel.current_model().navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: window.left_panel.current_model().rowCount() >= 2, timeout=2000)

    model = window.left_panel.current_model()
    row = next(i for i, e in enumerate(model.entries) if e.name == "wipe_me.txt")
    model._selected = {row}

    with (
        patch("atbcmder.ui.main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes),
        patch("atbcmder.ui.main_window.WipeWorker.start"),
        patch("atbcmder.ui.main_window.FileOpProgressDialog.exec", return_value=0),
    ):
        window.cmd_Wipe()
        worker = window._op_worker
        assert worker in window._active_workers
        assert window._worker_dialogs.get(worker) is window._op_dialog
        assert model._file_op_in_progress is True
        worker.finished.emit(True, "done")
        assert model._file_op_in_progress is False
        assert worker not in window._active_workers


def test_p1_63_guard_search_results_copy_destination(qtbot, tmp_path: Path) -> None:
    """P1-63: cmd_CopySamePanel and _handle_copy_move refuse search:// destinations cleanly."""
    src_file = tmp_path / "item.txt"
    src_file.write_text("hi", encoding="utf-8")
    window = MainWindow()
    qtbot.addWidget(window)
    window.left_panel.add_search_results_tab([str(src_file)], title="Find")
    window.active_panel = window.left_panel
    window.left_panel.current_model()._selected = {0}

    with patch("atbcmder.ui.main_window.QMessageBox.warning") as mock_warn:
        window.cmd_CopySamePanel()
        mock_warn.assert_called_once()

    # Now switch active to local right_panel and copy toward search:// left_panel
    window.right_panel.current_model().navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: window.right_panel.current_model().rowCount() >= 2, timeout=2000)
    rmodel = window.right_panel.current_model()
    row = next(i for i, e in enumerate(rmodel.entries) if e.name == "item.txt")
    rmodel._selected = {row}
    window.active_panel = window.right_panel

    fake_dlg = MagicMock()
    fake_dlg.result = SimpleNamespace(accepted=True, dest_path="search://Find", options=None)
    with (
        patch("atbcmder.ui.main_window.CopyDialog", return_value=fake_dlg),
        patch("atbcmder.ui.main_window.QMessageBox.warning") as mock_warn,
    ):
        window._handle_copy_move(False)
        mock_warn.assert_called_once()


def test_p1_64_open_file_and_disconnect_use_panel_message_not_statusbar(qtbot, tmp_path: Path) -> None:
    """P1-64: _open_file fallback error and cmd_NetworkDisconnect route via _show_panel_message."""
    bin_file = tmp_path / "unknown.custombin"
    bin_file.write_bytes(b"\x00\x01\x02")
    window = MainWindow()
    qtbot.addWidget(window)

    with (
        patch.object(window, "_show_panel_message") as mock_panel_msg,
        patch.object(window.statusBar(), "showMessage") as mock_sb_msg,
        patch("atbcmder.core.file_type_detector.is_viewer_supported", return_value=False),
        patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=False),
    ):
        window._open_file(str(bin_file))
        mock_panel_msg.assert_called_once()
        mock_sb_msg.assert_not_called()

    window.active_panel.current_model()._path = "vfs://sftp://host/dir"
    with (
        patch.object(window, "_show_panel_message") as mock_panel_msg,
        patch.object(window.statusBar(), "showMessage") as mock_sb_msg,
        patch("atbcmder.vfs.session_cache.VFSSessionCache.disconnect"),
    ):
        window.cmd_NetworkDisconnect()
        mock_panel_msg.assert_called_once()
        mock_sb_msg.assert_not_called()


def test_p1_65_close_event_checks_open_editors_and_cancels_calcs(qtbot) -> None:
    """P1-65: _close_event asks open editors to close and cancels background space/dir calcs."""
    window = MainWindow()
    qtbot.addWidget(window)

    blocking_editor = MagicMock()
    blocking_editor.close.return_value = False
    window._open_editors.append(blocking_editor)
    ev1 = QCloseEvent()
    window._close_event(ev1)
    assert not ev1.isAccepted()

    window._open_editors.clear()
    closing_editor = MagicMock()
    closing_editor.close.return_value = True
    window._open_editors.append(closing_editor)

    space_calc = MagicMock()
    dir_calc = MagicMock()
    window._active_space_calc = space_calc
    window._active_dir_calc = dir_calc

    ev2 = QCloseEvent()
    window._close_event(ev2)
    assert ev2.isAccepted()
    closing_editor.close.assert_called_once()
    space_calc.cancel.assert_called_once()
    dir_calc.cancel.assert_called_once()
    assert window._active_space_calc is None
    assert window._active_dir_calc is None


def test_p1_142_distinct_icons_and_valid_svgs(qtbot, tmp_path: Path) -> None:
    """P1-142: New SVG assets parse cleanly and Open / Reveal / Properties / Paste produce distinct icons."""
    icons_dir = Path("src/atbcmder/resources/icons/lucide")
    for svg_name in ("edit-paste.svg", "reveal-finder.svg"):
        svg_path = icons_dir / svg_name
        assert svg_path.exists()
        ET.fromstring(svg_path.read_text(encoding="utf-8"))

    invalidate_icon_cache()
    open_icon = get_action_icon("cm_Execute")
    reveal_icon = get_action_icon(None, icon_name="reveal-finder")
    props_icon = get_action_icon("cm_Properties")
    paste_icon = get_action_icon("cm_PasteFromClipboard")
    copy_icon = get_action_icon("cm_Copy")
    cut_icon = get_action_icon("cm_Cut")

    payloads = [
        _icon_bytes(open_icon),
        _icon_bytes(reveal_icon),
        _icon_bytes(props_icon),
        _icon_bytes(paste_icon),
        _icon_bytes(copy_icon),
        _icon_bytes(cut_icon),
    ]
    assert len(set(payloads)) == len(payloads)

    # Also confirm MainWindow context menu renders distinct icons on Open / Reveal / Properties / Paste.
    (tmp_path / "doc.txt").write_text("hi", encoding="utf-8")
    window = MainWindow()
    qtbot.addWidget(window)
    window.left_panel.current_model().navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: window.left_panel.current_model().rowCount() >= 2, timeout=2000)

    fg_menu = window.show_context_menu(QPoint(10, 10), window.left_panel, background=False, exec_menu=False)
    assert fg_menu is not None
    by_text = {a.text(): a for a in _collect_menu_actions(fg_menu) if a.text()}
    open_act = next(a for t, a in by_text.items() if t.startswith("Open") and "With" not in t and "Terminal" not in t)
    reveal_act = by_text[next(t for t in by_text if "Reveal" in t or "File Manager" in t)]
    props_act = by_text[next(t for t in by_text if "Properties" in t)]
    menu_payloads = {_icon_bytes(open_act.icon()), _icon_bytes(reveal_act.icon()), _icon_bytes(props_act.icon())}
    assert len(menu_payloads) == 3
