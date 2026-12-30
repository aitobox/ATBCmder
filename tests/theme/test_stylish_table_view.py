import pytest
from PySide6.QtCore import Qt, QRect
from PySide6.QtWidgets import QTableView, QApplication
from atbcmder.ui.delegates import MacFileItemDelegate
from atbcmder.core.theme_manager import ThemeManager

def test_mac_file_item_delegate(qtbot):
    ThemeManager.instance().apply("stylish")
    view = QTableView()
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    qtbot.addWidget(view)
    
    assert delegate is not None
    assert delegate.CORNER_RADIUS == 5
    assert delegate.INSET_MARGIN_X == 4
    
    ThemeManager.instance().apply("classic")


def test_mac_file_item_delegate_typography(qtbot):
    from PySide6.QtGui import QFont, QStandardItemModel
    from PySide6.QtWidgets import QStyleOptionViewItem

    model = QStandardItemModel(1, 4)
    view = QTableView()
    view.setModel(model)
    delegate = MacFileItemDelegate(view)
    qtbot.addWidget(view)

    # Column 2 (Size)
    idx_size = model.index(0, 2)
    opt_size = QStyleOptionViewItem()
    delegate.initStyleOption(opt_size, idx_size)
    assert opt_size.font.styleHint() != QFont.StyleHint.Monospace
    assert bool(opt_size.displayAlignment & Qt.AlignmentFlag.AlignRight)

    # Column 3 (Modified Date)
    idx_date = model.index(0, 3)
    opt_date = QStyleOptionViewItem()
    delegate.initStyleOption(opt_date, idx_date)
    assert opt_date.font.styleHint() != QFont.StyleHint.Monospace

    # Column 0 (Name)
    idx_name = model.index(0, 0)
    opt_name = QStyleOptionViewItem()
    delegate.initStyleOption(opt_name, idx_name)
    assert opt_name.font.styleHint() != QFont.StyleHint.Monospace


def test_file_panel_dynamic_delegate_swapping(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.ui.delegates import MacFileItemDelegate, RenameDelegate

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.add_tab(str(tmp_path))

    # Test classic theme
    ThemeManager.instance().apply("classic")
    for tab in panel.tabs:
        delegate = tab.table_view.itemDelegate()
        assert isinstance(delegate, RenameDelegate)
        assert not isinstance(delegate, MacFileItemDelegate)

    # Switch to stylish theme
    ThemeManager.instance().apply("stylish")
    for tab in panel.tabs:
        delegate = tab.table_view.itemDelegate()
        assert isinstance(delegate, MacFileItemDelegate)

    # The retired "dark" theme is stylish with a dark appearance: same delegate.
    ThemeManager.instance().apply("dark")
    for tab in panel.tabs:
        delegate = tab.table_view.itemDelegate()
        assert isinstance(delegate, MacFileItemDelegate)

    # Cleanup
    ThemeManager.instance().apply("classic")


def test_mac_file_item_delegate_selection_colors(qtbot):
    from PySide6.QtGui import QStandardItemModel, QStandardItem, QPixmap, QPainter, QColor
    from PySide6.QtWidgets import QStyleOptionViewItem, QStyle

    ThemeManager.instance().apply("stylish")
    model = QStandardItemModel(2, 4)
    item0 = QStandardItem("file1.txt")
    item1 = QStandardItem("file2.txt")
    model.setItem(0, 0, item0)
    model.setItem(1, 0, item1)

    view = QTableView()
    view.setModel(model)
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    qtbot.addWidget(view)
    view.show()

    # Verify paint renders without error on a pixmap
    pix = QPixmap(200, 30)
    painter = QPainter(pix)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 200, 30)
    opt.state = QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus
    delegate.paint(painter, opt, model.index(0, 0))
    painter.end()

    ThemeManager.instance().apply("classic")


def test_get_monospace_families_no_missing_fonts():
    from atbcmder.ui.delegates import _get_monospace_families
    from PySide6.QtGui import QFontDatabase

    families = _get_monospace_families()
    assert isinstance(families, list)
    assert len(families) > 0
    # Must not contain uninstalled or non-existent fonts like "SF Mono" or generic "monospace"
    assert "SF Mono" not in families
    assert "monospace" not in families

    system_families = set(QFontDatabase.families())
    # All returned families must actually exist in the font database
    for family in families:
        assert family in system_families


