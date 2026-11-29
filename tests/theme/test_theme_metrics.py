"""Font-size and spacing tokens (#301)."""
from __future__ import annotations

import re

import pytest

from atbcmder.core.config import Config
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import (
    FONT_ROLES,
    REFERENCE_BASE,
    SPACING,
    base_font_size,
    font_px,
    insets,
    space,
    spacing,
)
from tests._paths import ATBCMDER_ROOT


def test_default_base_renders_the_reference_sizes():
    assert Config().get("ui", "font_size") == REFERENCE_BASE
    for role, px in FONT_ROLES.items():
        assert font_px(role) == px


@pytest.mark.parametrize("base, role, expected", [
    (28, "caption", 22),
    (28, "body", 26),
    (21, "footnote", 18),
    (10, "callout", 10),
    (8, "caption2", 8),  # clamped to the minimum legible size
])
def test_font_px_scales_with_base(base, role, expected):
    assert font_px(role, base) == expected


def test_font_px_follows_the_font_size_setting():
    Config().set("ui", "font_size", 20)
    assert base_font_size() == 20
    assert font_px("caption") == round(11 * 20 / 14)
    assert ThemeManager.font_px("caption") == font_px("caption")


@pytest.mark.parametrize("raw, expected", [("abc", REFERENCE_BASE), (2, 8), (99, 32)])
def test_base_font_size_is_sanitised(raw, expected):
    Config().set("ui", "font_size", raw)
    assert base_font_size() == expected


def test_unknown_role_is_rejected():
    with pytest.raises(KeyError):
        font_px("huge")  # type: ignore[arg-type]


def test_spacing_scale_is_a_four_point_grid():
    assert list(SPACING.values()) == sorted(SPACING.values())
    assert all(v % 2 == 0 for v in SPACING.values())
    assert spacing("md") == 8
    assert ThemeManager.spacing("lg") == 12


@pytest.mark.parametrize("steps, expected", [
    (("lg",), (12, 12, 12, 12)),
    (("md", "xs"), (8, 4, 8, 4)),
    (("none", "xs", "none", "none"), (0, 4, 0, 0)),
    (("xxs", "none"), (2, 0, 2, 0)),
])
def test_insets_use_qt_order(steps, expected):
    assert insets(*steps) == expected


def test_insets_reject_three_steps():
    with pytest.raises(TypeError):
        insets("md", "md", "md")  # type: ignore[call-arg]


def test_space_and_spacing_agree():
    assert space("sm") == spacing("sm") == 6
    assert space("none") == 0
    assert space("window") == 20


def test_no_off_scale_layout_literals_left_in_ui():
    """Literal margins/spacing must be on the scale; 1px hairlines are the only exception."""
    allowed = set(SPACING.values()) | {1}
    pattern = re.compile(
        r"(?:setContentsMargins|set(?:Horizontal|Vertical)?Spacing)\(\s*(\d+(?:\s*,\s*\d+)*)\s*\)"
    )
    offenders = [
        f"{path.relative_to(ATBCMDER_ROOT)}:{n}"
        for path in sorted((ATBCMDER_ROOT / "ui").rglob("*.py"))
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        for match in pattern.finditer(line)
        if {int(v) for v in match.group(1).split(",")} - allowed
    ]
    assert not offenders, f"use space()/insets() tokens instead of off-scale values: {offenders}"


def test_new_dialog_uses_the_configured_size(qtbot):
    from atbcmder.ui.universal_viewer.pdf_password_dialog import PdfPasswordDialog

    Config().set("ui", "font_size", 28)
    dialog = PdfPasswordDialog("a.pdf")
    qtbot.addWidget(dialog)
    assert f"font-size: {font_px('footnote', 28)}px" in dialog.error_label.styleSheet()


def test_no_fixed_qss_font_sizes_left_in_ui():
    pattern = re.compile(r"font-size:\s*\d+px")
    offenders = [
        f"{path.relative_to(ATBCMDER_ROOT)}:{n}"
        for path in sorted((ATBCMDER_ROOT / "ui").rglob("*.py"))
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, f"use font_px() tokens instead of fixed sizes: {offenders}"
