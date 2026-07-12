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
    # Should return null QIcon if nonexistent
    icon = get_action_icon("cm_Nonexistent", "nonexistent-icon")
    assert icon.isNull()
