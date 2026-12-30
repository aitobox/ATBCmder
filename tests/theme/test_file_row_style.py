"""Rows retain contrast and source selection through proxy chains."""
import itertools
import pytest
from PySide6.QtCore import Qt, QRect, QSortFilterProxyModel
from PySide6.QtGui import QImage, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem, QTableView
from atbcmder.core.theme_tokens import AppearanceState, contrast_ratio, ensure_contrast, resolve_tokens
from atbcmder.ui.file_row_style import RowState, resolve_row_style
from atbcmder.ui.delegates import MacFileItemDelegate
from atbcmder.core.theme_manager import ThemeManager


@pytest.mark.parametrize("dark", [False, True])
def test_row_states_are_readable(dark):
    tokens = resolve_tokens(AppearanceState(dark=dark))
    for values in itertools.product((False, True), repeat=6):
        state = RowState(*values)
        style = resolve_row_style(tokens, state)
        assert contrast_ratio(style.foreground, style.background) >= 4.5
        assert style.show_mark is state.marked
        if state.current:
            assert style.background == resolve_row_style(tokens, RowState(state.current, state.marked, not state.hovered, state.focused, state.active_window, state.drop_target)).background


@pytest.mark.parametrize("high_contrast", [False, True])
@pytest.mark.parametrize("dark", [False, True])
def test_extended_row_states_are_readable(dark, high_contrast):
    tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=high_contrast))
    for values in itertools.product((False, True), repeat=9):
        state = RowState(*values)
        style = resolve_row_style(tokens, state)
        assert contrast_ratio(style.foreground, style.background) >= 4.5
        assert style.show_mark is state.marked
        # Only marked rows group or carry a layered cursor ring.
        assert style.group_top is (state.marked and state.marked_prev)
        assert style.group_bottom is (state.marked and state.marked_next)
        assert (style.cursor_outline is not None) is (state.marked and state.current)


def test_row_state_positional_arguments_stay_backward_compatible():
    state = RowState(True, False, False, True, True, False)
    assert (state.odd_row, state.marked_prev, state.marked_next) == (False, False, False)


@pytest.mark.parametrize("dark", [False, True])
def test_zebra_and_hover_backgrounds(dark):
    tokens = resolve_tokens(AppearanceState(dark=dark))
    assert resolve_row_style(tokens, RowState()).background == tokens.surface
    assert resolve_row_style(tokens, RowState(odd_row=True)).background == tokens.zebra
    hovered = resolve_row_style(tokens, RowState(hovered=True, odd_row=True))
    assert hovered.background == tokens.hover
    assert hovered.outline is None
    assert resolve_row_style(tokens, RowState(odd_row=True)).outline is None


@pytest.mark.parametrize(("dark", "high_contrast"), list(itertools.product((False, True), repeat=2)))
def test_marked_rows_are_warm_amber_groups(dark, high_contrast):
    tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=high_contrast))
    style = resolve_row_style(tokens, RowState(marked=True, odd_row=True, marked_prev=True))
    assert style.background == tokens.marked
    assert style.foreground == tokens.marked_text
    assert style.outline == tokens.marked_border
    assert style.outline_width == (2.0 if high_contrast else 1.0)
    assert (style.group_top, style.group_bottom) == (True, False)
    assert style.cursor_outline is None


@pytest.mark.parametrize(("dark", "high_contrast"), list(itertools.product((False, True), repeat=2)))
def test_cursor_on_marked_keeps_amber_and_layers_cursor_ring(dark, high_contrast):
    tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=high_contrast))
    active = resolve_row_style(tokens, RowState(current=True, marked=True, focused=True, marked_next=True))
    assert active.background == tokens.marked
    assert active.foreground == tokens.marked_text
    assert active.outline == tokens.marked_border
    assert active.group_bottom is True
    assert active.cursor_outline == ensure_contrast(tokens.focus, tokens.marked, 3)
    assert active.cursor_outline_width == (2.0 if high_contrast else 1.5)
    assert contrast_ratio(active.cursor_outline, tokens.marked) >= 3.0

    inactive = resolve_row_style(tokens, RowState(current=True, marked=True, focused=False))
    assert inactive.background == tokens.marked
    assert inactive.cursor_outline == tokens.file_inactive_border
    assert inactive.cursor_outline_width == 1.0


