"""Rows retain contrast and source selection through proxy chains."""
import itertools
import pytest
from PySide6.QtCore import Qt, QRect, QSortFilterProxyModel
from PySide6.QtGui import QImage, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem, QTableView
from atbcmder.core.theme_tokens import AppearanceState, contrast_ratio, resolve_tokens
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