def test_mac_file_item_delegate_capsule_and_metadata_hierarchy(qtbot):
    from PySide6.QtGui import QImage, QPainter, QStandardItem, QStandardItemModel
    from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

    tm = ThemeManager.instance()
    tm.apply("stylish", "light")
    tokens = tm.tokens()

    model = QStandardItemModel(1, 4)
    model.setItem(0, 0, QStandardItem("Document.pdf"))
    model.setItem(0, 2, QStandardItem("1.2 MB"))
    delegate = MacFileItemDelegate()

    def paint_cell(col: int, state) -> QImage:
        img = QImage(200, 32, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.white)
        painter = QPainter(img)
        opt = QStyleOptionViewItem()
        opt.rect = QRect(0, 0, 200, 32)
        opt.state = state
        delegate.paint(painter, opt, model.index(0, col))
        painter.end()
        return img

    # Normal metadata column uses secondary text, name uses primary text.
    name_img = paint_cell(0, QStyle.StateFlag.State_None)
    size_img = paint_cell(2, QStyle.StateFlag.State_None)
    assert any(
        name_img.pixelColor(x, y).name().upper() == tokens.text
        for x in range(20, 120) for y in range(6, 26)
    )
    assert any(
        size_img.pixelColor(x, y).name().upper() == tokens.secondary
        for x in range(100, 196) for y in range(6, 26)
    )

    # Single-column selected capsule keeps outer corner pixels on tokens.surface.
    sel_img = paint_cell(0, QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus)
    assert sel_img.pixelColor(0, 0).name().upper() == tokens.surface
    assert sel_img.pixelColor(0, 16).name().upper() == tokens.surface
    assert sel_img.pixelColor(180, 16).name().upper() == tokens.file_current

    tm.apply("classic")



# --- Stylish redesign: zebra, amber groups, cursor-on-marked, gutter, size bars ---

from types import SimpleNamespace

from PySide6.QtCore import QSortFilterProxyModel
from PySide6.QtGui import QImage, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

from atbcmder.core.fs_model import COL_IDX
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
from atbcmder.ui.delegates import ThumbnailItemDelegate
from atbcmder.ui.file_row_style import RowState, resolve_row_style

_ROW_H = 24
_COL_W = 100


@pytest.fixture
def stylish_tokens():
    tm = ThemeManager.instance()
    tm.apply("stylish", "light")
    yield tm.tokens()
    tm.apply("classic")


@pytest.fixture
def hc_tokens(monkeypatch):
    tm = ThemeManager.instance()
    tm.apply("stylish", "light")
    tokens = resolve_tokens(AppearanceState(dark=False, high_contrast=True))
    assert tokens.hairline == tokens.border
    monkeypatch.setattr(tm, "_tokens", tokens)
    yield tokens
    monkeypatch.undo()
    tm.apply("classic")


def _hex(image: QImage, x: int, y: int) -> str:
    return image.pixelColor(x, y).name().upper()


