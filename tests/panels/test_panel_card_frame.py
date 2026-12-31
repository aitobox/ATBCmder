"""Tests for Stylish seamless folder-tab + panel card frame, Scheme 1 drive chip, and compact footer."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from atbcmder.core.config import Config
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
from atbcmder.ui.file_panel import DriveComboBox, FilePanel
from atbcmder.ui.panel_card_frame import (
    CARD_RADIUS,
    PanelCardGeometry,
    build_panel_card_path,
    compute_card_corner_radii,
    compute_start_corner_radius,
    is_high_contrast_tokens,
    paint_panel_card_background,
    paint_panel_card_foreground,
    panel_card_border_color,
    panel_card_stroke_width,
)


def _colors_close(a: QColor, b: QColor, tol: int = 24) -> bool:
    return (
        abs(a.red() - b.red()) <= tol
        and abs(a.green() - b.green()) <= tol
        and abs(a.blue() - b.blue()) <= tol
    )


def _pixel_at(image: QImage, x: float, y: float) -> QColor:
    dpr = image.devicePixelRatio()
    px = min(image.width() - 1, max(0, int(round(x * dpr))))
    py = min(image.height() - 1, max(0, int(round(y * dpr))))
    return image.pixelColor(px, py)


# ---------------------------------------------------------------------------
# 1. Pure Card + Tab Geometry & Path Helpers
# ---------------------------------------------------------------------------


def test_start_corner_radius_flush_vs_offset_ltr_and_rtl() -> None:
    card = QRectF(4.0, 32.0, 592.0, 364.0)

    # LTR tab 0 flush with card left edge -> top-left square (0), other corners rounded (10)
    tab0_ltr = QRectF(4.0, 4.0, 120.0, 28.0)
    assert compute_start_corner_radius(card, tab0_ltr, rtl=False) == 0.0
    assert compute_card_corner_radii(card, tab0_ltr) == (0.0, CARD_RADIUS, CARD_RADIUS, CARD_RADIUS)

    # LTR tab 1 offset from card left edge -> top-left rounded (10)
    tab1_ltr = QRectF(124.0, 4.0, 120.0, 28.0)
    assert compute_start_corner_radius(card, tab1_ltr, rtl=False) == CARD_RADIUS
    assert compute_card_corner_radii(card, tab1_ltr) == (CARD_RADIUS, CARD_RADIUS, CARD_RADIUS, CARD_RADIUS)

    # RTL tab 0 flush with card right edge -> top-right square (0), top-left rounded (10)
    tab0_rtl = QRectF(476.0, 4.0, 120.0, 28.0)
    assert compute_start_corner_radius(card, tab0_rtl, rtl=True) == 0.0
    assert compute_card_corner_radii(card, tab0_rtl) == (CARD_RADIUS, 0.0, CARD_RADIUS, CARD_RADIUS)

    # RTL tab 1 offset from card right edge -> top-right rounded (10)
    tab1_rtl = QRectF(356.0, 4.0, 120.0, 28.0)
    assert compute_start_corner_radius(card, tab1_rtl, rtl=True) == CARD_RADIUS

    # Hidden tab bar / Quick View (tab_rect=None) -> all 4 corners rounded (10)
    assert compute_card_corner_radii(card, None) == (CARD_RADIUS, CARD_RADIUS, CARD_RADIUS, CARD_RADIUS)

    # Bottom tabs: tab 0 flush left -> bottom-left square (0), top corners rounded (10)
    bottom_tab0 = QRectF(4.0, 396.0, 120.0, 28.0)
    assert compute_card_corner_radii(card, bottom_tab0, tab_position="bottom") == (
        CARD_RADIUS,
        CARD_RADIUS,
        CARD_RADIUS,
        0.0,
    )


def test_stroke_widths_and_border_tokens_across_active_and_hc() -> None:
    normal_tokens = resolve_tokens(AppearanceState(dark=True, high_contrast=False))
    hc_tokens = resolve_tokens(AppearanceState(dark=True, high_contrast=True))
    assert not is_high_contrast_tokens(normal_tokens)
    assert is_high_contrast_tokens(hc_tokens)

    assert panel_card_stroke_width(active=False, high_contrast=False) == 1.0
    assert panel_card_stroke_width(active=False, high_contrast=True) == 1.0
    assert panel_card_stroke_width(active=True, high_contrast=False) == 1.5
    assert panel_card_stroke_width(active=True, high_contrast=True) == 2.0

    assert panel_card_border_color(normal_tokens, active=True) == normal_tokens.active_panel_border
    assert panel_card_border_color(normal_tokens, active=False) == normal_tokens.inactive_panel_border


@pytest.mark.parametrize("dpr", [1.0, 2.0])
@pytest.mark.parametrize("dark", [False, True])
def test_rendered_card_path_has_zero_seam_and_clips_bottom_child_corners(dpr: float, dark: bool) -> None:
    tokens = resolve_tokens(AppearanceState(dark=dark))
    w, h = 320, 220
    img = QImage(int(w * dpr), int(h * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)

    card_rect = QRectF(4.0, 32.0, 312.0, 184.0)
    tab0_rect = QRectF(4.0, 4.0, 110.0, 28.0)
    geom = PanelCardGeometry(card_rect=card_rect, tab_rect=tab0_rect, tab_position="top", active=True)

    painter = QPainter(img)
    paint_panel_card_background(painter, QRectF(0, 0, w, h), geom, tokens)
    # Simulate an opaque child widget filling card_rect with sharp 90-degree bottom corners
    painter.fillRect(card_rect, QColor(tokens.surface))
    paint_panel_card_foreground(painter, geom, tokens)
    painter.end()

    surface = QColor(tokens.surface)
    window = QColor(tokens.window)
    border = QColor(tokens.active_panel_border)

    # Zero horizontal seam across the active tab -> card body join at y=32
    for y in (18.0, 31.0, 32.0, 33.0, 45.0):
        assert _colors_close(_pixel_at(img, 55.0, y), surface, tol=4)

    # Non-active tab top edge at x=220, y=32 has the active_panel_border stroke
    assert any(_colors_close(_pixel_at(img, 220.0, y), border, tol=32) for y in (32.0, 32.5, 33.0))

    # Bottom-left and bottom-right extreme outer corners (inside card_rect box, outside r=10 arc)
    # are masked cleanly back to tokens.window!
    assert _colors_close(_pixel_at(img, 4.5, 215.5), window, tol=6)
    assert _colors_close(_pixel_at(img, 315.5, 215.5), window, tol=6)

    # Flush-left tab 0 has continuous vertical border at x=4 across y=32 (not rounded inward)
    path_tab0 = build_panel_card_path(card_rect, tab0_rect, stroke_width=1.5)
    assert path_tab0.contains(QPointF(6.0, 33.0))

    # Offset tab 1 rounds card top-left corner (r=10), so (5.0, 33.0) is outside the rounded corner
    tab1_rect = QRectF(120.0, 4.0, 110.0, 28.0)
    path_tab1 = build_panel_card_path(card_rect, tab1_rect, stroke_width=1.5)
    assert not path_tab1.contains(QPointF(5.0, 33.0))


# ---------------------------------------------------------------------------
# 2. Live FilePanel Card Modes, + New Tab Button, and Scheme 1 Drive Chip
# ---------------------------------------------------------------------------


def test_panel_card_active_vs_inactive_and_tab_index_geometry(qtbot, tmp_path) -> None:
    sub1 = tmp_path / "alpha"
    sub2 = tmp_path / "beta"
    sub1.mkdir()
    sub2.mkdir()

    tm = ThemeManager.instance()
    tm.apply("stylish", "dark")
    Config().set("tabs", "position", "top")
    Config().set("tabs", "always_visible", True)

    panel = FilePanel(str(sub1))
    qtbot.addWidget(panel)
    panel.add_tab(str(sub2))
    panel.resize(640, 420)
    panel.show()
    QApplication.processEvents()

    # Tab 1 is currently active -> top-left corner is rounded (r=10)
    geom1 = panel._resolve_card_geometry()
    assert geom1 is not None and geom1.tab_rect is not None
    assert compute_start_corner_radius(geom1.card_rect, geom1.tab_rect, rtl=False) == CARD_RADIUS

    # Switch to tab 0 -> flush with card left edge (r=0)
    panel.tab_widget.setCurrentIndex(0)
    QApplication.processEvents()
    geom0 = panel._resolve_card_geometry()
    assert geom0 is not None and geom0.tab_rect is not None
    assert compute_start_corner_radius(geom0.card_rect, geom0.tab_rect, rtl=False) == 0.0

    # RTL layout mirrors tab 0 to card right edge -> start corner (top-right) is flush (r=0)
    panel.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    QApplication.processEvents()
    geom_rtl0 = panel._resolve_card_geometry()
    assert geom_rtl0 is not None and geom_rtl0.tab_rect is not None
    assert compute_start_corner_radius(geom_rtl0.card_rect, geom_rtl0.tab_rect, rtl=True) == 0.0
    panel.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    QApplication.processEvents()

    # Active vs inactive painted border colors
    tokens = tm.tokens()
    panel.set_active_appearance(True)
    QApplication.processEvents()
    img_active = panel.grab().toImage()
    panel.set_active_appearance(False)
    QApplication.processEvents()
    img_inactive = panel.grab().toImage()

    g = panel._resolve_card_geometry()
    assert g is not None
    probe_x = g.card_rect.right() - 40.0
    probe_y = g.card_rect.top()
    active_c = QColor(tokens.active_panel_border)
    inactive_c = QColor(tokens.inactive_panel_border)
    assert any(_colors_close(_pixel_at(img_active, probe_x, probe_y + dy), active_c, tol=32) for dy in (0.0, 0.5, 1.0))
    assert not any(_colors_close(_pixel_at(img_inactive, probe_x, probe_y + dy), active_c, tol=32) for dy in (0.0, 0.5, 1.0))
    assert any(_colors_close(_pixel_at(img_inactive, probe_x, probe_y + dy), inactive_c, tol=24) for dy in (0.0, 0.5, 1.0))


def test_hidden_tabbar_quick_view_and_bottom_tabs_modes(qtbot, tmp_path) -> None:
    tm = ThemeManager.instance()
    tm.apply("stylish", "light")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(620, 420)
    panel.show()
    QApplication.processEvents()

    try:
        # 1. Hidden tab bar -> 4-corner rounded card (tab_rect is None), + button hidden
        Config().set("tabs", "always_visible", False)
        panel.apply_tab_settings()
        QApplication.processEvents()
        assert panel.tab_bar.isHidden()
        assert not panel.new_tab_button.isVisible()
        geom_hidden = panel._resolve_card_geometry()
        assert geom_hidden is not None and geom_hidden.tab_rect is None
        assert compute_card_corner_radii(geom_hidden.card_rect, geom_hidden.tab_rect) == (10.0, 10.0, 10.0, 10.0)

        # Restore visible tab bar
        Config().set("tabs", "always_visible", True)
        panel.apply_tab_settings()
        QApplication.processEvents()
        assert panel.new_tab_button.isVisible()

        # 2. Quick View mode -> 4-corner rounded card, + button hidden
        panel.set_quick_view_mode(True)
        QApplication.processEvents()
        assert not panel.new_tab_button.isVisible()
        geom_qv = panel._resolve_card_geometry()
        assert geom_qv is not None and geom_qv.tab_rect is None
        panel.set_quick_view_mode(False)
        QApplication.processEvents()

        # 3. Bottom tabs -> card fuses at bottom, status_container stays below on window canvas
        Config().set("tabs", "position", "bottom")
        panel.apply_tab_settings()
        QApplication.processEvents()
        geom_bot = panel._resolve_card_geometry()
        assert geom_bot is not None
        assert geom_bot.tab_position == "bottom"
        assert geom_bot.tab_rect is not None
        assert abs(geom_bot.tab_rect.top() - geom_bot.card_rect.bottom()) < 0.01
        assert panel.status_container.property("bottomTabs") is True
        assert panel.status_container.y() >= int(geom_bot.tab_rect.bottom())
        assert panel.new_tab_button.isVisible()
    finally:
        Config().set("tabs", "position", "top")
        Config().set("tabs", "always_visible", True)
        panel.apply_tab_settings()


def test_new_tab_button_opens_tab_and_retranslates(qtbot, tmp_path, monkeypatch) -> None:
    tm = ThemeManager.instance()
    tm.apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(620, 400)
    panel.show()
    QApplication.processEvents()

    btn = panel.new_tab_button
    assert btn.objectName() == "TabBarNewTabButton"
    assert btn.isVisible()
    assert btn.toolTip() == tr("New Tab")
    assert btn.accessibleName() == tr("New Tab")

    activated = []
    monkeypatch.setattr(panel, "activate", lambda: activated.append(True))
    assert len(panel.tabs) == 1
    qtbot.mouseClick(btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert activated == [True]
    assert len(panel.tabs) == 2
    # The new tab checks its folder on a background thread before showing it.
    qtbot.waitUntil(lambda: panel.current_model().current_path == str(tmp_path), timeout=5000)

    # Classic hides the Stylish trailing + button
    tm.apply("classic")
    QApplication.processEvents()
    assert not btn.isVisible()
    tm.apply("stylish")


def test_scheme1_drive_combo_in_navigation_row_vs_classic(qtbot, tmp_path) -> None:
    tm = ThemeManager.instance()
    tm.apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(700, 400)
    panel.show()
    QApplication.processEvents()

    # Scheme 1 in Stylish: TopLeftCorner cleared, drive_combo at index 0 of _navigation_row
    assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is None
    assert panel.drive_combo.parentWidget() is panel._navigation_row
    assert panel._navigation_row.layout().indexOf(panel.drive_combo) == 0
    assert panel._navigation_row.layout().indexOf(panel.breadcrumb_bar) == 1
    assert panel.drive_combo.minimumWidth() == 68
    assert panel.drive_combo.maximumWidth() == 156
    assert panel.drive_combo.height() == 24

    # Compact (< 560px) narrows drive_combo bounds to 52..96px
    panel.resize(480, 400)
    QApplication.processEvents()
    assert panel.drive_combo.minimumWidth() == 52
    assert panel.drive_combo.maximumWidth() == 96

    # Classic restores drive_combo to drive_container with 150..260px bounds
    tm.apply("classic")
    QApplication.processEvents()
    assert panel.drive_combo.parentWidget() is panel.drive_container
    assert panel.drive_combo.minimumWidth() == 150
    assert panel.drive_combo.maximumWidth() == DriveComboBox.MAX_WIDTH
    tm.apply("stylish")


@pytest.mark.parametrize("position", ["top", "bottom"])
def test_overflow_tabs_keep_new_tab_button_clear_of_scroll_arrows(qtbot, tmp_path, position: str) -> None:
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox, QToolButton

    tm = ThemeManager.instance()
    tm.apply("stylish", "dark")
    Config().set("tabs", "position", position)
    Config().set("tabs", "always_visible", True)
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    try:
        for i in range(7):
            sub = tmp_path / f"overflow_folder_{i:02d}"
            sub.mkdir(exist_ok=True)
            panel.add_tab(str(sub))
        panel.resize(440, 380)
        panel.show()
        panel.apply_tab_settings()
        QApplication.processEvents()

        expected_corner = Qt.Corner.BottomRightCorner if position == "bottom" else Qt.Corner.TopRightCorner
        assert panel.tab_widget.cornerWidget(expected_corner) is panel._tab_trailing_spacer
        assert panel._tab_trailing_spacer.isVisible()

        # tab_bar must leave space for the trailing '+' button and never overlap its scroll arrows
        btn_rect = panel.new_tab_button.geometry()
        tb_rect = panel.tab_bar.geometry()
        assert panel.new_tab_button.isVisible()
        assert btn_rect.left() >= tb_rect.right()
        arrows = [
            b for b in panel.tab_bar.findChildren(QToolButton)
            if b.isVisible() and b.arrowType() != Qt.ArrowType.NoArrow
        ]
        assert arrows, "Expected visible tab-bar scroll arrows when 8 tabs overflow 440px"
        for arrow in arrows:
            arrow_top_left = arrow.mapTo(panel.tab_widget, arrow.rect().topLeft())
            arrow_in_tw = QRectF(arrow_top_left.x(), arrow_top_left.y(), arrow.width(), arrow.height())
            assert not arrow_in_tw.intersects(QRectF(btn_rect))

        # Verify DriveComboBox does not unnecessarily middle-elide "Macintosh HD" at normal width
        panel.resize(700, 380)
        QApplication.processEvents()
        combo = panel.drive_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Macintosh HD", "/")
        combo.setCurrentIndex(0)
        combo.blockSignals(False)
        combo.updateGeometry()
        QApplication.processEvents()
        opt = QStyleOptionComboBox()
        combo.initStyleOption(opt)
        edit_rect = combo.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt, QStyle.SubControl.SC_ComboBoxEditField, combo
        )
        elided = combo.fontMetrics().elidedText("Macintosh HD", Qt.TextElideMode.ElideMiddle, max(0, edit_rect.width()))
        assert elided == "Macintosh HD"
    finally:
        Config().set("tabs", "position", "top")
        panel.apply_tab_settings()


# ---------------------------------------------------------------------------
# 3. Integrated Compact Footer Summary, Collapse Breakpoints, and Status Label
# ---------------------------------------------------------------------------


def test_panel_footer_summary_stats_marked_chip_and_responsive_collapse(qtbot, tmp_path) -> None:
    (tmp_path / "dir_a").mkdir()
    (tmp_path / "dir_b").mkdir()
    (tmp_path / "file_1.bin").write_bytes(b"x" * 2048)
    (tmp_path / "file_2.bin").write_bytes(b"y" * 4096)
    (tmp_path / "empty.txt").write_bytes(b"")

    tm = ThemeManager.instance()
    tm.apply("stylish", "dark")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(720, 420)
    panel.show()
    model = panel.current_model()
    qtbot.waitUntil(lambda: not model.is_loading and model.rowCount() >= 5, timeout=3000)
    QApplication.processEvents()

    panel.storage_meter.set_usage(200 * 1000**3, 500 * 1000**3)
    footer = panel.footer_summary
    assert footer.isVisible()
    assert footer.dir_item.isVisible()
    assert footer.dir_item.count() == 2
    assert footer.file_item.isVisible()
    assert footer.file_item.count() == 3
    assert footer.total_size_pill.isVisible()
    assert footer.total_size_pill.total_size() == 6144
    assert not footer.marked_chip.isVisible()

    # Idle directory browsing hides status_label in Stylish while preserving text for accessibility
    assert panel.status_label.text() != ""
    assert not panel.status_label.isVisible()

    # Mark empty.txt (0 bytes) -> marked chip shows count only ("1")
    empty_row = next(i for i, e in enumerate(model._entries) if e.name == "empty.txt")
    model.toggle_selection(empty_row)
    QApplication.processEvents()
    assert footer.marked_chip.isVisible()
    assert footer.marked_chip.text() == "1"

    # Mark file_1.bin (2048 bytes) -> marked chip shows "2 · 2.0 KB" in amber palette
    f1_row = next(i for i, e in enumerate(model._entries) if e.name == "file_1.bin")
    model.toggle_selection(f1_row)
    QApplication.processEvents()
    assert footer.marked_chip.count() == 2
    assert "2 \u00b7" in footer.marked_chip.text()
    chip_img = footer.marked_chip.grab().toImage()
    assert not chip_img.isNull()
    tokens = tm.tokens()
    assert _colors_close(_pixel_at(chip_img, footer.marked_chip.width() - 4, 3), QColor(tokens.marked), tol=20)
    # Selection change during normal browsing keeps status_label hidden in Stylish
    assert safe_tr("%d selected", 2) in panel.status_label.text()
    assert not panel.status_label.isVisible()

    # Transient non-idle states ("Scanning...", "Flat view truncated...", search results) reveal status_label
    model.status_changed.emit("Scanning... 4 dirs, 20 files")
    QApplication.processEvents()
    assert panel.status_label.isVisible()
    assert "Scanning" in panel.status_label.text()

    model.update_status()
    QApplication.processEvents()
    assert not panel.status_label.isVisible()

    model.status_changed.emit("Flat view truncated at 50000 files")
    QApplication.processEvents()
    assert panel.status_label.isVisible()

    model.update_status()
    QApplication.processEvents()
    assert not panel.status_label.isVisible()

    # Narrow (< 420px): hides dir & file counts, keeps marked chip, total size pill, and storage bar
    panel.resize(390, 420)
    QApplication.processEvents()
    assert not footer.dir_item.isVisible()
    assert not footer.file_item.isVisible()
    assert footer.marked_chip.isVisible()
    assert footer.total_size_pill.isVisible()
    assert panel.storage_meter.bar.isVisible()

    # Ultra-narrow (< 360px): also hides storage_meter bar while keeping concise text
    panel.resize(330, 420)
    QApplication.processEvents()
    assert not panel.storage_meter.bar.isVisible()
    assert panel.storage_meter.label.isVisible()
    assert footer.marked_chip.isVisible()
    assert footer.total_size_pill.isVisible()

    # Widen back (>= 420px): restores dir & file counts and storage bar
    panel.resize(700, 420)
    QApplication.processEvents()
    assert footer.dir_item.isVisible()
    assert footer.file_item.isVisible()
    assert panel.storage_meter.bar.isVisible()

    # Search results tab reveals status_label in Stylish
    panel.add_search_results_tab([str(tmp_path / "file_1.bin")])
    QApplication.processEvents()
    assert panel.status_label.isVisible()

    # Classic hides PanelFooterSummary and always shows status_label
    tm.apply("classic")
    QApplication.processEvents()
    assert not footer.isVisible()
    assert panel.status_label.isVisible()
    tm.apply("stylish")
