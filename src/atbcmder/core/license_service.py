"""
License and In-App Purchase service for ATBCmder.

Interacts with native ATBLicenseKit.dylib on macOS via ctypes.
Provides trial countdown, state tracking, and purchase triggers.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
from enum import IntEnum
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Signal

from atbcmder.core.i18n import tr

logger = logging.getLogger(__name__)


def _is_linux() -> bool:
    """Return whether this is the free Linux edition (read at call time for tests)."""
    return sys.platform.startswith("linux")


class LicenseState(IntEnum):
    """Licensing and trial state."""
    UNKNOWN = 0
    TRIAL_ACTIVE = 1
    TRIAL_EXPIRED = 2
    LICENSED = 3


# C callback types
# Note: Swift bridge passes error codes (Int32) instead of error strings.
C_RESULT_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_int32, ctypes.c_int32)
C_REFRESH_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_int32)


_mock_ignored_warned = False


def _license_mock_env() -> str | None:
    """Return ``ATB_LICENSE_MOCK`` only in development (unfrozen) runs.

    Packaged builds must never let an environment variable override the
    real license state, so the mock is ignored there (warned once).
    """
    global _mock_ignored_warned
    value = os.environ.get("ATB_LICENSE_MOCK")
    if not value:
        return None
    if getattr(sys, "frozen", False):
        if not _mock_ignored_warned:
            logger.warning("ATB_LICENSE_MOCK is ignored in packaged builds")
            _mock_ignored_warned = True
        return None
    return value


class LicenseService(QObject):
    """Singleton service managing application licensing and trial period."""

    state_changed = Signal(object)  # Emits LicenseState

    def __init__(self, dylib_path: str | None = None) -> None:
        super().__init__()
        self._current_state = LicenseState.UNKNOWN
        self._days_remaining = 90
        self._lib: ctypes.CDLL | None = None
        self._c_callbacks: list = []  # Keep references to prevent GC

        self._init_dylib(dylib_path)

    def _find_dylib(self) -> str | None:
        # 1. Check bundled App Frameworks directory relative to executable
        exe_path = Path(sys.executable).resolve()
        candidates: list[Path] = [
            exe_path.parent.parent / "Frameworks" / "libATBLicenseKit.dylib",
            exe_path.parent / "Frameworks" / "libATBLicenseKit.dylib",
        ]

        # 2. Check upward search for Contents/Frameworks in .app bundle
        for base in (exe_path, Path(__file__).resolve()):
            for parent in base.parents:
                if parent.name == "Contents":
                    candidates.append(
                        parent / "Frameworks" / "libATBLicenseKit.dylib"
                    )
                elif parent.suffix == ".app":
                    candidates.append(
                        parent / "Contents" / "Frameworks" / "libATBLicenseKit.dylib"
                    )

        # 3. Check repository build path (for development)
        repo_build = (
            Path(__file__).resolve().parents[3]
            / "swift" / "build" / "libATBLicenseKit.dylib"
        )
        candidates.append(repo_build)

        for path in candidates:
            if path.is_file():
                return str(path)

        return None

    def _init_dylib(self, custom_path: str | None = None) -> None:
        if sys.platform != "darwin":
            logger.info(
                "Non-macOS platform; license manager in fallback mode."
            )
            return

        target_path = (
            custom_path if custom_path is not None else self._find_dylib()
        )
        if not target_path or not os.path.exists(target_path):
            logger.warning(
                "ATBLicenseKit.dylib not found. "
                "Falling back to default trial mode."
            )
            return

        try:
            lib = ctypes.CDLL(target_path)
            # Setup signatures
            lib.atb_check_license.restype = ctypes.c_int32
            lib.atb_check_license.argtypes = []

            lib.atb_get_trial_days_remaining.restype = ctypes.c_int32
            lib.atb_get_trial_days_remaining.argtypes = []

            lib.atb_purchase.restype = None
            lib.atb_purchase.argtypes = [C_RESULT_CALLBACK]

            lib.atb_restore.restype = None
            lib.atb_restore.argtypes = [C_RESULT_CALLBACK]

            lib.atb_refresh.restype = None
            lib.atb_refresh.argtypes = [C_REFRESH_CALLBACK]

            if hasattr(lib, "atb_free_string"):
                lib.atb_free_string.restype = None
                lib.atb_free_string.argtypes = [ctypes.c_void_p]

            self._lib = lib
            logger.info(
                "Loaded ATBLicenseKit.dylib successfully from %s", target_path
            )
        except Exception as e:
            logger.error("Failed to load ATBLicenseKit.dylib: %s", e)
            self._lib = None

    @property
    def current_state(self) -> LicenseState:
        return self._current_state

    def days_remaining(self) -> int:
        return self._days_remaining

    def _translate_error_code(self, code: int) -> str:
        """Translate Swift error code to localized string."""
        error_map = {
            0: "",  # No error
            1: tr("Purchase cancelled by user"),
            2: tr("Product not found"),
            3: tr("Purchase failed. Please check your network connection."),
            4: tr("An unknown error occurred"),
        }
        return error_map.get(code, tr("An unknown error occurred"))

    def check(self) -> LicenseState:
        """Evaluate and return current licensing state."""
        # 1. Check environment variable mock (for testing/CI)
        mock_env = _license_mock_env()
        if mock_env:
            try:
                state = LicenseState[mock_env.strip().upper()]
                self._current_state = state
                days_mock = os.environ.get("ATB_TRIAL_DAYS_MOCK")
                if days_mock and days_mock.strip().isdecimal():
                    self._days_remaining = int(days_mock.strip())
                elif state == LicenseState.TRIAL_EXPIRED:
                    self._days_remaining = 0
                elif (
                    state == LicenseState.TRIAL_ACTIVE
                    and not (days_mock and days_mock.strip().isdecimal())
                ):
                    self._days_remaining = 90
                return state
            except KeyError:
                logger.warning("Invalid ATB_LICENSE_MOCK value: %s", mock_env)

        # 2. Linux is a free edition: always fully licensed, no trial or paywall.
        if _is_linux():
            self._current_state = LicenseState.LICENSED
            self._days_remaining = 0
            return self._current_state

        # 3. Check native dylib
        if self._lib:
            try:
                raw_state = self._lib.atb_check_license()
                self._current_state = LicenseState(raw_state)
                self._days_remaining = (
                    self._lib.atb_get_trial_days_remaining()
                )
                return self._current_state
            except Exception as e:
                logger.error("Error invoking atb_check_license: %s", e)

        # 4. Fallback. A packaged build without a working licence library must
        # not hand out a fresh 90-day trial on every launch; report UNKNOWN.
        if getattr(sys, "frozen", False):
            self._current_state = LicenseState.UNKNOWN
            self._days_remaining = 0
            return self._current_state
        # Development runs keep the trial so the app stays usable from source.
        self._current_state = LicenseState.TRIAL_ACTIVE
        self._days_remaining = 90
        return self._current_state

    def purchase(
        self,
        on_complete: Callable[[bool, str | None], None] | None = None,
    ) -> None:
        """Trigger App Store lifetime purchase via StoreKit 2."""
        if not self._lib:
            if on_complete:
                on_complete(
                    False, tr("StoreKit unavailable in this environment")
                )
            return

        def py_callback(success: int, error_code: int) -> None:
            is_ok = bool(success)
            err_msg: str | None = None
            if not is_ok and error_code:
                err_msg = self._translate_error_code(error_code)
            if is_ok:
                self._current_state = LicenseState.LICENSED
                self.state_changed.emit(self._current_state)
            if on_complete:
                on_complete(is_ok, err_msg)
            try:
                self._c_callbacks.remove(c_cb)
            except ValueError:
                pass

        c_cb = C_RESULT_CALLBACK(py_callback)
        self._c_callbacks.append(c_cb)
        self._lib.atb_purchase(c_cb)

    def restore(
        self,
        on_complete: Callable[[bool, str | None], None] | None = None,
    ) -> None:
        """Restore previous purchases from App Store."""
        if not self._lib:
            if on_complete:
                on_complete(
                    False, tr("StoreKit unavailable in this environment")
                )
            return

        def py_callback(success: int, error_code: int) -> None:
            is_ok = bool(success)
            err_msg: str | None = None
            if not is_ok and error_code:
                err_msg = self._translate_error_code(error_code)
            if is_ok:
                self._current_state = LicenseState.LICENSED
                self.state_changed.emit(self._current_state)
            if on_complete:
                on_complete(is_ok, err_msg)
            try:
                self._c_callbacks.remove(c_cb)
            except ValueError:
                pass

        c_cb = C_RESULT_CALLBACK(py_callback)
        self._c_callbacks.append(c_cb)
        self._lib.atb_restore(c_cb)

    def refresh(self) -> None:
        """Refresh licensing status from Keychain / StoreKit."""
        mock_env = _license_mock_env()
        if mock_env:
            old_state = self._current_state
            old_days = self._days_remaining
            new_state = self.check()
            if new_state != old_state or self._days_remaining != old_days:
                self.state_changed.emit(self._current_state)
            return

        if _is_linux():
            old_state = self._current_state
            old_days = self._days_remaining
            self.check()
            if self._current_state != old_state or self._days_remaining != old_days:
                self.state_changed.emit(self._current_state)
            return

        if not self._lib:
            return

        def py_refresh(raw_state: int) -> None:
            new_state = LicenseState(raw_state)
            new_days = (
                self._lib.atb_get_trial_days_remaining()
                if self._lib
                else 0
            )
            old_days = self._days_remaining
            self._days_remaining = new_days
            if new_state != self._current_state or new_days != old_days:
                self._current_state = new_state
                self.state_changed.emit(self._current_state)
            try:
                self._c_callbacks.remove(c_cb)
            except ValueError:
                pass

        c_cb = C_REFRESH_CALLBACK(py_refresh)
        self._c_callbacks.append(c_cb)
        self._lib.atb_refresh(c_cb)


_instance: LicenseService | None = None


def get_license_service() -> LicenseService:
    """Retrieve the application-wide LicenseService singleton."""
    global _instance
    if _instance is None:
        _instance = LicenseService()
    return _instance


def reset_license_service() -> None:
    """Reset the singleton instance (primarily for testing)."""
    global _instance
    _instance = None