def _paint_grid(model, rows: int, cols: int, state=QStyle.StateFlag.State_None) -> QImage:
    """Paint every visible cell of *model* like a table view would, without a widget."""
    delegate = MacFileItemDelegate()
    image = QImage(cols * _COL_W, rows * _ROW_H, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    for r in range(rows):
        for c in range(cols):
            opt = QStyleOptionViewItem()
            opt.rect = QRect(c * _COL_W, r * _ROW_H, _COL_W, _ROW_H)
            opt.state = state
            delegate.paint(painter, opt, model.index(r, c))
    painter.end()
    return image


def _sorted_marked_proxy(active_row: int = -1):
    """Source rows 1 and 3 are not adjacent, but become visual rows 0 and 1 once sorted."""
    source = QStandardItemModel(4, 3)
    for row, name in enumerate(("c", "a", "d", "b")):
        source.setItem(row, 0, QStandardItem(name))
    source._selected = {1, 3}
    source._active_row = active_row
    proxy = QSortFilterProxyModel()
    proxy.setSourceModel(source)
    proxy.sort(0, Qt.SortOrder.AscendingOrder)
    assert [proxy.index(r, 0).data() for r in range(4)] == ["a", "b", "c", "d"]
    return source, proxy


def test_zebra_rows_alternate_surface_tint(stylish_tokens):
    model = QStandardItemModel(4, 3)
    image = _paint_grid(model, 4, 3)
    for r in range(4):
        expected = stylish_tokens.zebra if r % 2 else stylish_tokens.surface
        assert _hex(image, 150, r * _ROW_H + 12) == expected
        assert _hex(image, 1, r * _ROW_H + 12) == expected


def test_sorted_proxy_marked_rows_merge_into_one_amber_group(stylish_tokens):
    source, proxy = _sorted_marked_proxy()
    image = _paint_grid(proxy, 4, 3)
    tokens = stylish_tokens
    rail_left = MacFileItemDelegate.INSET_MARGIN_X
    rail_right = 3 * _COL_W - MacFileItemDelegate.INSET_MARGIN_X - 1
    # No internal seam: the shared boundary between the two marked rows stays amber fill.
    for y in range(_ROW_H - 3, _ROW_H + 3):
        for x in (60, 150, 250):
            assert _hex(image, x, y) == tokens.marked, (x, y)
    # Outer rails run unbroken through the shared boundary.
    for y in range(8, 2 * _ROW_H - 8):
        assert _hex(image, rail_left, y) == tokens.marked_border, y
        assert _hex(image, rail_right, y) == tokens.marked_border, y
    # The group is closed above and below.
    assert _hex(image, 150, 1) == tokens.marked_border
    assert _hex(image, 150, 2 * _ROW_H - 2) == tokens.marked_border
    assert _hex(image, 150, 2 * _ROW_H - 1) == tokens.zebra
    # Unmarked neighbour keeps its plain zebra/surface background.
    assert _hex(image, 150, 2 * _ROW_H + 12) == tokens.surface
    assert source._selected == {1, 3}


def test_unsorted_source_rows_do_not_group(stylish_tokens):
    source = QStandardItemModel(3, 3)
    source._selected = {0, 2}
    image = _paint_grid(source, 3, 3)
    # Each marked row is its own closed capsule.
    assert _hex(image, 150, _ROW_H - 2) == stylish_tokens.marked_border
    assert _hex(image, 150, 2 * _ROW_H + 1) == stylish_tokens.marked_border


def test_cursor_on_marked_keeps_amber_and_draws_inset_ring(stylish_tokens):
    tokens = stylish_tokens
    _source, proxy = _sorted_marked_proxy(active_row=3)  # visual row 1 ("b")
    image = _paint_grid(proxy, 4, 3, QStyle.StateFlag.State_HasFocus)
    style = resolve_row_style(tokens, RowState(current=True, marked=True, focused=True))
    ring = style.cursor_outline
    assert ring is not None and ring != tokens.marked_border
    top = _ROW_H
    mid = top + _ROW_H // 2
    rail_left = MacFileItemDelegate.INSET_MARGIN_X
    rail_right = 3 * _COL_W - MacFileItemDelegate.INSET_MARGIN_X - 1
    # Amber fill preserved inside the ring.
    assert _hex(image, 150, mid) == tokens.marked
    # Outer amber rails stay continuous; the ring sits 1px inside them.
    assert _hex(image, rail_left, mid) == tokens.marked_border
    assert _hex(image, rail_left + 1, mid) == ring
    assert _hex(image, rail_right, mid) == tokens.marked_border
    assert _hex(image, rail_right - 1, mid) == ring
    for y in range(8, 2 * _ROW_H - 8):
        assert _hex(image, rail_left, y) == tokens.marked_border, y
    # The ring spans every column (top and bottom edges), but the group has no seam above it.
    for x in (60, 150, 250):
        assert _hex(image, x, top + 2) == ring, x
        assert _hex(image, x, top + _ROW_H - 3) == ring, x
        assert _hex(image, x, top) == tokens.marked, x


def test_mark_gutter_collapses_in_normal_mode(stylish_tokens):
    tokens = stylish_tokens
    model = QStandardItemModel(2, 1)
    model.setItem(0, 0, QStandardItem("MMMM"))
    model.setItem(1, 0, QStandardItem("MMMM"))
    model._selected = {1}
    image = _paint_grid(model, 2, 1)
    # Text starts right inside the capsule (well before 22px) and does not shift on marked rows.
    first_ink_normal = min(
        x for x in range(6, _COL_W) for y in range(4, 20) if _hex(image, x, y) != tokens.surface
    )
    first_ink_marked = min(
        x for x in range(6, _COL_W) for y in range(_ROW_H + 4, _ROW_H + 20)
        if _hex(image, x, y) not in (tokens.marked, tokens.marked_border)
    )
    assert first_ink_normal < MacFileItemDelegate.MARK_SLOT_WIDTH
    assert first_ink_marked == first_ink_normal

    # Empty-name marked row paints no check badge in the collapsed gutter.
    blank = QStandardItemModel(1, 1)
    blank._selected = {0}
    blank_img = _paint_grid(blank, 1, 1)
    assert all(
        _hex(blank_img, x, y) == tokens.marked
        for x in range(8, 20) for y in range(6, 18)
    )


def test_mark_gutter_reserved_with_badge_in_high_contrast(stylish_tokens, hc_tokens):
    tokens = hc_tokens
    model = QStandardItemModel(2, 1)
    model.setItem(0, 0, QStandardItem("MMMM"))
    model.setItem(1, 0, QStandardItem("MMMM"))
    model._selected = {1}
    delegate = MacFileItemDelegate()
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 200, _ROW_H)
    hc_hint = delegate.sizeHint(opt, model.index(0, 0)).width()
    image = _paint_grid(model, 2, 1)
    # Amber check badge (fill + cut-out checkmark) drawn inside the reserved 22px gutter.
    gutter_colors = {
        _hex(image, x, y)
        for x in range(8, 20) for y in range(_ROW_H + 5, _ROW_H + 18)
    }
    assert tokens.marked_border in gutter_colors
    assert tokens.marked in gutter_colors
    first_ink = min(x for x in range(_COL_W) for y in range(4, 20) if _hex(image, x, y) != tokens.surface)
    assert first_ink >= MacFileItemDelegate.MARK_SLOT_WIDTH
    # sizeHint reserves the 22px mark gutter in HC vs 4px capsule inset in normal mode.
    ThemeManager.instance()._tokens = stylish_tokens
    normal_hint = delegate.sizeHint(opt, model.index(0, 0)).width()
    assert hc_hint - normal_hint == MacFileItemDelegate.MARK_SLOT_WIDTH - MacFileItemDelegate.INSET_MARGIN_X


