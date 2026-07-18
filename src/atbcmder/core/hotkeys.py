"""
Hotkey manager - maps key sequences to command names.
"""
from __future__ import annotations

from PySide6.QtGui import QKeySequence, QKeyEvent
from PySide6.QtCore import Qt, QObject, Signal

from .config import Config

class HotkeySignals(QObject):
    """Qt signal carrier for HotkeyManager events."""
    hotkeys_changed = Signal()

    _instance: "HotkeySignals | None" = None

    def __new__(cls) -> "HotkeySignals":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if not hasattr(self, "_initialized"):
            super().__init__()
            self._initialized = True


class HotkeyManager:
    """
    Manages application hotkeys grouped by context.
    Contexts: "Main", "FilePanel", "Viewer", "Editor", etc.
    """

    _instance: "HotkeyManager | None" = None

    def __new__(cls) -> "HotkeyManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._bindings = {
                "Main": {},
                "FilePanel": {},
                "Viewer": {},
                "Editor": {},
                "Differ": {},
                "FindFiles": {},
                "MultiRename": {},
            }
            cls._instance._load()
        return cls._instance

    @classmethod
    def _reset_instance(cls) -> None:
        """Reset singleton instance (useful for testing)."""
        cls._instance = None

    def _load(self) -> None:
        try:
            raw = Config().get("hotkeys", default={})
        except TypeError:
            try:
                raw = Config().get("hotkeys", "all", default={})
            except Exception:
                raw = {}
        
        if not raw or not isinstance(raw, dict):
            raw = {}

        # Ensure we start with clean contextual bindings
        self._bindings = {
            "Main": {},
            "FilePanel": {},
            "Viewer": {},
            "Editor": {},
            "Differ": {},
            "FindFiles": {},
            "MultiRename": {},
        }

        # Helper to normalize key sequences, mapping "Cmd+" -> "Ctrl+" to support macOS native Command modifiers
        def normalize_key(key: str) -> str:
            if key.startswith("Cmd+"):
                return "Ctrl+" + key[4:]
            return key

        # 1. Load defaults from CommandRegistry
        from .cmd_registry import get_registry
        reg = get_registry()
        for cmd_id in reg.list_all():
            info = reg.get_info(cmd_id)
            if info.default_shortcuts:
                ctx = info.hotkey_context
                if ctx not in self._bindings:
                    self._bindings[ctx] = {}
                for key in info.default_shortcuts:
                    self._bindings[ctx][normalize_key(key)] = cmd_id

        # 2. Apply user overrides from config
        cleaned_raw = {}
        for ctx_or_key, v in raw.items():
            if isinstance(v, dict):
                ctx = ctx_or_key
                if ctx not in self._bindings:
                    self._bindings[ctx] = {}
                cleaned_raw[ctx] = {}
                for key, cmd_id in v.items():
                    norm_key = normalize_key(key)
                    cleaned_raw[ctx][norm_key] = cmd_id
                    if cmd_id == "":
                        self._bindings[ctx].pop(norm_key, None)
                    else:
                        self._bindings[ctx][norm_key] = cmd_id
            elif isinstance(v, str):
                # Legacy flat key fallback
                norm_key = normalize_key(ctx_or_key)
                if "Main" not in cleaned_raw:
                    cleaned_raw["Main"] = {}
                cleaned_raw["Main"][norm_key] = v
                
                if v == "":
                    self._bindings["Main"].pop(norm_key, None)
                else:
                    self._bindings["Main"][norm_key] = v

        # Update Config's in-memory data to the structured, cleaned user overrides (without saving all defaults)
        Config()._data["hotkeys"] = cleaned_raw

    def command_for_key(self, key_seq: str, context: str = "Main") -> str | None:
        if key_seq.startswith("Cmd+"):
            key_seq = "Ctrl+" + key_seq[4:]
        if context in self._bindings:
            return self._bindings[context].get(key_seq)
        return None

    def bind(self, context: str, key_seq: str, command: str) -> None:
        if key_seq.startswith("Cmd+"):
            key_seq = "Ctrl+" + key_seq[4:]
        if context not in self._bindings:
            self._bindings[context] = {}
        self._bindings[context][key_seq] = command
        Config().set("hotkeys", context, key_seq, command)

    def unbind(self, key_seq: str, context: str = "Main") -> None:
        if key_seq.startswith("Cmd+"):
            key_seq = "Ctrl+" + key_seq[4:]
        if context in self._bindings:
            self._bindings[context].pop(key_seq, None)
            Config().set("hotkeys", context, key_seq, "")

    def all_bindings(self, context: str = "Main") -> dict[str, str]:
        return dict(self._bindings.get(context, {}))

    def keys_for_command(self, command: str, context: str = "Main") -> list[str]:
        return [k for k, v in self._bindings.get(context, {}).items() if v == command]

    def set_keys_for_command(self, context: str, command: str, keys: list[str]) -> None:
        # Find existing keys for this command and unbind them
        old_keys = self.keys_for_command(command, context)
        for old_key in old_keys:
            self.unbind(old_key, context)
            
        # Bind the new keys (order is preserved by insertion)
        for key in keys:
            self.bind(context, key, command)

    def resolve_key(self, context: str, event: QKeyEvent | str) -> str | None:
        if isinstance(event, str):
            key_seq = event
        else:
            key_seq = QKeySequence(event.keyCombination()).toString()
        
        if key_seq.startswith("Cmd+"):
            key_seq = "Ctrl+" + key_seq[4:]
        
        # Check context
        if context in self._bindings:
            cmd = self._bindings[context].get(key_seq)
            if cmd:
                return cmd
        
        # Fallback to Main if not found in context and context is not Main
        if context != "Main" and "Main" in self._bindings:
            cmd = self._bindings["Main"].get(key_seq)
            if cmd:
                return cmd
                
        return None

    def resolve_event_to_command(self, event, context: str = "Main") -> str | None:
        """Resolve a QKeyEvent to a command name."""
        return self.resolve_key(context, event)
