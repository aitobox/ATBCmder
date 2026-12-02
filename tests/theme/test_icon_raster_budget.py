"""App-icon cache and macOS 1x/2x icon raster budget (#393)."""

from __future__ import annotations

import sys
from unittest.mock import patch

import pytest
from PySide6.QtGui import QIcon


def test_app_icon_decoded_once_per_application(qapp):
    from atbcmder.ui import utils

    utils.invalidate_icon_cache()
    calls: list[int] = []
    real = utils._load_app_icon

    def spy() -> QIcon:
        calls.append(1)
        return real()

    with patch.object(utils, "_load_app_icon", spy):
        first = utils.get_app_icon()
        second = utils.get_app_icon()
        assert len(calls) == 1
        assert first.cacheKey() == second.cacheKey()

        utils.invalidate_icon_cache()
        utils.get_app_icon()
        assert len(calls) == 2


def test_app_icon_cache_keyed_to_application_instance(qapp, monkeypatch):
    from atbcmder.ui import utils

    utils.invalidate_icon_cache()
    utils.get_app_icon()
    assert utils._app_icon_cache is not None
    stale_icon = QIcon()
    monkeypatch.setattr(utils, "_app_icon_cache", (id(qapp) + 1, stale_icon))
    icon = utils.get_app_icon()
    assert utils._app_icon_cache[0] == id(qapp)
    assert icon is not stale_icon


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS raster budget")
def test_svg_and_fallback_icons_render_1x_2x_on_macos(qapp):
    from atbcmder.ui import utils

    assert utils._ICON_RENDER_SCALES == (1, 2)
    utils.invalidate_icon_cache()
    icon = utils.generate_fallback_icon("Hello", size=24)
    widths = sorted({s.width() for s in icon.availableSizes()})
    assert max(widths) <= 48


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS raster budget")
def test_symbol_icon_uses_dpr_2_on_macos(qapp):
    from atbcmder.ui import icons

    icons.clear_symbol_icon_cache()
    icon = icons.get_symbol_icon("up", 20)
    assert not icon.isNull()
    pm = icon.pixmap(20, 20)
    assert pm.width() <= 40 and pm.height() <= 40
    assert icons._SYMBOL_DPR == 2
