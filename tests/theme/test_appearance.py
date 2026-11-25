"""Native appearance observation must be disposable and delivered on the GUI thread."""
from __future__ import annotations

import importlib
import threading

from PySide6.QtCore import QThread

from atbcmder.core.theme_tokens import AppearanceState


def provider_class():
    assert importlib.util.find_spec("atbcmder.platform.appearance") is not None
    return importlib.import_module("atbcmder.platform.appearance").AppearanceProvider


def test_provider_start_stop_are_idempotent(qapp, qtbot) -> None:
    provider = provider_class()()
    provider.start()
    provider.start()
    provider.stop()
    provider.stop()
    assert isinstance(provider.read(), AppearanceState)


def test_native_api_failure_returns_fallback(qapp, monkeypatch) -> None:
    provider = provider_class()()
    monkeypatch.setattr(provider, "_read_macos", lambda dark: (_ for _ in ()).throw(RuntimeError("unavailable")))
    state = provider.read()
    assert isinstance(state, AppearanceState)


def test_appearance_callback_thread_and_disposal(qapp, qtbot, monkeypatch) -> None:
    provider = provider_class()()
    monkeypatch.setattr(provider, "read", lambda: AppearanceState(dark=True))
    seen = []
    provider.changed.connect(lambda state: seen.append((state, QThread.currentThread())))
    provider.start()
    worker = threading.Thread(target=provider.request_refresh)
    worker.start()
    worker.join()
    qtbot.waitUntil(lambda: len(seen) == 1)
    assert seen[0][0].dark
    assert seen[0][1] == qapp.thread()
    provider.stop()
    provider.request_refresh()
    qapp.processEvents()
    assert len(seen) == 1


def test_manager_uses_injected_appearance(qapp, fake_appearance_provider) -> None:
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.core.theme_tokens import contrast_ratio
    manager = ThemeManager(appearance_provider=fake_appearance_provider)
    manager.apply("stylish")
    fake_appearance_provider.set_state(AppearanceState(dark=True, reduce_motion=True))
    assert manager.appearance().dark
    assert manager.appearance().reduce_motion
    assert contrast_ratio(manager.tokens().selection_text, manager.tokens().selection) >= 4.5
