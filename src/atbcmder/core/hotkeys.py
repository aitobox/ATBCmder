"""
Hotkey manager - maps key sequences to command names.
"""
from __future__ import annotations

from PySide6.QtGui import QKeySequence, QKeyEvent
from PySide6.QtCore import Qt

from .config import Config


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
            from .config import _DEFAULTS
            raw = _DEFAULTS.get("hotkeys", {})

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

        # Merge defaults from config to ensure no missing keys
        from .config import _DEFAULTS
        default_hotkeys = _DEFAULTS.get("hotkeys", {})
        
        # Start with defaults
        for ctx, keys in default_hotkeys.items():
            if isinstance(keys, dict):
                self._bindings[ctx] = {normalize_key(k): v for k, v in keys.items()}
        
        # Override with user config
        for k, v in raw.items():
            if isinstance(v, dict):
                if k not in self._bindings:
                    self._bindings[k] = {}
                for subk, subv in v.items():
                    self._bindings[k][normalize_key(subk)] = subv
            elif isinstance(v, str):
                # If it's a flat key, put it in the right context based on defaults, or Main
                k_norm = normalize_key(k)
                found_ctx = "Main"
                for ctx, keys in default_hotkeys.items():
                    if isinstance(keys, dict):
                        norm_keys = [normalize_key(dk) for dk in keys]
                        if k_norm in norm_keys:
                            found_ctx = ctx
                            break
                self._bindings[found_ctx][k_norm] = v

        # Update Config's in-memory data so it doesn't preserve mixed types
        Config()._data["hotkeys"] = self._bindings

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
            raw = Config().get("hotkeys", default={})
            if context in raw and key_seq in raw[context]:
                del raw[context][key_seq]
                Config().set("hotkeys", context, raw[context])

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
