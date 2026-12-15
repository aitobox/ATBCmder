"""
Tests for the privilege elevation framework — platform detection and result handling.
"""

import platform

import pytest

from atbcmder.core.elevation import (
    ElevatedResult, ElevatorBase, MacOSElevator, SudoElevator,
    WindowsElevator, detect_elevation_method, is_elevation_available,
    run_elevated,
)


class TestElevatedResult:
    def test_success(self):
        r = ElevatedResult(success=True, message="OK")
        assert r.success is True
        assert r.message == "OK"

    def test_failure(self):
        r = ElevatedResult(success=False, message="Denied")
        assert r.success is False


class TestMacOSElevator:
    def test_is_available_macos(self):
        elevator = MacOSElevator()
        if platform.system() == "Darwin":
            assert elevator.is_available() is True
        else:
            assert elevator.is_available() is False

    def test_quote_arg(self):
        assert MacOSElevator._quote_arg("hello") == "'hello'"

    def test_quote_arg_with_special(self):
        assert "'\\''" in MacOSElevator._quote_arg("it's")


class TestSudoElevator:
    def test_is_available_non_windows(self):
        elevator = SudoElevator()
        if platform.system() != "Windows":
            # May or may not be available depending on sudo/pkexec presence
            assert isinstance(elevator.is_available(), bool)
        else:
            assert elevator.is_available() is False


class TestWindowsElevator:
    def test_is_available_windows(self):
        elevator = WindowsElevator()
        if platform.system() == "Windows":
            assert elevator.is_available() is True
        else:
            assert elevator.is_available() is False


class TestDetection:
    def test_detect_returns_elevator_or_none(self):
        result = detect_elevation_method()
        assert result is None or isinstance(result, ElevatorBase)

    def test_is_elevation_available(self):
        assert isinstance(is_elevation_available(), bool)

    def test_run_elevated_no_method(self, monkeypatch):
        """When no elevation method is available, returns failure."""
        from atbcmder.core import elevation as elev_mod
        monkeypatch.setattr(elev_mod, "detect_elevation_method", lambda: None)
        result = run_elevated(["echo", "hi"])
        assert result.success is False


class TestElevatorBaseABC:
    def test_cannot_instantiate_directly(self):
        with pytest.raises(TypeError):
            ElevatorBase()

    def test_elevator_helper_command_uses_frozen_flag_for_nuitka_linux_bundle(
        self, tmp_path, monkeypatch
    ):
        fake_exe = tmp_path / "ATBCmder"
        fake_exe.write_text("#!/bin/sh\n", encoding="utf-8")
        (tmp_path / "install_source").write_text("appimage\n", encoding="utf-8")
        monkeypatch.setattr("sys.executable", str(fake_exe))
        monkeypatch.delattr("sys.frozen", raising=False)
        assert ElevatorBase.helper_command("copy", "/a", "/b") == [
            str(fake_exe),
            "--atb-elevated-helper",
            "copy",
            "/a",
            "/b",
        ]