@pytest.mark.parametrize(("dark", "high_contrast"), list(itertools.product((False, True), repeat=2)))
def test_cursor_rows_active_and_inactive(dark, high_contrast):
    tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=high_contrast))
    active = resolve_row_style(tokens, RowState(current=True, focused=True))
    assert active.background == tokens.file_current
    assert active.outline == ensure_contrast(tokens.focus, tokens.file_current, 3)
    assert active.outline_width == (2.0 if high_contrast else 1.0)
    assert active.cursor_outline is None
    for state in (RowState(current=True, focused=False), RowState(current=True, focused=True, active_window=False)):
        inactive = resolve_row_style(tokens, state)
        assert inactive.background == tokens.file_inactive
        assert inactive.outline == tokens.file_inactive_border
        assert inactive.outline_width == 1.0


def test_drop_target_overrides_outline():
    tokens = resolve_tokens(AppearanceState())
    for state in (RowState(drop_target=True), RowState(marked=True, drop_target=True)):
        style = resolve_row_style(tokens, state)
        assert style.outline == ensure_contrast(tokens.focus, style.background, 3)
        assert style.outline_width == 2.0


def test_proxy_row_states_and_hover_do_not_change_selection(qtbot):
    ThemeManager.instance().apply("stylish")
    source = QStandardItemModel()
    source.appendRow(QStandardItem("Alpha"))
    source.appendRow(QStandardItem("Zulu"))
    source._selected = {0}
    source._active_row = 0
    first = QSortFilterProxyModel()
    first.setSourceModel(source)
    first.sort(0, Qt.SortOrder.DescendingOrder)
    proxy = QSortFilterProxyModel()
    proxy.setSourceModel(first)
    view = QTableView()
    qtbot.addWidget(view)
    view.setModel(proxy)
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    view.show()
    view.clearFocus()
    for hover in (0, 1):
        view._hovered_row = hover
        image = QImage(300, 32, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        opt = QStyleOptionViewItem()
        opt.widget = view
        opt.rect = QRect(0, 0, 300, 32)
        delegate.paint(painter, opt, proxy.index(1, 0))
        painter.end()
        expected = resolve_row_style(ThemeManager.instance().tokens(), RowState(current=True, marked=True))
        assert image.pixelColor(270, 16).name().upper() == expected.background
        assert source._selected == {0}
        assert source._active_row == 0


def test_painted_selected_text_matches_resolved_contrast(qtbot):
    ThemeManager.instance().apply("stylish")
    model = QStandardItemModel()
    model.appendRow(QStandardItem("MMMM readable"))
    delegate = MacFileItemDelegate()
    image = QImage(300, 32, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 300, 32)
    option.state = QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus
    delegate.paint(painter, option, model.index(0, 0))
    painter.end()
    tokens = ThemeManager.instance().tokens()
    assert image.pixelColor(270, 16).name().upper() == tokens.file_current
    assert any(image.pixelColor(x, y).name().upper() == tokens.file_current_text
               for x in range(5, 110) for y in range(5, 27))


def test_color_tag_column_keeps_continuous_marked_row(qtbot):
    from atbcmder.ui.delegates import ColorTagDelegate
    ThemeManager.instance().apply("stylish")
    model = QStandardItemModel(1, 8)
    model._selected = {0}
    delegate = ColorTagDelegate()
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 100, 32)
    image = QImage(100, 32, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    delegate.paint(painter, option, model.index(0, 7))
    painter.end()
    assert image.pixelColor(90, 16).name().upper() == ThemeManager.instance().tokens().marked
