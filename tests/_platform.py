"""Helpers that make platform-gated code behave as on another OS during a test.

Most suites run on both macOS and Linux CI hosts. Tests that cover macOS-only
behaviour pin it with :func:`pretend_platform` so they keep passing on Linux::

    from tests._platform import pretend_platform

    def test_mount(monkeypatch):
        pretend_platform(monkeypatch, "darwin")
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from atbcmder.platform import capabilities

_REAL_FEATURE_AVAILABLE: Callable[..., bool] = capabilities.feature_available


def pretend_platform(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Answer every ``feature_available`` call as the OS *name* would."""

    def _feature_available(feature: str, *, platform_name: str | None = None, **kwargs: object) -> bool:
        return _REAL_FEATURE_AVAILABLE(feature, platform_name=name, **kwargs)

    monkeypatch.setattr(capabilities, "feature_available", _feature_available)


def macos_only(reason: str) -> pytest.MarkDecorator:
    """Skip a test off macOS because it needs *reason* (a macOS framework, tool or path)."""
    return pytest.mark.skipif(not _is_macos(), reason=f"macOS-only: {reason}")


def _is_macos() -> bool:
    import sys

    return sys.platform == "darwin"
