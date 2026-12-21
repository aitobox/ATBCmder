"""The active panel and its cursor row stay distinguishable without colour (issue #448)."""
import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

from atbcmder.core.theme_manager import CLASSIC_QSS, ThemeManager
from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.theme_tokens import AppearanceState, contrast_ratio, resolve_tokens
from atbcmder.ui.delegates import MacFileItemDelegate
from atbcmder.ui.file_row_style import RowState, resolve_row_style


@pytest.mark.parametrize(("dark", "grey"), [(False, "#E3E3E6"), (True, "#3A3A3E")])
def test_inactive_cursor_row_is_neutral_grey(dark, grey):
    tokens = resolve_tokens(AppearanceState(dark=dark))
    style = resolve_row_style(tokens, RowState(current=True, focused=False))
    assert style.background == grey
    assert style.outline is None
    assert contrast_ratio(style.foreground, style.background) >= 4.5


@pytest.mark.parametrize(("dark", "blue"), [(False, "#DCEBFC"), (True, "#284467")])
def test_active_cursor_row_keeps_blue_with_outline(dark, blue):
    tokens = resolve_tokens(AppearanceState(dark=dark))
    style = resolve_row_style(tokens, RowState(current=True, focused=True))
    assert style.background == blue
    assert style.outline is not None
    assert style.outline_width == 1

    hc_tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=True))
    hc_style = resolve_row_style(hc_tokens, RowState(current=True, focused=True))
    assert hc_style.outline is not None
    assert hc_style.outline_width == 2


def test_inactive_row_token_does_not_change_other_inactive_surfaces():
    tokens = resolve_tokens(AppearanceState())
    assert tokens.inactive == "#E7EDF5"
    assert tokens.file_inactive == "#E3E3E6"


def test_outline_does_not_shift_row_text(qtbot):
    ThemeManager.instance().apply("stylish")
    model = QStandardItemModel()
    model.appendRow(QStandardItem("MMMM readable"))
    delegate = MacFileItemDelegate()

    def text_columns(state):
        image = QImage(300, 32, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, 300, 32)
        option.state = state
        delegate.paint(painter, option, model.index(0, 0))
        painter.end()
        bg = image.pixelColor(150, 16).name()
        return min(x for x in range(10, 150) if image.pixelColor(x, 16).name() != bg)

    plain = text_columns(QStyle.StateFlag.State_None)
    active = text_columns(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus)
    assert plain == active


def test_column_titles_use_the_cell_text_inset():
    qss = build_stylish_qss(resolve_tokens(AppearanceState()))
    section = next(line for line in qss.splitlines() if line.startswith("QHeaderView::section {"))
    assert "padding: 5px 4px;" in section


def test_classic_active_tab_text_meets_contrast():
    block = CLASSIC_QSS.split('FilePanel[activePanel="true"] QTabBar::tab:selected {', 1)[1].split("}", 1)[0]
    assert "#0062CC" in block
    assert "#007AFF" not in block
    assert contrast_ratio("#0062CC", "#FFFFFF") >= 5.8


def test_stylish_active_tab_paints_accent_line(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    tm = ThemeManager.instance()
    tm.apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(600, 400)
    panel.show()
    accent = tm.tokens().accent

    def accent_under_tab(active: bool) -> bool:
        panel.set_active_appearance(active)
        bar = panel.tab_bar
        image = bar.grab().toImage()
        rect = bar.tabRect(bar.currentIndex())
        y = rect.bottom() - 1
        return any(image.pixelColor(x, y).name().upper() == accent for x in range(rect.left() + 6, rect.right() - 6))

    assert accent_under_tab(True)
    assert not accent_under_tab(False)
