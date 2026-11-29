"""Widgets that used hard-coded colours now follow the palette and the appearance (#300)."""
from __future__ import annotations

import gc
from pathlib import Path

import pytest
import shiboken6
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QLabel, QWidget

from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_styles import accent_button_qss
from atbcmder.ui.theme_binding import bind_style, bind_theme, theme_tokens
from tests._paths import ATBCMDER_ROOT


@pytest.fixture
def manager(qapp):
    tm = ThemeManager.instance()
    yield tm
    tm.apply("stylish", "system")


# ---------------------------------------------------------------------------
# Binding helpers
# ---------------------------------------------------------------------------

def test_bind_style_follows_appearance(qtbot, manager):
    label = QLabel()
    qtbot.addWidget(label)
    manager.apply("stylish", "light")
    bind_style(label, "color: {danger};")
    light_danger = manager.tokens().danger
    assert label.styleSheet() == f"color: {light_danger};"
    manager.apply("stylish", "dark")
    assert label.styleSheet() == f"color: {manager.tokens().danger};"
    assert manager.tokens().danger != light_danger


def test_bind_theme_drops_connection_when_widget_is_deleted(qapp, manager):
    calls: list[int] = []

    class Probe(QLabel):
        def restyle(self) -> None:
            calls.append(1)

    probe = Probe()
    bind_theme(probe, probe.restyle)
    assert calls == [1]
    shiboken6.delete(probe)  # destroy the C++ object now (emits destroyed)
    del probe
    gc.collect()
    manager.apply("stylish", "dark")  # must not call into the deleted widget
    assert calls == [1]


def test_bind_theme_does_not_keep_method_owner_alive(qapp, manager):
    """Binding a child widget to its parent's method must not leak the parent."""
    import weakref

    class Owner(QLabel):
        def __init__(self) -> None:
            super().__init__()
            self.child = QLabel(self)
            bind_theme(self.child, self.restyle)

        def restyle(self) -> None:
            self.child.setText(manager.get_theme())

    owner = Owner()
    ref = weakref.ref(owner)
    shiboken6.delete(owner)
    del owner
    gc.collect()
    assert ref() is None
    manager.apply("stylish", "dark")  # the dangling binding is a no-op


def test_theme_tokens_offer_selection_tint(manager):
    tokens = theme_tokens()
    assert tokens["selection_tint"].startswith("rgba(")
    assert tokens["selection_tint"].endswith(", 0.25)")


def test_accent_button_uses_selection_colour(manager):
    tokens = manager.tokens()
    qss = accent_button_qss(tokens)
    assert f"background-color: {tokens.selection};" in qss
    assert f"color: {tokens.selection_text};" in qss
    assert "#007aff" not in qss.lower()


# ---------------------------------------------------------------------------
# Viewer syntax highlighter
# ---------------------------------------------------------------------------

def test_highlighter_switches_colour_set_live(qapp, manager):
    from atbcmder.ui.highlighter import DARK_COLORS, LIGHT_COLORS, CodeHighlighter

    manager.apply("stylish", "light")
    doc = QTextDocument("def f():\n    return 'x'\n")
    hl = CodeHighlighter(doc)
    assert hl._formats["keyword"].foreground().color().name().upper() == LIGHT_COLORS["keyword"]
    manager.apply("stylish", "dark")
    assert hl._formats["keyword"].foreground().color().name().upper() == DARK_COLORS["keyword"]
    assert hl._formats["string"].foreground().color().name().upper() == DARK_COLORS["string"]


def test_dark_highlight_colours_are_readable_on_dark_surface(manager):
    from atbcmder.core.theme_tokens import AppearanceState, contrast_ratio, resolve_tokens
    from atbcmder.ui.highlighter import DARK_COLORS, LIGHT_COLORS

    dark_surface = resolve_tokens(AppearanceState(dark=True)).surface
    light_surface = resolve_tokens(AppearanceState(dark=False)).surface
    for role, color in DARK_COLORS.items():
        assert contrast_ratio(color, dark_surface) >= 4.5, role
    for role, color in LIGHT_COLORS.items():
        assert contrast_ratio(color, light_surface) >= 3.0, role


# ---------------------------------------------------------------------------
# Accent-coloured controls and status colours
# ---------------------------------------------------------------------------

def test_paywall_purchase_button_uses_accent(qtbot, manager):
    from atbcmder.ui.paywall_dialog import PaywallDialog

    dialog = PaywallDialog()
    qtbot.addWidget(dialog)
    manager.apply("stylish", "dark")
    tokens = manager.tokens()
    assert tokens.selection in dialog.purchase_button.styleSheet()
    assert tokens.danger in dialog.status_label.styleSheet()