class _SizedModel(QStandardItemModel):
    """Duck-typed listing model exposing entry_at()/max_visible_size()."""

    def __init__(self, entries, max_size):
        super().__init__(len(entries), COL_IDX["size"] + 2)
        self._entries = entries
        self._max = max_size

    def entry_at(self, row):
        return self._entries[row] if 0 <= row < len(self._entries) else None

    def max_visible_size(self):
        return self._max


def _entry(size, is_dir=False, name="f"):
    return SimpleNamespace(name=name, size=size, is_dir=is_dir)


def _paint_size_cell(model, row=0, state=QStyle.StateFlag.State_None) -> QImage:
    delegate = MacFileItemDelegate()
    image = QImage(200, _ROW_H, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 200, _ROW_H)
    opt.state = state
    delegate.paint(painter, opt, model.index(row, COL_IDX["size"]))
    painter.end()
    return image


@pytest.mark.parametrize(
    ("is_dir", "marked", "current", "focused", "token"),
    [
        (True, False, False, False, "size_bar_dir"),
        (False, False, False, False, "size_bar_file"),
        (False, True, False, False, "size_bar_marked"),
        (True, True, True, True, "size_bar_marked"),
        (False, False, True, True, "size_bar_current"),
        (True, False, True, False, "size_bar_file"),
    ],
)
def test_size_bar_colour_follows_row_state(stylish_tokens, is_dir, marked, current, focused, token):
    model = _SizedModel([_entry(500, is_dir)], 1000)
    model._selected = {0} if marked else set()
    model._active_row = 0 if current else -1
    state = QStyle.StateFlag.State_HasFocus if focused else QStyle.StateFlag.State_None
    image = _paint_size_cell(model, state=state)
    expected = getattr(stylish_tokens, token)
    # Track = 200 - 8 = 192px; 50% -> 96px bar right-aligned at x = 196.
    assert _hex(image, 110, 4) == expected
    assert _hex(image, 194, 12) == expected
    assert _hex(image, 98, 12) != expected
    assert _hex(image, 110, 1) != expected  # 3px vertical inset


