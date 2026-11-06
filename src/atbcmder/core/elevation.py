"""
Privilege elevation framework — detect and execute file operations with
administrator/root privileges when permission errors occur.

Supported methods:
  - macOS: ``osascript`` with "with administrator privileges"
  - Linux: ``pkexec`` (polkit) or ``sudo -A`` (SUDO_ASKPASS)
  - Windows: ``ShellExecuteExW`` with "runas" verb, waiting on the process handle
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from atbcmder.core import elevated_helper
from atbcmder.platform.macos_sandbox import is_sandboxed


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------

@dataclass
class ElevatedResult:
    """Result of an elevated file operation."""
    success: bool
    message: str = ""
    stdout: str = ""
    stderr: str = ""
    return_code: int = 0

    @property
    def conflict(self) -> bool:
        """True when the destination already existed and nothing was changed.

        Callers should ask the user (overwrite / skip / rename) and retry with
        ``overwrite=True`` if appropriate.
        """
        return not self.success and self.return_code == elevated_helper.EXIT_CONFLICT


# ---------------------------------------------------------------------------
# Abstract elevator
# ---------------------------------------------------------------------------

class ElevatorBase(ABC):
    """Abstract base for platform-specific privilege elevation."""

    @abstractmethod
    def is_available(self) -> bool:
        """Check if this elevation method is available on the current system."""
        ...

    @abstractmethod
    def run_elevated(self, command: list[str], description: str = "") -> ElevatedResult:
        """Run *command* with elevated privileges.

        Returns an :class:`ElevatedResult` indicating success/failure.
        """
        ...

    # --- convenience wrappers ------------------------------------------------

    @staticmethod
    def helper_command(op: str, *args: str) -> list[str]:
        """Build the command line that runs :mod:`elevated_helper` for *op*.

        Frozen builds have no Python interpreter to pass ``-c`` to, so the
        application executable is re-launched with a dispatch flag (as Double
        Commander re-launches itself).  Source checkouts run the stdlib-only
        helper by path in isolated mode, which works under sudo/pkexec even
        though they strip PYTHONPATH.
        """
        if getattr(sys, "frozen", False):
            return [sys.executable, elevated_helper.FROZEN_FLAG, op, *args]
        return [sys.executable, "-I", os.path.abspath(elevated_helper.__file__), op, *args]

    def copy(self, src: str, dst: str, overwrite: bool = False) -> ElevatedResult:
        """Copy *src* to *dst*; an existing destination yields ``result.conflict``."""
        flags = ["--overwrite"] if overwrite else []
        return self.run_elevated(
            self.helper_command("copy", *flags, src, dst),
            description=f"Copy {src} → {dst}",
        )

    def move(self, src: str, dst: str, overwrite: bool = False) -> ElevatedResult:
        """Move *src* to *dst*; an existing destination yields ``result.conflict``."""
        flags = ["--overwrite"] if overwrite else []
        return self.run_elevated(
            self.helper_command("move", *flags, src, dst),
            description=f"Move {src} → {dst}",
        )

    def delete(self, path: str) -> ElevatedResult:
        return self.run_elevated(
            self.helper_command("delete", path),
            description=f"Delete {path}",
        )

    def mkdir(self, path: str, mode: int = 0o755) -> ElevatedResult:
        return self.run_elevated(
            self.helper_command("mkdir", path, str(mode)),
            description=f"Create directory {path}",
        )


# ---------------------------------------------------------------------------
# macOS — osascript
# ---------------------------------------------------------------------------

def _timeout_result(timeout: float | None) -> ElevatedResult:
    # Killing osascript/sudo does not stop the privileged child, so the work
    # may still complete: never report a timeout as a definite failure.
    return ElevatedResult(
        success=False,
        return_code=-1,
        message=(
            "Elevated operation did not finish"
            + (f" within {timeout:g} s" if timeout is not None else "")
            + "; its outcome is unknown"
        ),
    )


def _completed_result(proc: subprocess.CompletedProcess) -> ElevatedResult:
    return ElevatedResult(
        success=proc.returncode == 0,
        stdout=proc.stdout,
        stderr=proc.stderr,
        return_code=proc.returncode,
        message="OK" if proc.returncode == 0 else proc.stderr.strip(),
    )


class MacOSElevator(ElevatorBase):
    """macOS privilege elevation via AppleScript ``do shell script ... with administrator privileges``."""

    #: Optional wall-clock limit (seconds). ``None`` waits for the operation:
    #: the password dialog has its own Cancel and copies may take long.
    timeout: float | None = None

    def is_available(self) -> bool:
        return platform.system() == "Darwin" and not is_sandboxed()

    def run_elevated(self, command: list[str], description: str = "") -> ElevatedResult:
        if not self.is_available():
            return ElevatedResult(success=False, message="macOS elevation not available on this platform")

        # Build the shell command string
        shell_cmd = " ".join(self._quote_arg(a) for a in command)
        applescript_safe = shell_cmd.replace('\\', '\\\\').replace('"', '\\"')
        applescript = f'do shell script "{applescript_safe}" with administrator privileges'

        try:
            proc = subprocess.run(
                ["osascript", "-e", applescript],
                capture_output=True, text=True, timeout=self.timeout,
            )
        except subprocess.TimeoutExpired:
            return _timeout_result(self.timeout)
        except OSError as exc:
            return ElevatedResult(success=False, message=str(exc))
        result = _completed_result(proc)
        if proc.returncode != 0:
            # osascript always exits 1; the shell command's real exit status is
            # the AppleScript error number: "execution error: <stderr> (N)".
            match = re.search(r"\((-?\d+)\)\s*$", proc.stderr.strip())
            status = int(match.group(1)) if match else None
            if status == -128:
                result.message = "Elevation cancelled by user"
            elif status is not None and status > 0:
                result.return_code = status
        return result

    @staticmethod
    def _quote_arg(arg: str) -> str:
        """Quote a shell argument for AppleScript 'do shell script'."""
        return "'" + arg.replace("'", "'\\''") + "'"


# ---------------------------------------------------------------------------
# Linux — pkexec / sudo
# ---------------------------------------------------------------------------

class SudoElevator(ElevatorBase):
    """Linux privilege elevation via pkexec or sudo -A."""

    #: Optional wall-clock limit (seconds); ``None`` waits for completion.
    timeout: float | None = None

    def is_available(self) -> bool:
        return platform.system() != "Windows" and (
            shutil.which("pkexec") is not None or shutil.which("sudo") is not None
        )

    def _use_pkexec(self) -> bool:
        return shutil.which("pkexec") is not None

    def run_elevated(self, command: list[str], description: str = "") -> ElevatedResult:
        if self._use_pkexec():
            full_cmd = ["pkexec"] + command
        else:
            # sudo -A (askpass) — requires SUDO_ASKPASS to be set
            askpass = os.environ.get("SUDO_ASKPASS", "")
            if askpass:
                full_cmd = ["sudo", "-A"] + command
            else:
                full_cmd = ["sudo"] + command

        try:
            proc = subprocess.run(
                full_cmd, capture_output=True, text=True, timeout=self.timeout,
            )
            result = _completed_result(proc)
            # pkexec: 126 = authorization dismissed/denied, 127 = not authorized.
            if full_cmd[0] == "pkexec" and proc.returncode in (126, 127) and not proc.stderr.strip():
                result.message = "Elevation cancelled by user"
            return result
        except subprocess.TimeoutExpired:
            return _timeout_result(self.timeout)
        except FileNotFoundError:
            return ElevatedResult(success=False, message="No elevation tool found")
        except Exception as exc:
            return ElevatedResult(success=False, message=str(exc))


# ---------------------------------------------------------------------------
# Windows — runas
# ---------------------------------------------------------------------------

class WindowsElevator(ElevatorBase):
    """Windows privilege elevation via ShellExecuteExW 'runas' verb (waits for completion)."""

    def is_available(self) -> bool:
        return platform.system() == "Windows"

    _ERROR_CANCELLED = 1223  # user declined the UAC prompt

    def run_elevated(self, command: list[str], description: str = "") -> ElevatedResult:
        if not self.is_available():
            return ElevatedResult(success=False, message="Windows elevation not available on this platform")

        # Unique names: concurrent elevated operations must not collide.
        tag = uuid.uuid4().hex[:8]
        tmp_dir = tempfile.gettempdir()
        batch_path = os.path.join(tmp_dir, f"dc_elev_{tag}.bat")
        err_path = os.path.join(tmp_dir, f"dc_elev_{tag}.err")
        try:
            with open(batch_path, "w", encoding="utf-8") as batch:
                batch.write("@echo off\n")
                batch.write("chcp 65001 >nul\n")
                batch.write(" ".join(self._quote(a) for a in command)
                            + f" 2>{self._quote(err_path)}\n")
                batch.write("exit /b %errorlevel%\n")
            started, exit_code, win_error = self._shell_execute_and_wait(batch_path)
            stderr = ""
            try:
                with open(err_path, encoding="utf-8", errors="replace") as fh:
                    stderr = fh.read()
            except OSError:
                pass
        except Exception as exc:  # noqa: BLE001 - ctypes / filesystem failures
            return ElevatedResult(success=False, message=str(exc))
        finally:
            for leftover in (batch_path, err_path):
                try:
                    os.remove(leftover)
                except OSError:
                    pass

        if not started:
            if win_error == self._ERROR_CANCELLED:
                return ElevatedResult(success=False, return_code=-1,
                                      message="UAC elevation cancelled by user")
            return ElevatedResult(success=False, return_code=-1,
                                  message=f"UAC elevation failed (Windows error {win_error})")
        return ElevatedResult(
            success=exit_code == 0,
            stderr=stderr,
            return_code=exit_code,
            message="OK" if exit_code == 0 else (stderr.strip() or f"Exit code {exit_code}"),
        )

    @staticmethod
    def _shell_execute_and_wait(batch_path: str) -> tuple[bool, int, int]:
        """Run *batch_path* elevated via ``ShellExecuteExW`` and wait for it.

        Returns ``(started, exit_code, win_error)``.  Unlike ``ShellExecuteW``,
        this keeps the process handle so the result reflects the finished work.
        """
        import ctypes
        from ctypes import wintypes

        class SHELLEXECUTEINFOW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("fMask", ctypes.c_ulong),
                ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR),
                ("lpFile", wintypes.LPCWSTR),
                ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR),
                ("nShow", ctypes.c_int),
                ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p),
                ("lpClass", wintypes.LPCWSTR),
                ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD),
                ("hIconOrMonitor", wintypes.HANDLE),
                ("hProcess", wintypes.HANDLE),
            ]

        SEE_MASK_NOCLOSEPROCESS = 0x00000040
        SEE_MASK_NOASYNC = 0x00000100
        INFINITE = 0xFFFFFFFF

        shell32 = ctypes.WinDLL("shell32", use_last_error=True)  # type: ignore[attr-defined]
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
        shell32.ShellExecuteExW.restype = wintypes.BOOL
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        info = SHELLEXECUTEINFOW()
        info.cbSize = ctypes.sizeof(info)
        info.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
        info.lpVerb = "runas"
        info.lpFile = batch_path
        info.nShow = 0  # SW_HIDE
        if not shell32.ShellExecuteExW(ctypes.byref(info)):
            return False, -1, ctypes.get_last_error()
        if not info.hProcess:
            # No process handle (should not happen for a .bat): cannot verify.
            return False, -1, 0
        try:
            kernel32.WaitForSingleObject(info.hProcess, INFINITE)
            code = wintypes.DWORD(0)
            if not kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code)):
                return False, -1, ctypes.get_last_error()
            return True, int(code.value), 0
        finally:
            kernel32.CloseHandle(info.hProcess)

    @staticmethod
    def _quote(arg: str) -> str:
        if not arg:
            return '""'
        # Escape quotes by doubling them
        arg = arg.replace('"', '""')
        # Escape percent signs by doubling them
        arg = arg.replace('%', '%%')
        return f'"{arg}"'



# ---------------------------------------------------------------------------
# Factory / auto-detection
# ---------------------------------------------------------------------------

def detect_elevation_method() -> Optional[ElevatorBase]:
    """Auto-detect the best available elevation method for the current platform."""
    candidates: list[ElevatorBase] = []

    system = platform.system()
    if system == "Darwin":
        candidates.append(MacOSElevator())
    elif system == "Windows":
        candidates.append(WindowsElevator())
    else:
        candidates.append(SudoElevator())

    for elevator in candidates:
        if elevator.is_available():
            return elevator
    return None


def run_elevated(command: list[str], description: str = "") -> ElevatedResult:
    """Convenience: detect elevation method and run *command* elevated."""
    elevator = detect_elevation_method()
    if elevator is None:
        return ElevatedResult(success=False, message="No elevation method available")
    return elevator.run_elevated(command, description)


def is_elevation_available() -> bool:
    """Check if any elevation method is available."""
    return detect_elevation_method() is not None