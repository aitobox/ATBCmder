"""
macOS-specific integrations for ATBCmder.

Provides helper functions for:
- QuickLook preview (qlmanage -p)
- Spotlight search (mdfind)
- Trash operations (send2trash or subprocess fallback)
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


FULL_DISK_ACCESS_SETTINGS_URL = (
    "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
)


def open_full_disk_access_settings() -> bool:
    """Open the manual macOS Full Disk Access settings pane."""
    if sys.platform != "darwin":
        return False
    try:
        subprocess.Popen(
            ["/usr/bin/open", FULL_DISK_ACCESS_SETTINGS_URL],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (FileNotFoundError, OSError):
        return False


def show_quicklook(filepath: str) -> bool:
    """Launch macOS QuickLook preview for the given file.

    Uses ``qlmanage -p`` to open the native QuickLook panel.

    Args:
        filepath: Absolute or relative path to the file to preview.

    Returns:
        True if qlmanage was launched without error, False otherwise.
        Note: qlmanage is non-blocking; this returns as soon as the
        process is spawned.
    """
    if sys.platform != "darwin":
        return False
    try:
        subprocess.Popen(
            ["qlmanage", "-p", str(filepath)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (FileNotFoundError, OSError):
        return False


def build_mdfind_query(
    pattern: str,
    content_text: str = "",
    min_size: int = 0,
    max_size: int = -1,
    days_old: int = -1,
    is_regex: bool = False,
) -> str:
    """Build a Spotlight mdfind query string based on standard search filters."""
    parts = []
    
    # Pattern
    if not is_regex and pattern and pattern != "*":
        raw_patterns = [p.strip() for p in pattern.split(";") if p.strip()]
        if raw_patterns:
            # If pattern has no wildcards (* or ?), wrap with * for fuzzy substring search
            patterns = [p if ("*" in p or "?" in p) else f"*{p}*" for p in raw_patterns]
            # e.g., kMDItemDisplayName == "*.py"c
            p_queries = [f'kMDItemDisplayName == "{p}"c' for p in patterns]
            parts.append("(" + " || ".join(p_queries) + ")")
            
    # Content text
    if content_text:
        # 'c' means case-insensitive
        parts.append(f'kMDItemTextContent == "*{content_text}*"c')
        
    # Size limits
    if min_size > 0:
        parts.append(f"kMDItemFSSize >= {min_size}")
    if max_size >= 0:
        parts.append(f"kMDItemFSSize <= {max_size}")
        
    # Date limits
    if days_old > 0:
        parts.append(f"kMDItemFSContentChangeDate >= $time.today(-{days_old})")
        
    return " && ".join(parts)


def spotlight_search(query: str) -> list[str]:
    """Run a Spotlight search using ``mdfind`` and return matching paths.

    Args:
        query: The Spotlight query string (supports metadata expressions
               such as ``'kMDItemDisplayName == "*.py"'`` or plain text).

    Returns:
        A list of absolute file paths matching the query.
        Returns an empty list if the platform is not macOS or if mdfind
        is unavailable.

    Raises:
        Nothing – errors are silently swallowed and an empty list is returned.
    """
    if sys.platform != "darwin":
        return []
    try:
        result = subprocess.run(
            ["mdfind", query],
            capture_output=True,
            text=True,
            timeout=30,
        )
        lines = result.stdout.strip().splitlines()
        return [line for line in lines if line]
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return []


def send_to_trash(filepath: str) -> None:
    """Move the given file or directory to the macOS Trash.

    Tries the ``send2trash`` library first. If it is not installed, falls
    back to the ``trash`` CLI utility, and finally to moving the item to
    ``~/.Trash/`` directly via ``mv``.

    Args:
        filepath: Path to the file or directory to trash.

    Raises:
        OSError: If all methods fail to move the item to the Trash.
        FileNotFoundError: If *filepath* does not exist.
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"No such file or directory: '{filepath}'")

    # Preferred: send2trash library (cross-platform, native Trash support)
    try:
        import send2trash  # type: ignore[import]
        send2trash.send2trash(str(path))
        return
    except ImportError:
        pass

    # Fallback: use osascript on macOS to move to Trash
    if sys.platform == "darwin":
        posix_path = path.resolve().as_posix()
        result = subprocess.run(
            [
                "osascript", "-e",
                f'tell application "Finder" to delete POSIX file "{posix_path}"',
            ],
            capture_output=True,
        )
        if result.returncode == 0:
            return

    # Last resort: move to ~/.Trash/
    from ..utils.path_utils import real_home  # noqa: PLC0415
    trash_dir = Path(real_home()) / ".Trash"
    trash_dir.mkdir(exist_ok=True)
    dest = trash_dir / path.name
    # Avoid name collisions
    counter = 1
    while dest.exists():
        dest = trash_dir / f"{path.stem}_{counter}{path.suffix}"
        counter += 1
    path.rename(dest)