def test_size_bar_minimum_width_and_full_ratio(stylish_tokens):
    tokens = stylish_tokens
    full = _paint_size_cell(_SizedModel([_entry(5000)], 1000))
    assert _hex(full, 5, 12) == tokens.size_bar_file
    assert _hex(full, 3, 12) == tokens.surface
    tiny = _paint_size_cell(_SizedModel([_entry(21)], 1000))  # 2.1% -> clamped to 6px
    assert _hex(tiny, 193, 12) == tokens.size_bar_file
    assert _hex(tiny, 188, 12) == tokens.surface


@pytest.mark.parametrize(
    ("entries", "max_size"),
    [
        ([_entry(19)], 1000),  # < 2%
        ([_entry(0)], 1000),
        ([_entry(-1, is_dir=True)], 1000),  # uncalculated directory
        ([_entry(1000, is_dir=True, name="..")], 1000),
        ([_entry(500)], 0),
    ],
)
def test_size_bar_skipped(stylish_tokens, entries, max_size):
    image = _paint_size_cell(_SizedModel(entries, max_size))
    tokens = stylish_tokens
    bars = {tokens.size_bar_dir, tokens.size_bar_file}
    assert not any(_hex(image, x, y) in bars for x in range(4, 196) for y in range(3, 21))


def test_size_bar_skipped_for_models_without_max_visible_size(stylish_tokens):
    model = QStandardItemModel(1, COL_IDX["size"] + 2)
    model.setItem(0, COL_IDX["size"], QStandardItem("1.2 MB"))
    model.entry_at = lambda row: _entry(500)
    image = _paint_size_cell(model)
    tokens = stylish_tokens
    bars = {tokens.size_bar_dir, tokens.size_bar_file}
    assert not any(_hex(image, x, y) in bars for x in range(4, 196) for y in range(3, 21))
    assert any(_hex(image, x, y) == tokens.secondary for x in range(100, 196) for y in range(4, 20))


def test_size_text_over_bar_uses_primary_text(stylish_tokens):
    model = _SizedModel([_entry(1000)], 1000)
    model.setItem(0, COL_IDX["size"], QStandardItem("888 MB"))
    image = _paint_size_cell(model)
    colours = {_hex(image, x, y) for x in range(100, 196) for y in range(4, 20)}
    assert stylish_tokens.text in colours
    assert stylish_tokens.secondary not in colours


def _paint_thumbnail(model, state) -> QImage:
    delegate = ThumbnailItemDelegate()
    image = QImage(120, 140, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 120, 140)
    opt.state = state
    delegate.paint(painter, opt, model.index(0, 0))
    painter.end()
    return image


@pytest.mark.parametrize("focused", [True, False])
def test_thumbnail_cursor_on_marked_rim_and_amber_badge(stylish_tokens, focused):
    tokens = stylish_tokens
    model = QStandardItemModel(1, 1)
    model.setItem(0, 0, QStandardItem("file.txt"))
    model._selected = {0}
    model._active_row = 0
    state = QStyle.StateFlag.State_HasFocus if focused else QStyle.StateFlag.State_None
    image = _paint_thumbnail(model, state)
    style = resolve_row_style(tokens, RowState(current=True, marked=True, focused=focused))
    assert _hex(image, 2, 70) == style.cursor_outline
    assert _hex(image, 60, 40) == tokens.marked
    assert _hex(image, 104, 7) == tokens.marked_border


def test_thumbnail_marked_rim_without_cursor(stylish_tokens):
    tokens = stylish_tokens
    model = QStandardItemModel(1, 1)
    model.setItem(0, 0, QStandardItem("file.txt"))
    model._selected = {0}
    image = _paint_thumbnail(model, QStyle.StateFlag.State_None)
    assert _hex(image, 2, 70) == tokens.marked_border
    assert _hex(image, 60, 40) == tokens.marked


