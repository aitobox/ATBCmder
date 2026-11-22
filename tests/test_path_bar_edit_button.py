"""Tests for the panel path bar edit-and-jump button and workflow."""
from __future__ import annotations

import os

from PySide6.QtGui import QColor

from atbcmder.ui.icons import clear_symbol_icon_cache, get_symbol_icon
from atbcmder.utils.path_utils import normalize_entered_path, real_home


def test_normalize_entered_path_quotes_whitespace_and_schemes(monkeypatch, tmp_path):
    assert normalize_entered_path("") == ""
    assert normalize_entered_path("   \t\n  ") == ""

    assert normalize_entered_path('"/tmp/my dir/"') == os.path.normpath("/tmp/my dir/")
    assert normalize_entered_path("  '/tmp/a dir/'  ") == os.path.normpath("/tmp/a dir/")
    assert normalize_entered_path('"/unclosed') == '"/unclosed'
    assert normalize_entered_path("'/unclosed", base_dir=str(tmp_path)) == "'/unclosed"

    assert normalize_entered_path("vfs://sftp/host/dir/") == "vfs://sftp/host/dir/"
    assert normalize_entered_path("  'vfs://conn/a b'  ") == "vfs://conn/a b"
    assert normalize_entered_path("search://query") == "search://query"

    assert normalize_entered_path("~/Downloads") == os.path.join(real_home(), "Downloads")

    monkeypatch.setenv("TEST_PATH_VAR", str(tmp_path))
    assert normalize_entered_path("$TEST_PATH_VAR/sub/") == str(tmp_path / "sub")
    assert normalize_entered_path("%TEST_PATH_VAR%/sub") == str(tmp_path / "sub")

    assert normalize_entered_path("sub/child/", base_dir=str(tmp_path)) == str(tmp_path / "sub" / "child")
    assert normalize_entered_path("sub", base_dir="vfs://conn/root") == "sub"


def test_edit_path_symbol_icon_renders_non_null(qapp):
    clear_symbol_icon_cache()
    fallback_icon = get_symbol_icon("__unknown_fallback_symbol__", size=32, color=QColor("#2C2C2E"))
    for name in ("edit_path", "pencil"):
        light_icon = get_symbol_icon(name, size=32, color=QColor("#2C2C2E"))
        dark_icon = get_symbol_icon(name, size=32, color=QColor("#E5E5EA"))
        assert not light_icon.isNull()
        assert not dark_icon.isNull()
        assert not light_icon.pixmap(18, 18).toImage().isNull()
        assert light_icon.pixmap(32, 32).toImage() != fallback_icon.pixmap(32, 32).toImage()
