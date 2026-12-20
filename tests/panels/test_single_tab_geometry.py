"""A single tab is drawn whole in both panels, with no scroll arrows (issue #449)."""
import pytest
from PySide6.QtWidgets import QApplication, QToolButton

from atbcmder.core.theme_manager import ThemeManager


def _visible_scroll_arrows(tab_bar):
    return [b for b in tab_bar.findChildren(QToolButton) if b.isVisible() and b.arrowType() != 0]


def _pump(qtbot):
    for _ in range(5):
        QApplication.processEvents()
    qtbot.wait(10)


@pytest.fixture
def two_panels(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    ThemeManager.instance().apply("stylish")
    panels = []
    for side in ("left", "right"):
        panel = FilePanel(str(tmp_path), side=side)
        qtbot.addWidget(panel)
        panel.resize(620, 400)
        panel.show()
        panels.append(panel)
    _pump(qtbot)
    return panels


def _geometry(panel):
    bar = panel.tab_bar
    return bar.width(), bar.tabRect(0)


@pytest.mark.parametrize("appearance", ["light", "dark"])
def test_single_tab_fits_in_active_and_inactive_panels(qtbot, two_panels, appearance):
    ThemeManager.instance().apply("stylish", appearance)
    left, right = two_panels
    left.set_active_appearance(True)
    right.set_active_appearance(False)
    _pump(qtbot)
    for panel in (left, right):
        bar = panel.tab_bar
        assert bar.count() == 1
        assert not _visible_scroll_arrows(bar)
        assert bar.tabRect(0).right() < bar.width()
        close = bar.tabButton(0, bar.ButtonPosition.RightSide)
        assert close is not None and close.isVisible()
        assert close.geometry().right() <= bar.tabRect(0).right()


def test_switching_active_panel_keeps_tab_geometry(qtbot, two_panels):
    left, right = two_panels
    left.set_active_appearance(True)
    right.set_active_appearance(False)
    _pump(qtbot)
    before = (_geometry(left), _geometry(right))
    left.set_active_appearance(False)
    right.set_active_appearance(True)
    _pump(qtbot)
    assert (_geometry(left), _geometry(right)) == before
    assert not _visible_scroll_arrows(left.tab_bar)
    assert not _visible_scroll_arrows(right.tab_bar)


def test_active_only_tab_rule_resizes_the_bar(qtbot, two_panels):
    """A rule that only applies to the active panel must re-measure the bar."""
    app = QApplication.instance()
    base = app.styleSheet()
    left, _right = two_panels
    try:
        app.setStyleSheet(base + '\nFilePanel[activePanel="true"] QTabBar::tab:selected { padding: 0 60px 0 30px; }')
        left.set_active_appearance(False)
        _pump(qtbot)
        narrow = left.tab_bar.width()
        left.set_active_appearance(True)
        _pump(qtbot)
        assert left.tab_bar.width() > narrow
        assert left.tab_bar.tabRect(0).right() < left.tab_bar.width()
        left.set_active_appearance(False)
        _pump(qtbot)
        assert left.tab_bar.width() == narrow
    finally:
        app.setStyleSheet(base)


def test_scroll_arrows_still_appear_when_tabs_do_not_fit(qtbot, two_panels, tmp_path):
    left, _right = two_panels
    left.resize(320, 400)
    for i in range(12):
        sub = tmp_path / f"folder-with-a-long-name-{i:02d}"
        sub.mkdir()
        left.add_tab(str(sub))
    _pump(qtbot)
    assert _visible_scroll_arrows(left.tab_bar)
