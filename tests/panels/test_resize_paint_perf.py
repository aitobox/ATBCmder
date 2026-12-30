"""Deterministic regression tests for paint-path resize performance optimizations."""
from __future__ import annotations

import datetime
from unittest.mock import patch

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

from atbcmder.core.clipboard_service import ClipboardService
from atbcmder.core.config import Config
from atbcmder.core.fs_entry import FileEntry
from atbcmder.core.fs_model import COL_IDX, FileSystemModel
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
from atbcmder.platform.stub_finder import StubFinder
from atbcmder.ui import file_row_style
from atbcmder.ui.delegates import ColorTagDelegate, MacFileItemDelegate
from atbcmder.ui.file_row_style import RowState, resolve_row_style
from atbcmder.ui.file_table_view import FileTableView
from atbcmder.ui.thumbnail_view import ThumbnailView


def test_resolve_row_style_caches_results_and_skips_contrast_recomputation(monkeypatch) -> None:
    """resolve_row_style must cache by (ThemeTokens, RowState) and not recompute contrast."""
    resolve_row_style.cache_clear()
    calls = 0
    real_ensure_contrast = file_row_style.ensure_contrast

    def counting_ensure_contrast(color: str, against: str, minimum: float = 4.5) -> str:
        nonlocal calls
        calls += 1
        return real_ensure_contrast(color, against, minimum)

    monkeypatch.setattr(file_row_style, "ensure_contrast", counting_ensure_contrast)

    tokens = resolve_tokens(AppearanceState(dark=False))
    state = RowState(current=True, marked=True, focused=True, active_window=True)

    first = resolve_row_style(tokens, state)
    calls_after_first = calls
    assert calls_after_first > 0

    for _ in range(50):
        again = resolve_row_style(tokens, state)
        assert again == first

    assert calls == calls_after_first
    info = resolve_row_style.cache_info()
    assert info.hits >= 50
    assert info.misses == 1


def test_file_entry_mtime_str_caches_per_format_and_tracks_mutations() -> None:
    """FileEntry.mtime_str caches per active format and invalidates on format or mtime mutation."""
    cfg = Config()
    orig_long = cfg.get("view", "datetime_format_long", default="%Y-%m-%d %H:%M:%S")
    orig_short = cfg.get("view", "date_format", default="%Y-%m-%d %H:%M")

    ts1 = datetime.datetime(2025, 1, 15, 9, 30, 45).timestamp()
    ts2 = datetime.datetime(2026, 6, 20, 14, 15, 0).timestamp()
    entry = FileEntry.virtual("report.txt", is_dir=False, size=512, mtime=ts1)

    try:
        cfg.set("view", "datetime_format_long", "%Y-%m-%d %H:%M:%S")
        expected_1 = datetime.datetime.fromtimestamp(ts1).strftime("%Y-%m-%d %H:%M:%S")
        assert entry.mtime_str == expected_1

        # Subsequent reads with the same mtime and format must hit the cache (no datetime call).
        with patch("atbcmder.core.fs_entry.datetime") as mock_dt:
            assert entry.mtime_str == expected_1
            mock_dt.datetime.fromtimestamp.assert_not_called()

        # Changing datetime_format_long invalidates the cache immediately.
        cfg.set("view", "datetime_format_long", "%d/%m/%Y")
        expected_fmt2 = datetime.datetime.fromtimestamp(ts1).strftime("%d/%m/%Y")
        assert entry.mtime_str == expected_fmt2

        # Clearing datetime_format_long falls back to date_format.
        cfg.set("view", "datetime_format_long", "")
        cfg.set("view", "date_format", "%Y|%m|%d")
        expected_short = datetime.datetime.fromtimestamp(ts1).strftime("%Y|%m|%d")
        assert entry.mtime_str == expected_short

        # Mutating mtime invalidates the cache immediately.
        entry.mtime = ts2
        expected_ts2 = datetime.datetime.fromtimestamp(ts2).strftime("%Y|%m|%d")
        assert entry.mtime_str == expected_ts2

        # Mutating mtime to 0 returns empty string.
        entry.mtime = 0.0
        assert entry.mtime_str == ""
    finally:
        cfg.set("view", "datetime_format_long", orig_long)
        cfg.set("view", "date_format", orig_short)