def test_file_table_view_repaints_adjacent_row_on_selection_changed(qtbot, qapp, stylish_tokens):
    from atbcmder.core.fs_model import FileEntry, FileSystemModel
    from atbcmder.ui.file_table_view import FileTableView

    model = FileSystemModel()
    model._entries = [
        FileEntry.virtual("alpha.txt", is_dir=False, size=10),
        FileEntry.virtual("beta.txt", is_dir=False, size=20),
        FileEntry.virtual("gamma.txt", is_dir=False, size=30),
    ]
    view = FileTableView(model)
    qtbot.addWidget(view)
    view.setItemDelegate(MacFileItemDelegate(view))
    painted_rows: list[int] = []

    class _SpyDelegate(MacFileItemDelegate):
        def paint(self, painter, option, index):
            painted_rows.append(index.row())
            super().paint(painter, option, index)

    view.setItemDelegate(_SpyDelegate(view))
    view.resize(400, 160)
    view.show()
    qapp.processEvents()

    # Mark row 0 first, then mark adjacent row 1: row 0 must also repaint so its bottom border merges.
    model.toggle_selection(0)
    qapp.processEvents()
    painted_rows.clear()

    model.toggle_selection(1)
    qapp.processEvents()
    assert 0 in painted_rows and 1 in painted_rows

    # Unmarking row 1 must repaint row 0 again so its closed bottom border returns.
    painted_rows.clear()
    model.toggle_selection(1)
    qapp.processEvents()
    assert 0 in painted_rows


def test_file_table_view_repaints_size_bars_when_max_visible_size_changes(qtbot, qapp, stylish_tokens):
    from atbcmder.core.fs_model import FileEntry, FileSystemModel
    from atbcmder.ui.file_table_view import FileTableView

    model = FileSystemModel()
    model.beginResetModel()
    model._entries = [
        FileEntry.virtual("dir_a", is_dir=True, size=-1),
        FileEntry.virtual("big.bin", is_dir=False, size=100),
    ]
    model._invalidate_summary_cache(emit=False)
    model.endResetModel()
    view = FileTableView(model)
    qtbot.addWidget(view)
    painted_cells: list[tuple[int, int]] = []

    class _SpyDelegate(MacFileItemDelegate):
        def paint(self, painter, option, index):
            painted_cells.append((index.row(), index.column()))
            super().paint(painter, option, index)

    view.setItemDelegate(_SpyDelegate(view))
    view.resize(500, 160)
    view.show()
    qapp.processEvents()

    # Updating dir_a to 1000 changes max_visible_size() from 100 -> 1000, so big.bin's bar must repaint.
    painted_cells.clear()
    model.set_entry_size(0, 1000)
    qapp.processEvents()
    assert (1, COL_IDX["size"]) in painted_cells

    # Updating a non-max row (100 -> 200) keeps max_visible_size() at 1000, so other rows stay untouched.
    painted_cells.clear()
    model.set_entry_size(1, 200)
    qapp.processEvents()
    assert (0, COL_IDX["size"]) not in painted_cells


def test_file_table_view_set_model_reconnects_source_signals(qtbot, qapp, stylish_tokens):
    from atbcmder.core.fs_model import FileEntry, FileSystemModel
    from atbcmder.ui.file_table_view import FileTableView

    m1 = FileSystemModel()
    m1._entries = [FileEntry.virtual("one.txt", is_dir=False, size=10)]
    m2 = FileSystemModel()
    m2._entries = [FileEntry.virtual("two.txt", is_dir=False, size=100)]

    view = FileTableView(m1)
    qtbot.addWidget(view)
    painted: list[int] = []

    class _SpyDelegate(MacFileItemDelegate):
        def paint(self, painter, option, index):
            painted.append(index.row())
            super().paint(painter, option, index)

    view.setItemDelegate(_SpyDelegate(view))
    view.resize(400, 120)
    view.show()
    qapp.processEvents()

    proxy = QSortFilterProxyModel()
    proxy.setSourceModel(m2)
    view.setModel(proxy)
    qapp.processEvents()

    painted.clear()
    m1.toggle_selection(0)
    qapp.processEvents()
    assert painted == []

    m2.toggle_selection(0)
    qapp.processEvents()
    assert 0 in painted

