"""
Privilege elevation framework — detect and execute file operations with
administrator/root privileges when permission errors occur.

Supported methods:
  - macOS: ``osascript`` with "with administrator privileges"
  - Linux: ``pkexec`` (polkit) or ``sudo -A`` (SUDO_ASKPASS)
  - Windows: ``ShellExecuteW`` with "runas" verb
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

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

    # Directories need copytree(); copy2() raises IsADirectoryError for them.
    _COPY_SCRIPT = (
        "import sys, os, shutil\n"
        "s, d = sys.argv[1], sys.argv[2]\n"
        "if os.path.isdir(s) and not os.path.islink(s):\n"
        "    t = os.path.join(d, os.path.basename(s.rstrip(os.sep))) if os.path.isdir(d) else d\n"
        "    shutil.copytree(s, t, symlinks=True, dirs_exist_ok=True)\n"
        "else:\n"
        "    shutil.copy2(s, d, follow_symlinks=False)\n"
    )

    def copy(self, src: str, dst: str) -> ElevatedResult:
        return self.run_elevated(
            [sys.executable, "-c", self._COPY_SCRIPT, src, dst],
            description=f"Copy {src} → {dst}",
        )

    def move(self, src: str, dst: str) -> ElevatedResult:
        return self.run_elevated(
            [sys.executable, "-c", "import sys, shutil; shutil.move(sys.argv[1], sys.argv[2])", src, dst],
            description=f"Move {src} → {dst}",
        )

    def delete(self, path: str) -> ElevatedResult:
        return self.run_elevated(
            [sys.executable, "-c", "import sys, os, shutil; shutil.rmtree(sys.argv[1]) if os.path.isdir(sys.argv[1]) else os.remove(sys.argv[1])", path],
            description=f"Delete {path}",
        )

    def mkdir(self, path: str, mode: int = 0o755) -> ElevatedResult:
        return self.run_elevated(
            [sys.executable, "-c", "import sys, os; os.makedirs(sys.argv[1], exist_ok=True, mode=int(sys.argv[2]))", path, str(mode)],
            description=f"Create directory {path}",
        )


# ---------------------------------------------------------------------------
# macOS — osascript
# ---------------------------------------------------------------------------

class MacOSElevator(ElevatorBase):
    """macOS privilege elevation via AppleScript ``do shell script ... with administrator privileges``."""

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
                capture_output=True, text=True, timeout=120,
            )
            return ElevatedResult(
                success=proc.returncode == 0,
                stdout=proc.stdout,
                stderr=proc.stderr,
                return_code=proc.returncode,
                message="OK" if proc.returncode == 0 else proc.stderr.strip(),
            )
        except subprocess.TimeoutExpired:
            return ElevatedResult(success=False, message="Elevation timed out")
        except Exception as exc:
            return ElevatedResult(success=False, message=str(exc))

    @staticmethod
    def _quote_arg(arg: str) -> str:
        """Quote a shell argument for AppleScript 'do shell script'."""
        return "'" + arg.replace("'", "'\\''") + "'"


# ---------------------------------------------------------------------------
# Linux — pkexec / sudo
# ---------------------------------------------------------------------------

class SudoElevator(ElevatorBase):
    """Linux privilege elevation via pkexec or sudo -A."""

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
                full_cmd, capture_output=True, text=True, timeout=120,
            )
            return ElevatedResult(
                success=proc.returncode == 0,
                stdout=proc.stdout,
                stderr=proc.stderr,
                return_code=proc.returncode,
                message="OK" if proc.returncode == 0 else proc.stderr.strip(),
            )
        except subprocess.TimeoutExpired:
            return ElevatedResult(success=False, message="Elevation timed out")
        except FileNotFoundError:
            return ElevatedResult(success=False, message="No elevation tool found")
        except Exception as exc:
            return ElevatedResult(success=False, message=str(exc))


# ---------------------------------------------------------------------------
# Windows — runas
# ---------------------------------------------------------------------------

class WindowsElevator(ElevatorBase):
    """Windows privilege elevation via ShellExecuteW 'runas' verb."""

    def is_available(self) -> bool:
        return platform.system() == "Windows"

    def run_elevated(self, command: list[str], description: str = "") -> ElevatedResult:
        if not self.is_available():
            return ElevatedResult(success=False, message="Windows elevation not available on this platform")

        try:
            import ctypes
            import uuid
            # C1-2 fix: use a unique temp batch name to prevent multi-instance
            # file collisions. The output redirection to a static filename
            # (dc_elev_out.txt) was removed — it was never read back and caused
            # a race condition when multiple elevated operations ran concurrently.
            batch = tempfile.NamedTemporaryFile(
                mode="w", suffix=".bat", delete=False,
                prefix=f"dc_elev_{uuid.uuid4().hex[:8]}_"
            )
            batch.write("@echo off\n")
            # Write command without shell output redirection to avoid the static
            # filename race condition. Each argument is shell-quoted for cmd.exe.
            batch.write(" ".join(self._quote(a) for a in command) + "\n")
            # Batch file self-deletes upon completion to avoid race with async ShellExecuteW
            batch.write('del "%~f0" >nul 2>&1\n')
            batch.close()

            hwnd = 0
            operation = "runas"
            file = batch.name
            params = ""
            show = 0  # SW_HIDE
            result = ctypes.windll.shell32.ShellExecuteW(  # type: ignore[attr-defined]
                hwnd, operation, file, params, None, show
            )
            # ShellExecuteW returns HINSTANCE > 32 on success
            success = result > 32

            return ElevatedResult(
                success=success,
                message="OK" if success else "UAC elevation cancelled or failed",
            )
        except Exception as exc:
            return ElevatedResult(success=False, message=str(exc))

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