def test_file_entry_ext_size_perm_reflect_mutations_and_uninitialized_slots() -> None:
    """Cached FileEntry properties stay accurate after direct attribute mutations."""
    entry = FileEntry.virtual("notes.TXT", is_dir=False, size=1024, mtime=100.0)
    assert entry.ext == "txt"
    assert entry.size_str == "1.0 KB"
    assert entry.perm_str == "----------"

    # Mutate name -> ext updates
    entry.name = "archive.tar.gz"
    assert entry.ext == "gz"

    # Mutate is_dir -> ext becomes empty, dir size sentinel transitions work
    entry.is_dir = True
    assert entry.ext == ""
    entry.size = -1
    assert "DIR" in entry.size_str
    entry.size = -2
    assert "⏳" in entry.size_str
    entry.size = 4096
    assert entry.size_str == "4.0 KB"
    entry.size = -1
    assert "DIR" in entry.size_str

    # Mutate mode -> perm_str updates
    entry.mode = 0o100644
    assert entry.perm_str == "-rw-r--r--"
    entry.mode = 0o040755
    assert entry.perm_str == "drwxr-xr-x"

    # Bare FileEntry.__new__ (without __init__ / virtual) still works safely.
    bare = FileEntry.__new__(FileEntry)
    bare.name = "bare.py"
    bare.is_dir = False
    bare.size = 2048
    bare.mtime = 0.0
    bare.mode = 0o100755
    assert bare.ext == "py"
    assert bare.size_str == "2.0 KB"
    assert bare.mtime_str == ""
    assert bare.perm_str == "-rwxr-xr-x"


def test_fs_model_show_icons_and_theme_color_reuse(qtbot) -> None:
    """FileSystemModel reflects show_icons/theme changes and reuses QColor instances."""
    cfg = Config()
    orig_show_icons = cfg.get("view", "show_icons", default=True)
    tm = ThemeManager.instance()
    orig_theme = tm.get_theme()

    model = FileSystemModel()
    entry = FileEntry.virtual("sample.txt", is_dir=False, size=128, path="/tmp/sample.txt")
    model._entries = [entry]

    try:
        cfg.set("view", "show_icons", True)
        assert model.data(model.index(0, 0), Qt.ItemDataRole.DecorationRole) is not None
        cfg.set("view", "show_icons", False)
        assert model.data(model.index(0, 0), Qt.ItemDataRole.DecorationRole) is None

        # Pre-allocated QColor reuse in classic and stylish themes
        tm.apply("classic")
        c1 = model.data(model.index(0, 0), Qt.ItemDataRole.ForegroundRole)
        c2 = model.data(model.index(0, 0), Qt.ItemDataRole.ForegroundRole)
        assert isinstance(c1, QColor)
        assert c1 is c2

        tm.apply("stylish")
        assert model.data(model.index(0, 0), Qt.ItemDataRole.BackgroundRole) is None
    finally:
        cfg.set("view", "show_icons", orig_show_icons)
        tm.apply(orig_theme)
        model.shutdown()


