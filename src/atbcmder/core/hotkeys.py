"""
Hotkey manager - maps key sequences to command names.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
import xml.etree.ElementTree as ET
from xml.dom import minidom

logger = logging.getLogger(__name__)

from PySide6.QtGui import QKeySequence, QKeyEvent
from PySide6.QtCore import Qt, QObject, Signal

from .config import resolve_config_directory


def hotkey_config_path() -> Path:
    return resolve_config_directory() / "atbcmder_hotkeys.xml"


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
            cls._instance._user_overrides = {}
            cls._instance._load()
        return cls._instance

    @classmethod
    def _reset_instance(cls) -> None:
        """Reset singleton instance (useful for testing)."""
        cls._instance = None

    @staticmethod
    def _normalize_key(key: str) -> str:
        """Normalize key sequence, mapping Cmd+ to Ctrl+ for macOS compatibility."""
        if not key:
            return ""
        return (
            key.replace("Cmd+", "Ctrl+")
            .replace("cmd+", "Ctrl+")
            .replace("Option+", "Alt+")
            .replace("option+", "Alt+")
            .replace("Num+", "")
        )


    def _load(self) -> None:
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
        self._user_overrides = {}

        # 1. Load defaults from CommandRegistry
        import atbcmder.core.commands
        from .cmd_registry import get_registry
        reg = get_registry()
        for cmd_id in reg.list_all():
            info = reg.get_info(cmd_id)
            if info.default_shortcuts:
                ctx = info.hotkey_context
                if ctx not in self._bindings:
                    self._bindings[ctx] = {}
                for key in info.default_shortcuts:
                    self._bindings[ctx][self._normalize_key(key)] = cmd_id

        # 2. Apply user overrides from standalone XML
        self.load_user_hotkeys()


    def load_user_hotkeys(self) -> None:
        path = hotkey_config_path()
        if not path.exists():
            return
        try:
            tree = ET.parse(path)
            root = tree.getroot()
            for ctx_node in root.findall("context"):
                ctx_name = ctx_node.attrib.get("name", "Main")
                if ctx_name not in self._bindings:
                    self._bindings[ctx_name] = {}
                for sc_node in ctx_node.findall("shortcut"):
                    key = self._normalize_key(sc_node.attrib.get("key", ""))
                    cmd = sc_node.attrib.get("command", "")
                    if not key:
                        continue
                    if cmd == "":
                        self._bindings[ctx_name].pop(key, None)
                        self._user_overrides.setdefault(ctx_name, {})[key] = ""
                    else:
                        self._bindings[ctx_name][key] = cmd
                        self._user_overrides.setdefault(ctx_name, {})[key] = cmd
        except Exception as e:
            logger.warning("Error loading %s: %s", path, e)

    def save_user_hotkeys(self) -> None:
        path = hotkey_config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        from .version_manager import get_current_version
        root = ET.Element("atbcmder_hotkeys", version="1.0", app_version=get_current_version())
        for ctx, bindings in self._user_overrides.items():
            ctx_elem = ET.SubElement(root, "context", name=ctx)
            for key, cmd in bindings.items():
                ET.SubElement(ctx_elem, "shortcut", key=key, command=cmd)
        
        xml_str = minidom.parseString(ET.tostring(root)).toprettyxml(indent="  ")
        tmp_path = path.with_suffix(f"{path.suffix}.tmp")
        tmp_path.write_text(xml_str, encoding="utf-8")
        os.replace(tmp_path, path)

    def command_for_key(self, key_seq: str, context: str = "Main") -> str | None:
        key_seq = self._normalize_key(key_seq)
        if context in self._bindings:
            return self._bindings[context].get(key_seq)
        return None

    def bind(self, context: str, key_seq: str, command: str) -> None:
        key_seq = self._normalize_key(key_seq)
        if context not in self._bindings:
            self._bindings[context] = {}
        self._bindings[context][key_seq] = command
        self._user_overrides.setdefault(context, {})[key_seq] = command

    def unbind(self, key_seq: str, context: str = "Main") -> None:
        key_seq = self._normalize_key(key_seq)
        if context in self._bindings:
            self._bindings[context].pop(key_seq, None)
            self._user_overrides.setdefault(context, {})[key_seq] = ""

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
            key_seq = self._normalize_key(event)
        else:
            from PySide6.QtCore import QKeyCombination
            # Filter out KeypadModifier because macOS arrow keys and others carry KeypadModifier
            mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            combo = QKeyCombination(mods, Qt.Key(event.key()))
            key_seq = self._normalize_key(QKeySequence(combo).toString())
        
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