def _is_headless_or_testing() -> bool:
    """Return True if running in tests or headless offscreen environment."""
    if "pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST")):
        return True
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return True
    try:
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app and app.platformName() == "offscreen":
            return True
    except Exception:
        pass
    return False


def set_dock_icon_visible(visible: bool) -> None:
    """
    Shows or hides the application's dock icon dynamically.
    Uses ctypes to interface with NSApplication Activation Policy.
    """
    if sys.platform != "darwin" or _is_headless_or_testing():
        return
    try:
        import ctypes
        import ctypes.util
        appkit_path = ctypes.util.find_library('AppKit')
        objc_path = ctypes.util.find_library('objc')
        if not appkit_path or not objc_path:
            return
            
        objc = ctypes.cdll.LoadLibrary(objc_path)
        
        # NSApplication
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        NSApplication = objc.objc_getClass(b'NSApplication')
        
        # sharedApplication
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        sel_sharedApplication = objc.sel_registerName(b'sharedApplication')
        
        app = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p))(NSApplication, sel_sharedApplication)
        
        # setActivationPolicy:
        sel_setActivationPolicy = objc.sel_registerName(b'setActivationPolicy:')
        
        # NSApplicationActivationPolicyRegular = 0, NSApplicationActivationPolicyAccessory = 1
        policy = 0 if visible else 1
        
        msgSend_setPolicy = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long))
        msgSend_setPolicy(app, sel_setActivationPolicy, policy)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("Failed to toggle macOS dock icon: %s", e)


def activate_app() -> None:
    """Activates the macOS application, bringing it to the front and making it the key app."""
    if sys.platform != "darwin" or _is_headless_or_testing():
        return
    try:
        import ctypes
        import ctypes.util
        appkit_path = ctypes.util.find_library('AppKit')
        objc_path = ctypes.util.find_library('objc')
        if not appkit_path or not objc_path:
            return
            
        objc = ctypes.cdll.LoadLibrary(objc_path)
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        NSApplication = objc.objc_getClass(b'NSApplication')
        
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        sel_sharedApplication = objc.sel_registerName(b'sharedApplication')
        app = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p))(NSApplication, sel_sharedApplication)
        
        sel_activate = objc.sel_registerName(b'activateIgnoringOtherApps:')
        msgSend_activate = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool))
        msgSend_activate(app, sel_activate, True)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("Failed to activate macOS app: %s", e)


def relaunch_app() -> None:
    """Relaunch the ATBCmder application and terminate the current process."""
    import subprocess
    from PySide6.QtWidgets import QApplication
    from .macos_drag_grant import get_app_bundle_path

    bundle = get_app_bundle_path()
    if bundle and bundle.exists() and sys.platform == "darwin":
        cmd = f"sleep 0.5; /usr/bin/open -n '{bundle}'"
        subprocess.Popen(["/bin/sh", "-c", cmd])
    else:
        cmd = f"sleep 0.5; exec '{sys.executable}' " + " ".join(f"'{a}'" for a in sys.argv)
        subprocess.Popen(["/bin/sh", "-c", cmd])

    app = QApplication.instance()
    if app:
        app.closeAllWindows()
        app.quit()
    sys.exit(0)
