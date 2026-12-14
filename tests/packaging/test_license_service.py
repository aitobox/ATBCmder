from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock

import pytest

from atbcmder.core.license_service import (
    LicenseService,
    LicenseState,
    get_license_service,
    reset_license_service,
)
from tests._paths import REPO_ROOT


@pytest.fixture(autouse=True)
def _reset_license_singleton(monkeypatch):
    """Ensure each test gets a fresh LicenseService singleton."""
    reset_license_service()
    monkeypatch.delenv("ATB_LICENSE_MOCK", raising=False)
    monkeypatch.delenv("ATB_TRIAL_DAYS_MOCK", raising=False)
    yield
    reset_license_service()
    os.environ.pop('ATB_LICENSE_MOCK', None)
    os.environ.pop('ATB_TRIAL_DAYS_MOCK', None)


def test_license_state_enum():
    assert LicenseState.UNKNOWN == 0
    assert LicenseState.TRIAL_ACTIVE == 1
    assert LicenseState.TRIAL_EXPIRED == 2
    assert LicenseState.LICENSED == 3


def test_mock_environment_state(monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    service = LicenseService(dylib_path=None)
    state = service.check()
    assert state == LicenseState.LICENSED
    assert service.current_state == LicenseState.LICENSED


def test_mock_trial_active(monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "45")
    service = LicenseService(dylib_path=None)
    state = service.check()
    assert state == LicenseState.TRIAL_ACTIVE
    assert service.days_remaining() == 45


def test_mock_trial_expired(monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    service = LicenseService(dylib_path=None)
    state = service.check()
    assert state == LicenseState.TRIAL_EXPIRED
    assert service.days_remaining() == 0


def test_fallback_when_no_dylib(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("ATB_LICENSE_MOCK", raising=False)
    monkeypatch.delenv("ATB_TRIAL_DAYS_MOCK", raising=False)
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    state = service.check()
    assert state == LicenseState.TRIAL_ACTIVE
    assert service.days_remaining() == 90


def test_singleton_accessor():
    reset_license_service()
    s1 = get_license_service()
    s2 = get_license_service()
    assert s1 is s2
    reset_license_service()


def test_purchase_fallback_without_dylib():
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    result: dict[str, object] = {}

    def callback(success: bool, err_msg: str | None) -> None:
        result["success"] = success
        result["error"] = err_msg

    service.purchase(callback)
    assert result["success"] is False
    assert result["error"] is not None
    assert "StoreKit unavailable" in str(result["error"])


def test_restore_fallback_without_dylib():
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    result: dict[str, object] = {}

    def callback(success: bool, err_msg: str | None) -> None:
        result["success"] = success
        result["error"] = err_msg

    service.restore(callback)
    assert result["success"] is False
    assert result["error"] is not None
    assert "StoreKit unavailable" in str(result["error"])


def test_purchase_and_restore_no_callback_does_not_crash():
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    # Calling without callback should be a safe no-op
    service.purchase(None)
    service.restore(None)
    service.refresh()


def test_refresh_mock_env(monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    service.check()
    assert service.current_state == LicenseState.TRIAL_ACTIVE

    events: list[LicenseState] = []
    service.state_changed.connect(events.append)

    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    service.refresh()
    assert service.current_state == LicenseState.LICENSED
    assert len(events) == 1
    assert events[0] == LicenseState.LICENSED


def test_invalid_mock_env(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("ATB_LICENSE_MOCK", "INVALID_STATE_NAME")
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    state = service.check()
    # Falls back to trial active
    assert state == LicenseState.TRIAL_ACTIVE
    assert service.days_remaining() == 90


def test_non_darwin_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    service = LicenseService(dylib_path="/some/path.dylib")
    assert service._lib is None
    state = service.check()
    assert state == LicenseState.LICENSED
    assert service.days_remaining() == 0


def test_linux_refresh_emits_licensed(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    service = LicenseService(dylib_path=None)
    events: list[LicenseState] = []
    service.state_changed.connect(events.append)
    service.refresh()
    assert service.current_state == LicenseState.LICENSED
    assert events == [LicenseState.LICENSED]
    service.refresh()  # no change, no second signal
    assert events == [LicenseState.LICENSED]


def test_linux_still_honors_mock_env(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    service = LicenseService(dylib_path=None)
    assert service.check() == LicenseState.TRIAL_EXPIRED


def test_repo_dylib_autodiscovery():
    repo_dylib = (
        REPO_ROOT
        / "swift" / "build" / "libATBLicenseKit.dylib"
    )
    if not repo_dylib.exists():
        pytest.skip("libATBLicenseKit.dylib not built yet")

    service = LicenseService(dylib_path=None)
    assert service._lib is not None


def test_real_dylib_loading_if_exists(monkeypatch):
    monkeypatch.delenv("ATB_LICENSE_MOCK", raising=False)
    monkeypatch.delenv("ATB_TRIAL_DAYS_MOCK", raising=False)

    dylib = (
        REPO_ROOT
        / "swift" / "build" / "libATBLicenseKit.dylib"
    )
    if not dylib.exists():
        pytest.skip("libATBLicenseKit.dylib not built yet")

    service = LicenseService(dylib_path=str(dylib))
    assert service._lib is not None
    state = service.check()
    assert isinstance(state, LicenseState)
    days = service.days_remaining()
    assert isinstance(days, int)
    assert days >= 0


def test_mock_cdll_purchase_success():
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    mock_lib = MagicMock()

    captured_cb = None

    def fake_atb_purchase(cb):
        nonlocal captured_cb
        captured_cb = cb

    mock_lib.atb_purchase = fake_atb_purchase
    service._lib = mock_lib

    events: list[LicenseState] = []
    service.state_changed.connect(events.append)

    cb_result: dict[str, object] = {}

    def on_complete(success: bool, err_msg: str | None) -> None:
        cb_result["success"] = success
        cb_result["error"] = err_msg

    service.purchase(on_complete)
    assert captured_cb is not None

    # Simulate C callback invocation: success=1, error_code=0 (no error)
    captured_cb(1, 0)

    assert cb_result["success"] is True
    assert cb_result["error"] is None
    assert service.current_state == LicenseState.LICENSED
    assert len(events) == 1
    assert events[0] == LicenseState.LICENSED


def test_mock_cdll_purchase_failure(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    mock_lib = MagicMock()

    captured_cb = None

    def fake_atb_purchase(cb):
        nonlocal captured_cb
        captured_cb = cb

    mock_lib.atb_purchase = fake_atb_purchase
    service._lib = mock_lib

    events: list[LicenseState] = []
    service.state_changed.connect(events.append)

    cb_result: dict[str, object] = {}

    def on_complete(success: bool, err_msg: str | None) -> None:
        cb_result["success"] = success
        cb_result["error"] = err_msg

    service.purchase(on_complete)
    assert captured_cb is not None

    # Simulate C callback invocation: success=0, error_code=1 (cancelled)
    captured_cb(0, 1)

    assert cb_result["success"] is False
    assert cb_result["error"] == "Purchase cancelled by user"
    assert service.current_state != LicenseState.LICENSED
    assert len(events) == 0


def test_mock_cdll_restore_success():
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    mock_lib = MagicMock()

    captured_cb = None

    def fake_atb_restore(cb):
        nonlocal captured_cb
        captured_cb = cb

    mock_lib.atb_restore = fake_atb_restore
    service._lib = mock_lib

    events: list[LicenseState] = []
    service.state_changed.connect(events.append)

    cb_result: dict[str, object] = {}

    def on_complete(success: bool, err_msg: str | None) -> None:
        cb_result["success"] = success
        cb_result["error"] = err_msg

    service.restore(on_complete)
    assert captured_cb is not None

    captured_cb(1, 0)

    assert cb_result["success"] is True
    assert cb_result["error"] is None
    assert service.current_state == LicenseState.LICENSED
    assert len(events) == 1


def test_mock_cdll_refresh(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    mock_lib = MagicMock()

    captured_cb = None

    def fake_atb_refresh(cb):
        nonlocal captured_cb
        captured_cb = cb

    mock_lib.atb_refresh = fake_atb_refresh
    mock_lib.atb_get_trial_days_remaining.return_value = 85
    service._lib = mock_lib

    events: list[LicenseState] = []
    service.state_changed.connect(events.append)

    service.refresh()
    assert captured_cb is not None

    # Simulate C callback returning TRIAL_ACTIVE (1)
    captured_cb(1)

    assert service.current_state == LicenseState.TRIAL_ACTIVE
    assert service.days_remaining() == 85
    assert len(events) == 1
    assert events[0] == LicenseState.TRIAL_ACTIVE
