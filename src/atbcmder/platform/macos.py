"""
macOS-specific integrations for ATBCmder.

Provides helper functions for:
- QuickLook preview (qlmanage -p)
- Spotlight search (mdfind)
- Trash operations (send2trash or subprocess fallback)
"""
from __future__ import annotations

import errno
import logging
import os
import shlex
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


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


def _escape_mdfind_value(value: str) -> str:
    """Escape backslashes and double quotes for Spotlight predicate literals."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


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
            p_queries = [f'kMDItemDisplayName == "{_escape_mdfind_value(p)}"c' for p in patterns]
            parts.append("(" + " || ".join(p_queries) + ")")
            
    # Content text
    if content_text:
        # 'c' means case-insensitive
        parts.append(f'kMDItemTextContent == "*{_escape_mdfind_value(content_text)}*"c')
        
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
    """Move the given file, directory or symlink to the macOS Trash.

    Tries the ``send2trash`` library first. If it is not installed, falls
    back to Finder via ``osascript``, and finally to renaming the item into
    ``~/.Trash/`` when that directory is on the same volume.

    Symlinks are never followed: the link itself is trashed, its target is
    left untouched, and dangling links are accepted.

    Args:
        filepath: Path to the file, directory or symlink to trash.

    Raises:
        FileNotFoundError: If *filepath* does not exist.
        OSError: If all methods fail. ``errno`` is ``EXDEV`` when the item is
            on a different volume than ``~/.Trash`` and ``ENOTSUP`` when no
            fallback exists on this platform.
    """
    # Path() drops a trailing slash, which would otherwise follow a symlink.
    filepath = str(Path(filepath))
    if not os.path.lexists(filepath):
        raise FileNotFoundError(f"No such file or directory: '{filepath}'")

    # Preferred: send2trash library (cross-platform, native Trash support)
    try:
        import send2trash  # type: ignore[import]
        send2trash.send2trash(filepath)
        return
    except ImportError:
        pass

    if sys.platform != "darwin":
        raise OSError(errno.ENOTSUP, os.strerror(errno.ENOTSUP), filepath)

    # Normalise the parent directory only, so a symlink leaf is not followed.
    abs_path = os.path.abspath(filepath)
    target = os.path.join(
        os.path.realpath(os.path.dirname(abs_path)), os.path.basename(abs_path)
    )

    # Fallback: Finder via osascript.  The path is passed as an argument, never
    # interpolated into the script source.
    try:
        result = subprocess.run(
            [
                "/usr/bin/osascript",
                "-e", "on run argv",
                "-e", "set f to POSIX file (item 1 of argv)",
                "-e", 'tell application "Finder" to delete f',
                "-e", "end run",
                target,
            ],
            capture_output=True,
            timeout=30,
        )
        if result.returncode == 0:
            return
    except (OSError, subprocess.TimeoutExpired):
        pass  # Finder unavailable or unresponsive: try the rename fallback.

    # Last resort: rename into ~/.Trash/, which only works on the same volume.
    from ..utils.path_utils import real_home
    trash_dir = Path(real_home()) / ".Trash"
    trash_dir.mkdir(exist_ok=True)
    if os.lstat(target).st_dev != os.stat(trash_dir).st_dev:
        raise OSError(errno.EXDEV, os.strerror(errno.EXDEV), filepath)
    path = Path(target)
    dest = trash_dir / path.name
    # Avoid name collisions
    counter = 1
    while os.path.lexists(dest):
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
    except Exception as exc:
        logger.debug("QGuiApplication platform check skipped: %s", exc)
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


def _enable_transparent_titlebar_hit_test(ns_window: object) -> None:
    """Keep NSTitlebarContainerView receiving double-clicks when transparent."""
    try:
        import AppKit

        close_btn = ns_window.standardWindowButton_(AppKit.NSWindowCloseButton)  # type: ignore[attr-defined]
        titlebar_view = close_btn.superview() if close_btn is not None else None
        titlebar_container = titlebar_view.superview() if titlebar_view is not None else None
        if (
            titlebar_container is not None
            and titlebar_container.respondsToSelector_("setHitTestsWhenTransparent:")
        ):
            titlebar_container.setHitTestsWhenTransparent_(True)
    except Exception as exc:
        logger.debug("Failed to enable transparent titlebar hit-testing: %s", exc)


def perform_macos_titlebar_double_click(window: object) -> bool:
    """Perform the user's configured macOS titlebar double-click action on *window*.

    Respects ``AppleActionOnDoubleClick`` (``None``, ``Minimize``, or default
    ``Maximize`` / zoom). Returns ``True`` when an action was dispatched.
    """
    if sys.platform != "darwin" or _is_headless_or_testing():
        return False
    try:
        import AppKit
        import objc

        win_id = int(window.winId())  # type: ignore[attr-defined]
        if not win_id:
            return False
        ns_view = objc.objc_object(c_void_p=win_id)
        ns_window = ns_view.window() if ns_view is not None else None
        if ns_window is None:
            return False

        action = AppKit.NSUserDefaults.standardUserDefaults().stringForKey_(
            "AppleActionOnDoubleClick"
        )
        if action == "None":
            return False
        if action == "Minimize":
            ns_window.miniaturize_(None)
            return True
        ns_window.zoom_(None)
        return True
    except Exception as exc:
        logger.debug("macOS titlebar double-click unavailable: %s", exc)
        return False


def apply_macos_titlebar_style(
    window: object,
    *,
    unified: bool,
    background_hex: str | None = None,
) -> bool:
    """Blend the macOS title bar with the main toolbar for a Finder-style header.

    Removes the system hairline separator between the title bar and toolbar and
    tints the NSWindow background to match ``background_hex`` while keeping the
    native title text and folder proxy icon intact. Safely returns ``False`` on
    non-macOS platforms, headless/test runs, or when PyObjC is unavailable.
    """
    if sys.platform != "darwin" or _is_headless_or_testing():
        return False
    try:
        import AppKit
        import objc

        win_id = int(window.winId())  # type: ignore[attr-defined]
        if not win_id:
            return False
        ns_view = objc.objc_object(c_void_p=win_id)
        ns_window = ns_view.window() if ns_view is not None else None
        if ns_window is None:
            return False

        if ns_window.respondsToSelector_("setTitlebarSeparatorStyle:"):
            # NSTitlebarSeparatorStyleNone = 1, NSTitlebarSeparatorStyleAutomatic = 0
            ns_window.setTitlebarSeparatorStyle_(1 if unified else 0)

        if ns_window.respondsToSelector_("setBackgroundColor:"):
            if unified and background_hex and len(background_hex) == 7 and background_hex.startswith("#"):
                r = int(background_hex[1:3], 16) / 255.0
                g = int(background_hex[3:5], 16) / 255.0
                b = int(background_hex[5:7], 16) / 255.0
                color = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, 1.0)
                ns_window.setBackgroundColor_(color)
                if ns_window.respondsToSelector_("setTitlebarAppearsTransparent:"):
                    ns_window.setTitlebarAppearsTransparent_(True)
                _enable_transparent_titlebar_hit_test(ns_window)
            elif not unified:
                if ns_window.respondsToSelector_("setTitlebarAppearsTransparent:"):
                    ns_window.setTitlebarAppearsTransparent_(False)
                ns_window.setBackgroundColor_(AppKit.NSColor.windowBackgroundColor())
        return True
    except Exception as exc:
        logger.debug("macOS titlebar style unavailable: %s", exc)
        return False


def _centered_title_view_class() -> type:
    """Return a cached click-through NSStackView subclass for centered titles."""
    cached = getattr(_centered_title_view_class, "_cls", None)
    if cached is not None:
        return cached

    import AppKit
    import objc

    try:
        cls = objc.lookUpClass("ATBCenteredTitleView")
    except objc.nosuchclass_error:
        class ATBCenteredTitleView(AppKit.NSStackView):  # type: ignore[misc]
            def hitTest_(self, point: object) -> None:
                return None

        cls = ATBCenteredTitleView

    _centered_title_view_class._cls = cls  # type: ignore[attr-defined]
    return cls


def sync_macos_centered_title(
    window: object,
    *,
    title: str,
    file_path: str = "",
    active: bool = True,
) -> bool:
    """Display a centered title and folder icon inside the macOS window titlebar.

    Under macOS 26+ SDK builds AppKit defaults standard ``NSWindow`` titles to
    leading alignment next to the traffic lights. Hiding the native title text
    and proxy icon while keeping ``windowTitle()`` and ``windowFilePath()``
    intact lets an Auto Layout–centered, click-through ``NSStackView`` keep the
    folder icon and title centered across macOS versions without private APIs.
    """
    if sys.platform != "darwin" or _is_headless_or_testing():
        return False
    try:
        import AppKit
        import objc

        with objc.autorelease_pool():
            win_id = int(window.winId())  # type: ignore[attr-defined]
            if not win_id:
                return False
            ns_view = objc.objc_object(c_void_p=win_id)
            ns_window = ns_view.window() if ns_view is not None else None
            if ns_window is None:
                return False

            if ns_window.respondsToSelector_("setTitleVisibility:"):
                ns_window.setTitleVisibility_(AppKit.NSWindowTitleHidden)

            doc_btn = ns_window.standardWindowButton_(AppKit.NSWindowDocumentIconButton)
            if doc_btn is not None:
                doc_btn.setHidden_(True)

            close_btn = ns_window.standardWindowButton_(AppKit.NSWindowCloseButton)
            titlebar_view = close_btn.superview() if close_btn is not None else None
            if titlebar_view is None:
                return False
            _enable_transparent_titlebar_hit_test(ns_window)

            state = getattr(window, "_macos_centered_title_state", None)
            if (
                state is None
                or state.get("titlebar_view") is not titlebar_view
                or state["stack"].superview() is not titlebar_view
            ):
                if state is not None:
                    try:
                        state["stack"].removeFromSuperview()
                    except Exception as exc:
                        logger.debug("Failed to detach old centered title view: %s", exc)

                stack = _centered_title_view_class().alloc().initWithFrame_(AppKit.NSZeroRect)
                stack.setOrientation_(AppKit.NSUserInterfaceLayoutOrientationHorizontal)
                stack.setAlignment_(AppKit.NSLayoutAttributeCenterY)
                stack.setSpacing_(4.0)
                stack.setDetachesHiddenViews_(True)
                stack.setTranslatesAutoresizingMaskIntoConstraints_(False)

                icon_view = AppKit.NSImageView.alloc().initWithFrame_(AppKit.NSZeroRect)
                icon_view.setTranslatesAutoresizingMaskIntoConstraints_(False)
                if icon_view.respondsToSelector_("setAccessibilityElement:"):
                    icon_view.setAccessibilityElement_(False)
                icon_view.widthAnchor().constraintEqualToConstant_(16.0).setActive_(True)
                icon_view.heightAnchor().constraintEqualToConstant_(16.0).setActive_(True)
                icon_view.setHidden_(True)

                label = AppKit.NSTextField.labelWithString_(title)
                label.setFont_(AppKit.NSFont.titleBarFontOfSize_(0))
                label.setLineBreakMode_(AppKit.NSLineBreakByTruncatingMiddle)
                label.setTranslatesAutoresizingMaskIntoConstraints_(False)
                label.setContentCompressionResistancePriority_forOrientation_(
                    750.0,
                    AppKit.NSLayoutConstraintOrientationHorizontal,
                )

                stack.addArrangedSubview_(icon_view)
                stack.addArrangedSubview_(label)
                titlebar_view.addSubview_(stack)

                center_x = stack.centerXAnchor().constraintEqualToAnchor_(
                    titlebar_view.centerXAnchor()
                )
                center_x.setPriority_(500.0)
                zoom_btn = ns_window.standardWindowButton_(AppKit.NSWindowZoomButton)
                if zoom_btn is not None and zoom_btn.superview() is titlebar_view:
                    leading = stack.leadingAnchor().constraintGreaterThanOrEqualToAnchor_constant_(
                        zoom_btn.trailingAnchor(),
                        12.0,
                    )
                else:
                    leading = stack.leadingAnchor().constraintGreaterThanOrEqualToAnchor_constant_(
                        titlebar_view.leadingAnchor(),
                        76.0,
                    )
                trailing = stack.trailingAnchor().constraintLessThanOrEqualToAnchor_constant_(
                    titlebar_view.trailingAnchor(),
                    -12.0,
                )
                AppKit.NSLayoutConstraint.activateConstraints_([
                    center_x,
                    stack.centerYAnchor().constraintEqualToAnchor_(titlebar_view.centerYAnchor()),
                    leading,
                    trailing,
                ])

                state = {
                    "titlebar_view": titlebar_view,
                    "stack": stack,
                    "icon_view": icon_view,
                    "label": label,
                    "title": None,
                    "file_path": None,
                    "active": None,
                }
                window._macos_centered_title_state = state  # type: ignore[attr-defined]

            if state["title"] != title:
                state["label"].setStringValue_(title)
                state["title"] = title

            if state["file_path"] != file_path:
                if file_path and os.path.exists(file_path):
                    icon = AppKit.NSWorkspace.sharedWorkspace().iconForFile_(file_path)
                    if icon is not None:
                        icon.setSize_(AppKit.NSMakeSize(16.0, 16.0))
                        state["icon_view"].setImage_(icon)
                        state["icon_view"].setHidden_(False)
                    else:
                        state["icon_view"].setImage_(None)
                        state["icon_view"].setHidden_(True)
                else:
                    state["icon_view"].setImage_(None)
                    state["icon_view"].setHidden_(True)
                state["file_path"] = file_path

            if state["active"] != active:
                color = (
                    AppKit.NSColor.windowFrameTextColor()
                    if active
                    else AppKit.NSColor.secondaryLabelColor()
                )
                state["label"].setTextColor_(color)
                state["icon_view"].setAlphaValue_(1.0 if active else 0.5)
                state["active"] = active

            return True
    except Exception as exc:
        logger.debug("macOS centered title unavailable: %s", exc)
        return False


def relaunch_app() -> None:
    """Relaunch the ATBCmder application and terminate the current process."""
    import subprocess
    from PySide6.QtWidgets import QApplication
    from .macos_drag_grant import get_app_bundle_path

    bundle = get_app_bundle_path()
    if bundle and bundle.exists() and sys.platform == "darwin":
        cmd = f"sleep 0.5; /usr/bin/open -n {shlex.quote(str(bundle))}"
        subprocess.Popen(["/bin/sh", "-c", cmd])
    else:
        args_str = " ".join(shlex.quote(a) for a in sys.argv)
        cmd = f"sleep 0.5; exec {shlex.quote(sys.executable)}" + (f" {args_str}" if args_str else "")
        subprocess.Popen(["/bin/sh", "-c", cmd])

    app = QApplication.instance()
    if app:
        app.closeAllWindows()
        app.quit()
    sys.exit(0)
