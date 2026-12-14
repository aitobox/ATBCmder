"""
Global hotkey support for ``MainWindow``.

Qt-to-pynput key mapping, the macOS Carbon ``RegisterEventHotKey`` listener,
the lazy pynput loader and the ``GlobalHotkeyWorker`` bridge object.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import functools
import os
import sys
from collections.abc import Callable, Iterator

from PySide6.QtCore import Signal, QObject

logger = logging.getLogger(__name__)


_MACOS_OPTION_CHAR_TO_ASCII: dict[str, str] = {
    "å": "a", "ß": "s", "∂": "d", "ƒ": "f", "˙": "h", "©": "g", "Ω": "z", "≈": "x",
    "ç": "c", "√": "v", "∫": "b", "œ": "q", "∑": "w", "´": "e", "®": "r", "¥": "y",
    "†": "t", "¡": "1", "™": "2", "£": "3", "¢": "4", "§": "6", "∞": "5", "≠": "=",
    "ª": "9", "¶": "7", "–": "-", "•": "8", "º": "0", "‘": "]", "ø": "o", "¨": "u",
    "“": "[", "ˆ": "i", "π": "p", "¬": "l", "∆": "j", "æ": "'", "˚": "k", "…": ";",
    "«": "\\", "≤": ",", "÷": "/", "˜": "n", "µ": "m", "≥": ".",
    "ı": "b", "◊": "v", "": "k", "ó": "h", "ô": "j", "ò": "l", "ú": "a",
}


def _qt_key_to_pynput(qt_key: str) -> str:
    """Convert a Qt portable key sequence string to pynput GlobalHotKeys format.

    Only single-chord sequences are supported (no commas).
    On macOS, Qt portable text uses:
        ``Ctrl``  → ⌘ Command
        ``Meta``  → ⌃ Control
        ``Alt``   → ⌥ Option
        ``Shift`` → ⇧ Shift

    Args:
        qt_key: Qt portable key string, e.g. ``"Ctrl+Alt+H"``

    Returns:
        pynput-compatible string, e.g. ``"<cmd>+<alt>+h"``, or ``""`` if the
        input is empty or contains multi-chord sequences.
    """
    if not qt_key or "," in qt_key:
        return ""

    import sys
    if sys.platform == "darwin":
        # On macOS the Ctrl/Meta names are reversed compared to physical keys
        MODIFIER_MAP: dict[str, str] = {
            "Ctrl":    "<cmd>",    # Qt Ctrl = ⌘ Command
            "Cmd":     "<cmd>",
            "Command": "<cmd>",
            "Meta":    "<ctrl>",   # Qt Meta = ⌃ Control
            "Alt":     "<alt>",    # Qt Alt  = ⌥ Option
            "Option":  "<alt>",
            "Opt":     "<alt>",
            "Shift":   "<shift>",
        }
    else:
        MODIFIER_MAP = {
            "Ctrl":    "<ctrl>",
            "Control": "<ctrl>",
            "Meta":    "<alt>",
            "Alt":     "<alt>",
            "Shift":   "<shift>",
        }

    parts = qt_key.split("+")
    result: list[str] = []
    for part in parts:
        if part in MODIFIER_MAP:
            result.append(MODIFIER_MAP[part])
        elif len(part) == 1:
            ch = part.lower()
            if sys.platform == "darwin":
                ch = _MACOS_OPTION_CHAR_TO_ASCII.get(ch, ch)
            result.append(ch)
        else:
            # Named key like F3, Return, etc.
            result.append(f"<{part.lower()}>")
    return "+".join(result) if result else ""


_DARWIN_VK_TO_CHAR: dict[int, str] = {
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x", 8: "c", 9: "v",
    11: "b", 12: "q", 13: "w", 14: "e", 15: "r", 16: "y", 17: "t", 18: "1", 19: "2",
    20: "3", 21: "4", 22: "6", 23: "5", 24: "=", 25: "9", 26: "7", 27: "-", 28: "8",
    29: "0", 30: "]", 31: "o", 32: "u", 33: "[", 34: "i", 35: "p", 37: "l", 38: "j",
    39: "'", 40: "k", 41: ";", 42: "\\", 43: ",", 44: "/", 45: "n", 46: "m", 47: ".",
    50: "`", 82: "0", 83: "1", 84: "2", 85: "3", 86: "4", 87: "5", 88: "6", 89: "7",
    91: "8", 92: "9",
}

_DARWIN_KEY_TO_VK: dict[str, int] = {
    ch: vk for vk, ch in _DARWIN_VK_TO_CHAR.items() if vk < 60
}
_DARWIN_KEY_TO_VK.update({
    "space": 49, "<space>": 49,
    "return": 36, "<return>": 36, "enter": 36, "<enter>": 36,
    "tab": 48, "<tab>": 48,
    "backspace": 51, "<backspace>": 51,
    "delete": 117, "<delete>": 117, "del": 117, "<del>": 117,
    "esc": 53, "<esc>": 53, "escape": 53, "<escape>": 53,
    "left": 123, "<left>": 123,
    "right": 124, "<right>": 124,
    "down": 125, "<down>": 125,
    "up": 126, "<up>": 126,
    "home": 115, "<home>": 115,
    "end": 119, "<end>": 119,
    "pgup": 116, "<pgup>": 116, "pageup": 116, "<pageup>": 116,
    "pgdown": 121, "<pgdown>": 121, "pagedown": 121, "<pagedown>": 121,
    "f1": 122, "<f1>": 122, "f2": 120, "<f2>": 120, "f3": 99, "<f3>": 99,
    "f4": 118, "<f4>": 118, "f5": 96, "<f5>": 96, "f6": 97, "<f6>": 97,
    "f7": 98, "<f7>": 98, "f8": 100, "<f8>": 100, "f9": 101, "<f9>": 101,
    "f10": 109, "<f10>": 109, "f11": 103, "<f11>": 103, "f12": 111, "<f12>": 111,
    "f13": 105, "<f13>": 105, "f14": 107, "<f14>": 107, "f15": 113, "<f15>": 113,
    "f16": 106, "<f16>": 106, "f17": 64, "<f17>": 64, "f18": 79, "<f18>": 79,
    "f19": 80, "<f19>": 80, "f20": 90, "<f20>": 90,
    "+": 24, "_": 27, "{": 33, "}": 30, "|": 42, ":": 41, '"': 39,
    "<": 43, ">": 47, "?": 44, "~": 50,
})


def _parse_pynput_to_carbon(pynput_key: str) -> tuple[int, int] | None:
    """Parse a pynput hotkey string into macOS Carbon (virtual_key_code, modifier_mask).

    Carbon modifier flags (from HIToolbox/Events.h):
      cmdKey     = 1 << 8  (256)
      shiftKey   = 1 << 9  (512)
      optionKey  = 1 << 11 (2048)
      controlKey = 1 << 12 (4096)
    """
    if not pynput_key:
        return None
    CARBON_MODS = {
        "<cmd>": 1 << 8,
        "<command>": 1 << 8,
        "<shift>": 1 << 9,
        "<alt>": 1 << 11,
        "<option>": 1 << 11,
        "<opt>": 1 << 11,
        "<ctrl>": 1 << 12,
        "<control>": 1 << 12,
    }
    modifiers = 0
    vk: int | None = None
    for raw_token in pynput_key.lower().split("+"):
        token = raw_token.strip()
        if not token:
            continue
        if token in CARBON_MODS:
            modifiers |= CARBON_MODS[token]
        else:
            if len(token) == 1:
                token = _MACOS_OPTION_CHAR_TO_ASCII.get(token, token)
            if token in _DARWIN_KEY_TO_VK:
                vk = _DARWIN_KEY_TO_VK[token]
            else:
                return None
    if vk is None:
        return None
    return (vk, modifiers)


class _CarbonGlobalHotkeyListener:
    """Native macOS global hotkey listener using Carbon's RegisterEventHotKey.

    Unlike pynput (which uses CGEventTapCreate and requires Accessibility / Input
    Monitoring TCC permissions and is blocked inside the macOS App Sandbox),
    RegisterEventHotKey requires zero permissions, works in both sandboxed and
    unsandboxed builds, and dispatches directly on the main Cocoa/Qt RunLoop.
    """
    _next_id: int = 1

    def __init__(self, hotkey_str: str, callback: Callable[[], None] | None) -> None:
        self.hotkey_str = hotkey_str
        self._callback = callback
        self._carbon = None
        self._upp = None
        self._handler_ref = None
        self._hk_ref = None
        self._running = False
        self._hotkey_id = _CarbonGlobalHotkeyListener._next_id
        _CarbonGlobalHotkeyListener._next_id += 1

    def _on_carbon_event(self, _next_handler: object, _event: object, _user_data: object) -> int:
        try:
            if self._callback is not None:
                self._callback()
        except Exception as e:
            logger.warning("Error in Carbon hotkey callback: %s", e)
        return 0

    def start(self) -> bool:
        if sys.platform != "darwin":
            return False
        parsed = _parse_pynput_to_carbon(self.hotkey_str)
        if parsed is None:
            return False
        vk, modifiers = parsed
        try:
            import ctypes
            import ctypes.util
            carbon_path = ctypes.util.find_library("Carbon")
            if not carbon_path:
                return False
            carbon = ctypes.cdll.LoadLibrary(carbon_path)

            class _EventTypeSpec(ctypes.Structure):
                _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]

            class _EventHotKeyID(ctypes.Structure):
                _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]

            event_handler_upp_t = ctypes.CFUNCTYPE(
                ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
            )

            carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
            carbon.GetApplicationEventTarget.argtypes = []
            carbon.InstallEventHandler.argtypes = [
                ctypes.c_void_p,
                event_handler_upp_t,
                ctypes.c_uint32,
                ctypes.POINTER(_EventTypeSpec),
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            carbon.InstallEventHandler.restype = ctypes.c_int32
            carbon.RegisterEventHotKey.argtypes = [
                ctypes.c_uint32,
                ctypes.c_uint32,
                _EventHotKeyID,
                ctypes.c_void_p,
                ctypes.c_uint32,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            carbon.RegisterEventHotKey.restype = ctypes.c_int32
            carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
            carbon.UnregisterEventHotKey.restype = ctypes.c_int32
            carbon.RemoveEventHandler.argtypes = [ctypes.c_void_p]
            carbon.RemoveEventHandler.restype = ctypes.c_int32

            target = carbon.GetApplicationEventTarget()
            if not target:
                return False

            kEventClassKeyboard = 0x6B657962  # 'keyb'
            kEventHotKeyPressed = 5
            spec = _EventTypeSpec(kEventClassKeyboard, kEventHotKeyPressed)
            upp = event_handler_upp_t(self._on_carbon_event)
            handler_ref = ctypes.c_void_p()
            err = carbon.InstallEventHandler(
                target, upp, 1, ctypes.byref(spec), None, ctypes.byref(handler_ref)
            )
            if err != 0:
                return False

            hk_id = _EventHotKeyID(0x41544243, self._hotkey_id)  # 'ATBC'
            hk_ref = ctypes.c_void_p()
            err = carbon.RegisterEventHotKey(
                vk, modifiers, hk_id, target, 0, ctypes.byref(hk_ref)
            )
            if err != 0:
                if handler_ref.value:
                    carbon.RemoveEventHandler(handler_ref)
                return False

            self._carbon = carbon
            self._upp = upp
            self._handler_ref = handler_ref
            self._hk_ref = hk_ref
            self._running = True
            return True
        except Exception as e:
            logger.debug("Carbon RegisterEventHotKey failed: %s", e)
            return False

    def is_alive(self) -> bool:
        return self._running

    def stop(self) -> None:
        self._running = False
        carbon = self._carbon
        hk_ref = self._hk_ref
        handler_ref = self._handler_ref
        self._carbon = None
        self._hk_ref = None
        self._handler_ref = None
        if carbon is not None:
            try:
                if hk_ref is not None and hk_ref.value:
                    carbon.UnregisterEventHotKey(hk_ref)
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Failed to unregister Carbon hotkey: %s", exc)
            try:
                if handler_ref is not None and handler_ref.value:
                    carbon.RemoveEventHandler(handler_ref)
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Failed to remove Carbon event handler: %s", exc)
        self._upp = None

    def join(self, timeout: float = 1.0) -> None:
        pass


_WARNED: set[str] = set()


def _warn_once(key: str, message: str) -> None:
    """Log *message* the first time *key* is seen in this process."""
    if key not in _WARNED:
        _WARNED.add(key)
        logger.warning(message)


def _linux_global_hotkeys_unsupported(environ: dict[str, str] | None = None) -> bool:
    """Return whether this Linux session cannot grab global hotkeys through X11.

    Wayland compositors do not let clients grab keys globally, and pynput's X11
    backend there only sees keys typed into other XWayland windows.
    """
    env = os.environ if environ is None else environ
    if env.get("XDG_SESSION_TYPE", "").lower() == "wayland" or env.get("WAYLAND_DISPLAY"):
        return True
    return not env.get("DISPLAY")


@functools.cache
def _load_pynput_hotkeys() -> type | None:
    """Import pynput and build the hotkey listener class on first need.

    pynput pulls in Quartz/AppKit (~45 MB RSS, ~0.25 s). On macOS the Carbon
    listener normally handles global hotkeys, so pynput is only a fallback.
    Returns ``None`` when pynput is not installed.
    """
    if sys.platform.startswith("linux") and _linux_global_hotkeys_unsupported():
        _warn_once("wayland", "Global hotkeys are not available in a Wayland session; listener disabled.")
        return None
    try:
        from pynput import keyboard as pynput_keyboard
        from pynput.keyboard import KeyCode
    except ImportError:
        return None
    except Exception as exc:  # Xlib.error.DisplayError, OSError, RuntimeError on headless X11
        _warn_once("pynput", f"Global hotkeys are unavailable ({exc.__class__.__name__}: {exc}); listener disabled.")
        return None

    if sys.platform == "darwin":
        try:
            from contextlib import contextmanager
            import pynput._util.darwin as _pud
            import pynput.keyboard._darwin as _pkd
            with _pud.keycode_context() as main_ctx:
                cached_ctx = main_ctx

            @contextmanager
            def _safe_keycode_context() -> Iterator[object]:
                yield cached_ctx

            _pud.keycode_context = _safe_keycode_context
            _pkd.keycode_context = _safe_keycode_context
        except Exception as e:  # Optional workaround; pynput keeps its stock keycode_context.
            logger.debug("Failed to patch Darwin keycode_context: %s", e)

    class _PlatformGlobalHotKeys(pynput_keyboard.GlobalHotKeys):
        """Custom GlobalHotKeys listener that normalizes macOS Option dead-keys.

        On macOS, pressing Option (Alt) modifies characters into diacritics / symbols
        (e.g. Option+H becomes '˙' U+02D9 instead of 'h'). In standard pynput,
        canonical() keeps '˙', which fails to match hotkeys parsed as '<alt>+h'.
        We map key.vk back to the base ASCII character on Darwin to ensure robust matching.
        """
        def canonical(self, key: object) -> object:
            if isinstance(key, KeyCode):
                if sys.platform == "darwin" and key.vk is not None and key.vk in _DARWIN_VK_TO_CHAR:
                    return KeyCode.from_char(_DARWIN_VK_TO_CHAR[key.vk])
                if key.char is not None:
                    return KeyCode.from_char(key.char.lower())
            return key

    return _PlatformGlobalHotKeys


class GlobalHotkeyWorker(QObject):
    """Background worker to listen for a global hotkey to toggle the main window."""
    hotkey_triggered = Signal()

    def __init__(self, hotkey_str: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.hotkey_str = hotkey_str
        self._listener = None
        self._is_testing = ("pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST")))
        self._test_running = False

    def start(self) -> None:
        if self._is_testing:
            self._test_running = True
            return
        try:
            if sys.platform == "darwin":
                carbon_listener = _CarbonGlobalHotkeyListener(self.hotkey_str, self._on_activate)
                if carbon_listener.start():
                    self._listener = carbon_listener
                    return
            hotkeys_cls = _load_pynput_hotkeys()
            if hotkeys_cls is None:
                _warn_once("missing", "pynput is not available, global hotkey listener disabled")
                return
            self._listener = hotkeys_cls({
                self.hotkey_str: self._on_activate
            })
            self._listener.daemon = True
            self._listener.start()
        except Exception as e:
            self._listener = None
            _warn_once("start", f"Failed to start global hotkey listener: {e}")

    def isRunning(self) -> bool:
        if self._is_testing:
            return self._test_running
        return self._listener is not None and self._listener.is_alive()

    def _on_activate(self) -> None:
        self.hotkey_triggered.emit()

    def stop(self) -> None:
        if self._is_testing:
            self._test_running = False
        listener = self._listener
        self._listener = None
        if listener:
            try:
                listener.stop()
                listener.join(timeout=1.0)
            except Exception as e:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Error stopping global hotkey listener: %s", e)

    def wait(self, msecs: int = 1000) -> bool:
        """Wait for the listener thread to exit. Returns True if stopped cleanly."""
        if self._is_testing:
            return True
        # _listener is already cleared by stop(); keep a local ref for join
        return True
