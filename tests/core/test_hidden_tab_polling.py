"""Hidden tabs pause 30 s attribute / color-tag polling and catch up when shown (#397)."""

from __future__ import annotations

import os
import threading
from unittest.mock import patch

import pytest

from atbcmder.core.config import Config
from atbcmder.core.fs_model import FileSystemModel


@pytest.fixture
def polling_model(qtbot, tmp_path):
    cfg = Config()
    cfg.set("auto_refresh", "watch_attributes_change", True)
    cfg.set("auto_refresh", "attr_poll_interval", 30)
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model._attr_poll_timer.isActive(), timeout=5000)
    yield model
    model.shutdown()


def test_hiding_pauses_timers(polling_model):
    polling_model._color_tag_poll_timer.start(30000)
    polling_model.set_results_visible(False)
    assert not polling_model._attr_poll_timer.isActive()
    assert not polling_model._color_tag_poll_timer.isActive()


def test_config_apply_does_not_restart_hidden_timers(polling_model):
    polling_model.set_results_visible(False)
    polling_model.apply_auto_refresh_config()
    polling_model._color_tag_enabled = True
    polling_model._apply_color_tag_poll_config()
    assert not polling_model._attr_poll_timer.isActive()
    assert not polling_model._color_tag_poll_timer.isActive()
    assert polling_model._attr_poll_timer.interval() == 30_000  # interval still applied


def test_app_activation_on_hidden_tab_is_deferred(polling_model):
    Config().set("auto_refresh", "watch_only_foreground", True)
    polling_model.set_results_visible(False)
    with patch.object(polling_model, "_do_refresh") as refresh:
        polling_model.set_app_active(True)
        refresh.assert_not_called()
        assert polling_model._deferred_app_refresh
        assert not polling_model._attr_poll_timer.isActive()

        polling_model.set_results_visible(True)
        refresh.assert_called_once()
    assert not polling_model._deferred_app_refresh
    assert polling_model._attr_poll_timer.isActive()


def test_showing_tab_restarts_timer_and_polls_async_once(polling_model):
    polling_model.set_results_visible(False)
    with patch.object(polling_model, "_poll_attributes") as poll, \
         patch.object(polling_model, "_do_refresh") as refresh:
        polling_model.set_results_visible(True)
        poll.assert_called_once()
        refresh.assert_not_called()
        polling_model.set_results_visible(True)  # already visible: no extra catch-up
        poll.assert_called_once()
    assert polling_model._attr_poll_timer.isActive()


def test_catch_up_poll_runs_on_worker_thread(polling_model):
    """The catch-up path starts AttrPollWorker; it never scans the dir on the GUI thread."""
    real_scandir = os.scandir
    gui_scans: list[str] = []

    def scandir_off_gui_thread(path=".", *args, **kwargs):
        # The patch is process-global, so the worker may hit it too: let it scan.
        if threading.current_thread() is threading.main_thread():
            gui_scans.append(str(path))
            raise AssertionError("sync scan")
        return real_scandir(path, *args, **kwargs)

    polling_model.set_results_visible(False)
    with patch("atbcmder.core.fs_model.os.scandir", side_effect=scandir_off_gui_thread):
        polling_model.set_results_visible(True)
    assert gui_scans == []
    assert polling_model._attr_poll_worker is not None