def test_about_buy_button_uses_accent(qtbot, manager):
    from atbcmder.ui.dialogs import AboutDialog

    dialog = AboutDialog()
    qtbot.addWidget(dialog)
    assert manager.tokens().selection in dialog.buy_btn.styleSheet()


def test_status_popup_button_and_thresholds_follow_appearance(qtbot, manager):
    from atbcmder.ui.system_tools.status_popup import StatusPopup, get_threshold_color

    manager.apply("stylish", "light")
    assert get_threshold_color(10.0) == "#34c759"
    assert get_threshold_color(95.0) == "#ff3b30"
    manager.apply("stylish", "dark")
    assert get_threshold_color(10.0) == "#30d158"
    assert get_threshold_color(80.0) == "#ff9f0a"
    assert get_threshold_color(95.0) == "#ff453a"

    popup = StatusPopup()
    qtbot.addWidget(popup)
    assert manager.tokens().selection in popup.btn_open_full.styleSheet()


def test_pdf_widgets_follow_tokens(qtbot, manager):
    from atbcmder.ui.universal_viewer.pdf_password_dialog import PdfPasswordDialog
    from atbcmder.ui.universal_viewer.pdf_thumbnail_list import PdfThumbnailList

    manager.apply("stylish", "dark")
    thumbs = PdfThumbnailList()
    qtbot.addWidget(thumbs)
    assert manager.tokens().selection in thumbs.styleSheet()
    dialog = PdfPasswordDialog("a.pdf")
    qtbot.addWidget(dialog)
    assert manager.tokens().danger in dialog.error_label.styleSheet()


def test_video_osd_menu_follows_palette(qtbot, manager):
    from atbcmder.ui.universal_viewer.video_osd_overlay import VideoOsdControls

    manager.apply("stylish", "dark")
    osd = VideoOsdControls()
    qtbot.addWidget(osd)
    tokens = manager.tokens()
    qss = osd.styleSheet()
    assert f"background-color: {tokens.surface};" in qss  # QMenu
    assert tokens.selection in qss  # slider fill and menu selection
    assert "#3B82F6" not in qss


# ---------------------------------------------------------------------------
# Regression guard on the files fixed for #300
# ---------------------------------------------------------------------------

_FIXED = {
    "ui/paywall_dialog.py": ("#007aff", "#0062cc", "#d9534f"),
    "ui/dialogs.py": ("#007aff", "#0062cc"),
    "ui/permission_onboarding.py": ("#2e7d32",),
    "ui/main_window_toolbar.py": ("#e0e0e0",),
    "ui/system_tools/status_popup.py": ("#007aff", "#0063cc", "#004fb0"),
    "ui/universal_viewer/pdf_password_dialog.py": ("#d9534f",),
    "ui/universal_viewer/pdf_thumbnail_list.py": ("#2980b9",),
    "ui/universal_viewer/video_osd_overlay.py": ("#3B82F6", "#60A5FA", "#0F172A"),
    "ui/sync_dirs_subdialogs.py": ("#888888",),
    "ui/options/page_language.py": ("#2196F3", "#FF9800"),
    "ui/tutorial/tutorial_overlay.py": ("rgba(0,0,0,0.78)",),
}


@pytest.mark.parametrize("rel", sorted(_FIXED))
def test_fixed_files_have_no_hard_coded_theme_colours(rel):
    text = Path(ATBCMDER_ROOT / rel).read_text(encoding="utf-8").lower()
    for literal in _FIXED[rel]:
        assert literal.lower() not in text, f"{rel} still hard-codes {literal}"


# ---------------------------------------------------------------------------
# #304: fixed system-blue accents follow the user's macOS accent colour
# ---------------------------------------------------------------------------

def test_controls_follow_a_custom_system_accent(qtbot, manager):
    from unittest.mock import patch

    from atbcmder.core.theme_tokens import AppearanceState
    from atbcmder.ui.universal_viewer.pagination_capsule import PaginationCapsule

    purple = AppearanceState(dark=False, accent="#8844BB")
    with patch.object(manager._appearance_provider, "read", return_value=purple):
        manager.apply("stylish", "light")
        capsule = PaginationCapsule()
        qtbot.addWidget(capsule)
        capsule.apply_theme()
        qss = " ".join(w.styleSheet() for w in [capsule, *capsule.findChildren(QWidget)])
        assert manager.tokens().selection in qss
        assert "#007aff" not in qss.lower()
