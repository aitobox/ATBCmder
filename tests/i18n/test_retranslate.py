"""
Tests for atbcmder.core.retranslate.

These tests construct lightweight QWidget subtrees (no QApplication
window shown) using the pytest-qt ``qapp`` fixture already provided by
the project's ``conftest.py``.
"""
from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

from atbcmder.core.retranslate import retranslate_all


class _Stats:
    """Accumulator counters shared with widget classes."""

    parent_calls = 0
    child_calls = 0


def _reset_stats() -> None:
    _Stats.parent_calls = 0
    _Stats.child_calls = 0


class _Parent(QLabel):
    def retranslate_ui(self) -> None:
        _Stats.parent_calls += 1


class _Child(QLabel):
    def retranslate_ui(self) -> None:
        _Stats.child_calls += 1


class _NoRetr(QLabel):
    """Widget that does not define retranslate_ui — must be skipped."""


def _teardown(widget, qapp) -> None:
    import shiboken6

    widget.setParent(None)
    qapp.processEvents()
    if shiboken6.isValid(widget):
        shiboken6.delete(widget)
    qapp.processEvents()


def test_retranslate_all_calls_top_level(qapp) -> None:
    _reset_stats()
    top = _Parent("x")
    try:
        retranslate_all()
        assert _Stats.parent_calls == 1
    finally:
        _teardown(top, qapp)


def test_retranslate_all_recurses_into_children(qapp) -> None:
    _reset_stats()
    top = _Parent("p")
    child = _Child("c", parent=top)
    try:
        retranslate_all()
        assert _Stats.parent_calls == 1
        assert _Stats.child_calls == 1
    finally:
        _teardown(top, qapp)


def test_retranslate_all_skips_widgets_without_method(qapp) -> None:
    _reset_stats()
    top = _Parent("p")
    sibling = _NoRetr("s", parent=top)
    try:
        retranslate_all()
        assert _Stats.parent_calls == 1
        # _NoRetr must not raise and must not be counted anywhere.
        assert _Stats.child_calls == 0
    finally:
        _teardown(top, qapp)


def test_retranslate_all_no_qapp_is_noop(monkeypatch) -> None:
    monkeypatch.setattr(
        "atbcmder.core.retranslate.QApplication.instance", staticmethod(lambda: None)
    )
    retranslate_all()  # must not raise


def test_retranslate_all_idempotent(qapp) -> None:
    _reset_stats()
    top = _Parent("x")
    try:
        retranslate_all()
        retranslate_all()
        retranslate_all()
        assert _Stats.parent_calls == 3
    finally:
        _teardown(top, qapp)