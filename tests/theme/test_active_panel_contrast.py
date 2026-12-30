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


@pytest.mark.parametrize(
    ("dark", "grey", "border"),
    [(False, "#EEF2F7", "#C3CDD9"), (True, "#222634", "#3B4358")],
)
def test_inactive_cursor_row_is_neutral_grey(dark, grey, border):
    tokens = resolve_tokens(AppearanceState(dark=dark))
    style = resolve_row_style(tokens, RowState(current=True, focused=False))
    assert style.background == grey
    assert style.outline == border
    assert style.outline_width == 1
    assert contrast_ratio(style.foreground, style.background) >= 4.5


@pytest.mark.parametrize(("dark", "blue"), [(False, "#E3EEFD"), (True, "#213659")])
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
    assert tokens.file_inactive == "#EEF2F7"
    assert tokens.inactive != tokens.file_inactive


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
    """Active Stylish panel outlines the fused active tab + card in active_panel_border."""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication
    from atbcmder.ui.file_panel import FilePanel

    tm = ThemeManager.instance()
    tm.apply("stylish", "light")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(600, 400)
    panel.show()
    QApplication.processEvents()
    tokens = tm.tokens()
    active_col = QColor(tokens.active_panel_border)
    surface_col = QColor(tokens.surface)

    def _close_color(a: QColor, b: QColor, tol: int = 28) -> bool:
        return (
            abs(a.red() - b.red()) <= tol
            and abs(a.green() - b.green()) <= tol
            and abs(a.blue() - b.blue()) <= tol
        )

    def has_active_border(active: bool) -> bool:
        panel.set_active_appearance(active)
        QApplication.processEvents()
        geom = panel._resolve_card_geometry()
        assert geom is not None and geom.tab_rect is not None
        image = panel.grab().toImage()
        dpr = image.devicePixelRatio()
        mid_tab_x = int(round((geom.tab_rect.left() + geom.tab_rect.right()) / 2.0 * dpr))
        top_y = int(round(geom.tab_rect.top() * dpr))
        # Also verify zero horizontal border seam at the tab-to-card join line
        join_y = int(round(geom.card_rect.top() * dpr))
        assert _close_color(image.pixelColor(mid_tab_x, join_y), surface_col, tol=8)
        return any(
            _close_color(image.pixelColor(mid_tab_x, y), active_col)
            for y in range(max(0, top_y), min(image.height(), top_y + int(4 * dpr) + 2))
        )

    assert has_active_border(True)
    assert not has_active_border(False)