def test_mac_file_item_delegate_paints_directly_without_qstyle_draw_control(qtbot, monkeypatch) -> None:
    """MacFileItemDelegate must render cells directly via QPainter without QStyle.drawControl."""
    tm = ThemeManager.instance()
    orig_theme = tm.get_theme()
    tm.apply("stylish")

    cfg = Config()
    orig_show_icons = cfg.get("view", "show_icons", default=True)
    cfg.set("view", "show_icons", True)
    clipboard = ClipboardService(bridge=StubFinder())
    monkeypatch.setattr(cfg, "_clipboard_service", clipboard, raising=False)

    model = FileSystemModel()
    e_normal = FileEntry.virtual("alpha_long_file_name.txt", is_dir=False, size=2048, mtime=1700000000.0, path="/tmp/alpha.txt")
    e_cut = FileEntry.virtual("cut_item.txt", is_dir=False, size=512, mtime=1700000000.0, path="/tmp/cut_item.txt")
    model._entries = [e_normal, e_cut]
    model._active_row = 0
    model._selected = {0}
    model._color_tag_cache["/tmp/alpha.txt"] = ["Red", "Blue"]

    view = FileTableView(model)
    qtbot.addWidget(view)
    monkeypatch.setattr(view, "hasFocus", lambda: True)
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    color_delegate = ColorTagDelegate(view)

    style_cls = type(view.style())
    draw_control_calls = 0

    def forbid_draw_control(*args, **kwargs):
        nonlocal draw_control_calls
        draw_control_calls += 1
        raise AssertionError("MacFileItemDelegate.paint must not call QStyle.drawControl")

    monkeypatch.setattr(style_cls, "drawControl", forbid_draw_control)

    try:
        # 1. Name cell: current + marked (has background, mark badge, icon, text)
        img_name = QImage(240, 28, QImage.Format.Format_ARGB32)
        img_name.fill(Qt.GlobalColor.white)
        opt = QStyleOptionViewItem()
        view.initViewItemOption(opt)
        opt.widget = view
        opt.rect = QRect(0, 0, 240, 28)
        opt.decorationSize = QSize(16, 16)
        opt.state = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus

        painter = QPainter(img_name)
        delegate.paint(painter, opt, model.index(0, COL_IDX["name"]))
        painter.end()

        tokens = tm.tokens()
        from atbcmder.ui.file_row_style import RowState, resolve_row_style
        both_style = resolve_row_style(tokens, RowState(current=True, marked=True, focused=True))
        # Current + marked keeps warm amber fill and layers the cursor outline inset inside.
        assert img_name.pixelColor(230, 14).name().upper() == tokens.marked
        assert any(
            img_name.pixelColor(x, y).name().upper() == both_style.cursor_outline
            for x in range(5, 20) for y in range(2, 26)
        )

        # 2. Size cell: right-aligned tabular numerals over proportional marked size bar
        img_size = QImage(120, 28, QImage.Format.Format_ARGB32)
        img_size.fill(Qt.GlobalColor.white)
        opt_size = QStyleOptionViewItem(opt)
        opt_size.rect = QRect(0, 0, 120, 28)
        painter = QPainter(img_size)
        delegate.paint(painter, opt_size, model.index(0, COL_IDX["size"]))
        painter.end()
        # Inset margin outside capsule stays surface; size bar fills inside with marked_text.
        assert img_size.pixelColor(6, 14).name().upper() == tokens.size_bar_marked
        assert any(
            img_size.pixelColor(x, y).name().upper() == tokens.marked_text
            for x in range(60, 118) for y in range(4, 24)
        )

        # 3. Cut file cell: icon dimmed at 0.5 opacity, painter opacity restored to 1.0
        clipboard.cut(["/tmp/cut_item.txt"])
        img_cut = QImage(200, 28, QImage.Format.Format_ARGB32)
        img_cut.fill(Qt.GlobalColor.white)
        opt_cut = QStyleOptionViewItem(opt)
        opt_cut.rect = QRect(0, 0, 200, 28)
        opt_cut.state = QStyle.StateFlag.State_Enabled
        painter = QPainter(img_cut)
        delegate.paint(painter, opt_cut, model.index(1, COL_IDX["name"]))
        assert painter.opacity() == 1.0
        painter.end()

        # 4. ColorTagDelegate in stylish theme delegates row chrome to MacFileItemDelegate
        img_tag = QImage(48, 28, QImage.Format.Format_ARGB32)
        img_tag.fill(Qt.GlobalColor.transparent)
        opt_tag = QStyleOptionViewItem(opt)
        opt_tag.rect = QRect(0, 0, 48, 28)
        painter = QPainter(img_tag)
        color_delegate.paint(painter, opt_tag, model.index(0, COL_IDX["color_tag"]))
        painter.end()
        assert img_tag.pixelColor(2, 14).name().upper() == tokens.marked
        assert any(
            img_tag.pixelColor(x, y).red() > img_tag.pixelColor(x, y).green() + 40
            for x in range(48) for y in range(28)
        )

        # 5. Generic non-FileSystemModel (QStandardItemModel) with custom icon also avoids drawControl
        std_model = QStandardItemModel(1, 2)
        pix = QPixmap(16, 16)
        pix.fill(QColor("#11AA22"))
        item = QStandardItem("generic.txt")
        item.setIcon(QIcon(pix))
        std_model.setItem(0, 0, item)
        img_std = QImage(160, 28, QImage.Format.Format_ARGB32)
        img_std.fill(Qt.GlobalColor.white)
        opt_std = QStyleOptionViewItem()
        opt_std.rect = QRect(0, 0, 160, 28)
        opt_std.decorationSize = QSize(16, 16)
        painter = QPainter(img_std)
        delegate.paint(painter, opt_std, std_model.index(0, 0))
        painter.end()
        # Normal mode collapses the 22px mark gutter: green icon renders at INSET_MARGIN_X + 3 = 7..23.
        assert img_std.pixelColor(15, 14).green() > 150

        assert draw_control_calls == 0
    finally:
        clipboard.clear()
        cfg.set("view", "show_icons", orig_show_icons)
        tm.apply(orig_theme)
        model.shutdown()


def test_thumbnail_view_enables_uniform_item_sizes(qtbot) -> None:
    """ThumbnailView must enable uniformItemSizes to avoid per-item sizeHint during resize."""
    model = FileSystemModel()
    view = ThumbnailView(model)
    qtbot.addWidget(view)
    try:
        assert view.uniformItemSizes() is True
    finally:
        model.shutdown()
