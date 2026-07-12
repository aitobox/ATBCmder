"""
Tests for main.py language resolution helper.

Importing ``atbcmder.main`` triggers QApplication construction only inside
``main()``, not at import time, so the helper ``_resolve_language`` is
testable headlessly.
"""
from __future__ import annotations

from atbcmder.main import _resolve_language


class _StubConfig:
    def __init__(self, value):
        self._value = value

    def get(self, *keys, default=None):
        assert keys == ("language", "po_file")
        return self._value if self._value is not None else default


def test_resolve_language_none_for_unset():
    cfg = _StubConfig(None)
    assert _resolve_language(cfg) is None


def test_resolve_language_none_for_empty():
    cfg = _StubConfig("")
    assert _resolve_language(cfg) is None


def test_resolve_language_none_for_auto():
    cfg = _StubConfig("auto")
    assert _resolve_language(cfg) is None


def test_resolve_language_returns_real_code():
    cfg = _StubConfig("zh_CN")
    assert _resolve_language(cfg) == "zh_CN"