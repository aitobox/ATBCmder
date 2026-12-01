"""
External app finder — detect the best system application for a given file type.

Provides cross-platform discovery of external applications that can open files
the built-in viewer/editor cannot handle natively. On macOS, uses Launch Services
via ``open -Ra`` and ``NSWorkspace`` APIs. On Linux, uses ``xdg-mime``.
On Windows, falls back to shell associations.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from atbcmder.core.file_type_registry import EditorKind, resolve_editor_kind, resolve_viewer_panel

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExternalAppInfo:
    """Information about an external application that can handle a file type."""
    name: str          # Human-readable app name, e.g. "Visual Studio Code"
    path: str          # Full path to the app bundle / executable
    bundle_id: str = ""  # macOS bundle identifier (e.g. "com.microsoft.VSCode")

    def __str__(self) -> str:
        return self.name


def is_builtin_text_file(filepath: str) -> bool:
    """Check whether the file is a text/code type our built-in editor handles well."""
    return resolve_editor_kind(filepath) is EditorKind.TEXT


def is_builtin_viewable(filepath: str) -> bool:
    """Check whether the built-in UniversalViewer renders the file meaningfully.

    False for installers, compiled binaries and unknown binary content, which
    get an external-app fallback instead of a raw hex view.
    """
    return resolve_viewer_panel(filepath).viewable


def is_builtin_editable(filepath: str) -> bool:
    """Check whether F4 can open the file in the text or image editor."""
    return resolve_editor_kind(filepath) is not EditorKind.EXTERNAL_ONLY


# ---------------------------------------------------------------------------
# Platform-specific external app discovery
# ---------------------------------------------------------------------------

def find_external_app(filepath: str, for_editing: bool = False) -> Optional[ExternalAppInfo]:
    """Find the best external application to open *filepath*.

    Args:
        filepath: Absolute path to the file.
        for_editing: If True, prefer an editor app; otherwise a viewer app.

    Returns:
        An :class:`ExternalAppInfo` or ``None`` if no suitable app was found.
    """
    if sys.platform == "darwin":
        return _find_app_macos(filepath, for_editing)
    elif sys.platform.startswith("linux"):
        return _find_app_linux(filepath)
    elif sys.platform == "win32":
        return _find_app_windows(filepath)
    return None


def launch_external_app(app: ExternalAppInfo, filepath: str) -> bool:
    """Launch *app* to open *filepath*.

    Returns True if the process was spawned successfully.
    """
    try:
        # Validate that the application actually exists if a full path is specified
        if app.path:
            if sys.platform == "darwin" and app.path.endswith(".app"):
                if not os.path.exists(app.path):
                    _log.warning("App bundle does not exist: %s", app.path)
                    return False
            elif os.path.isabs(app.path) and not os.path.exists(app.path):
                _log.warning("App executable does not exist: %s", app.path)
                return False

        if sys.platform == "darwin":
            cmd = ["open", "-a", app.path if app.path else app.name, "--", filepath]
        elif sys.platform.startswith("linux"):
            cmd = [app.path if app.path else app.name, filepath]
        elif sys.platform == "win32":
            if app.path:
                cmd = [app.path, filepath]
            else:
                try:
                    os.startfile(filepath)  # type: ignore[attr-defined]
                    return True
                except OSError as e:
                    _log.warning("os.startfile failed: %s", e)
                    return False
        else:
            return False

        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (FileNotFoundError, OSError, PermissionError) as e:
        _log.warning("Failed to launch external app %s: %s", app.name, e)
        return False


# ---------------------------------------------------------------------------
# macOS implementation
# ---------------------------------------------------------------------------

def _find_app_macos(filepath: str, for_editing: bool = False) -> Optional[ExternalAppInfo]:
    """Use macOS Launch Services to find the default app for a file."""
    # Method 1: `open -Ra <filepath>` — returns the app path that macOS would use
    try:
        result = subprocess.run(
            ["open", "-Ra", filepath],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            app_path = result.stdout.strip()
            app_name = _extract_macos_app_name(app_path)
            bundle_id = _get_macos_bundle_id(app_path)
            return ExternalAppInfo(name=app_name, path=app_path, bundle_id=bundle_id)
    except (subprocess.TimeoutExpired, OSError) as e:
        _log.debug("open -Ra failed: %s", e)

    # Method 2: Try Launch Services via PyObjC (if available)
    try:
        return _find_via_launch_services(filepath, for_editing)
    except Exception as e:
        _log.debug("Launch Services lookup failed: %s", e)

    return None


def _extract_macos_app_name(app_path: str) -> str:
    """Extract human-readable app name from a macOS .app bundle path."""
    # e.g. "/Applications/Visual Studio Code.app" → "Visual Studio Code"
    for part in reversed(app_path.split("/")):
        if part.endswith(".app"):
            return part[:-4]
    return os.path.basename(app_path)


def _get_macos_bundle_id(app_path: str) -> str:
    """Get the CFBundleIdentifier from an app's Info.plist."""
    try:
        plist_path = os.path.join(app_path, "Contents", "Info.plist")
        if os.path.exists(plist_path):
            result = subprocess.run(
                ["defaults", "read", plist_path, "CFBundleIdentifier"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if result.returncode == 0:
                return result.stdout.strip()
    except (subprocess.TimeoutExpired, OSError):
        pass
    return ""


def _find_via_launch_services(filepath: str, for_editing: bool) -> Optional[ExternalAppInfo]:
    """Try to find an app via macOS LaunchServices / PyObjC."""
    try:
        from AppKit import NSWorkspace  # type: ignore[import-untyped]
        from Foundation import NSURL    # type: ignore[import-untyped]

        ws = NSWorkspace.sharedWorkspace()
        url = NSURL.fileURLWithPath_(filepath)

        # NSWorkspace.URLForApplicationToOpenURL_ (macOS 12+)
        if hasattr(ws, "URLForApplicationToOpenURL_"):
            app_url = ws.URLForApplicationToOpenURL_(url)
            if app_url:
                app_path = app_url.path()
                app_name = _extract_macos_app_name(app_path)
                bundle_id = _get_macos_bundle_id(app_path)
                return ExternalAppInfo(name=app_name, path=app_path, bundle_id=bundle_id)
    except ImportError:
        _log.debug("PyObjC not available for Launch Services lookup")
    return None


# ---------------------------------------------------------------------------
# Linux implementation
# ---------------------------------------------------------------------------

def _find_app_linux(filepath: str) -> Optional[ExternalAppInfo]:
    """Use xdg-mime to find the default app on Linux."""
    import mimetypes
    mime_type, _ = mimetypes.guess_type(filepath)
    if not mime_type:
        return None

    try:
        # xdg-mime query default <mimetype>  →  returns .desktop file name
        result = subprocess.run(
            ["xdg-mime", "query", "default", mime_type],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            desktop_file = result.stdout.strip()
            app_name = desktop_file.replace(".desktop", "").split(".")[-1]
            # Try to find the actual executable
            exec_path = _resolve_desktop_exec(desktop_file)
            if exec_path:
                return ExternalAppInfo(
                    name=app_name.replace("-", " ").title(),
                    path=exec_path,
                )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None


def _resolve_desktop_exec(desktop_file: str) -> str:
    """Resolve a .desktop file to its Exec= path."""
    search_dirs = [
        "/usr/share/applications",
        "/usr/local/share/applications",
        os.path.expanduser("~/.local/share/applications"),
    ]
    for d in search_dirs:
        path = os.path.join(d, desktop_file)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for line in f:
                        if line.startswith("Exec="):
                            # Exec=/usr/bin/code %U  → extract path
                            exec_cmd = line.strip().split("=", 1)[1]
                            # Remove field codes like %U, %f, etc.
                            parts = exec_cmd.split()
                            if parts:
                                return parts[0]
            except OSError:
                pass
    return desktop_file  # fallback: use the desktop file name itself


# ---------------------------------------------------------------------------
# Windows implementation
# ---------------------------------------------------------------------------

def _find_app_windows(filepath: str) -> Optional[ExternalAppInfo]:
    """Use Windows shell associations to find the default app."""
    ext = Path(filepath).suffix.lower()
    if not ext or not re.fullmatch(r"\.[\w-]+", ext):
        # Reject exotic extensions (e.g. ``.x&calc``) before they reach cmd.exe
        return None

    try:
        # assoc .ext  →  returns the file type
        result = subprocess.run(
            ["cmd", "/c", "assoc", ext],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            return None

        file_type = result.stdout.strip().split("=")[-1]

        # ftype <filetype>  →  returns the command
        result = subprocess.run(
            ["cmd", "/c", "ftype", file_type],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            cmd_line = result.stdout.strip().split("=", 1)[-1]
            # Extract executable path (quoted or unquoted first token)
            stripped = cmd_line.strip()
            if stripped.startswith('"'):
                exec_path = stripped[1:].split('"', 1)[0]
            else:
                parts = stripped.split()
                exec_path = parts[0] if parts else ""
            if not exec_path:
                return None
            app_name = Path(exec_path).stem.replace("_", " ").title()
            return ExternalAppInfo(name=app_name, path=exec_path)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None
