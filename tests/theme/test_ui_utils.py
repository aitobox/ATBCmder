"""
Unit tests for the UI icon loader utility get_action_icon.
"""
from __future__ import annotations

import pytest
from PySide6.QtGui import QIcon

from atbcmder.ui.utils import get_action_icon


def test_get_action_icon_mapped_name(qapp):
    # folder-new maps to cm_makedir.png
    icon = get_action_icon("cm_MkDir", "folder-new")
    assert not icon.isNull()


def test_get_action_icon_command_fallback(qapp):
    # cm_copy maps to cm_copy.png
    icon = get_action_icon("cm_Copy")
    assert not icon.isNull()


def test_get_action_icon_not_found(qapp):
    # Unknown stylish commands keep a readable initials fallback
    icon = get_action_icon("cm_Nonexistent", "nonexistent-icon")
    from atbcmder.core.theme_manager import ThemeManager
    assert icon.isNull() is (ThemeManager.instance().get_theme() != "stylish")
