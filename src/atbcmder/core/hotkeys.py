"""
Hotkey manager - maps key sequences to command names.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

import defusedxml.ElementTree as defused_ET

logger = logging.getLogger(__name__)

from PySide6.QtGui import QKeySequence, QKeyEvent
from PySide6.QtCore import Qt, QObject, Signal

from .config import resolve_config_directory, to_xml_bytes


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


# On macOS "Meta" is the physical Control key, so Meta+* defaults mirror the
# Double Commander Ctrl bindings next to the Cmd ("Ctrl") ones. On Linux "Meta"
# is the Super key, which desktops reserve for the window manager.
_LINUX_REBIND: dict[str, tuple[str, str]] = {
    # command: (key to free, key to use instead)
    "cm_Exit": ("Ctrl+Q", "Ctrl+Shift+Q"),
}
_LINUX_PROMOTE_META = ("cm_QuickView", "cm_CompareFiles")


def apply_linux_default_overrides(defaults: dict[str, dict[str, str]]) -> None:
    """Adjust built-in *defaults* in place for Linux desktops.

    Drops every ``Meta+*`` binding, moves Quit from ``Ctrl+Q`` to ``Ctrl+Shift+Q``
    and gives ``Ctrl+Q`` to Quick View, matching Double Commander on Linux.
    """
    for bindings in defaults.values():
        meta_keys = [key for key in bindings if key.startswith("Meta+")]
        for key in meta_keys:
            cmd_id = bindings.pop(key)
            replacement = "Ctrl+" + key[len("Meta+"):]
            if cmd_id in _LINUX_PROMOTE_META:
                owner = bindings.get(replacement)
                if owner in _LINUX_REBIND and _LINUX_REBIND[owner][0] == replacement:
                    bindings.setdefault(_LINUX_REBIND[owner][1], owner)
                    owner = None
                if owner is None:
                    bindings[replacement] = cmd_id
        for cmd_id, (old_key, new_key) in _LINUX_REBIND.items():
            if bindings.get(old_key) == cmd_id:
                del bindings[old_key]
                bindings.setdefault(new_key, cmd_id)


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
            cls._instance._save_blocked = False
            cls._instance._load()
        return cls._instance

    @classmethod
    def _reset_instance(cls) -> None:
        """Reset singleton instance (useful for testing)."""
        cls._instance = None

    @staticmethod
    def _normalize_key(key: str) -> str:
        """Normalize key sequence, mapping Cmd+ to Ctrl+ for macOS compatibility and Num keypad keys."""
        if not key:
            return ""
        import re
        k = (
            key.replace("Cmd+", "Ctrl+")
            .replace("cmd+", "Ctrl+")
            .replace("Option+", "Alt+")
            .replace("option+", "Alt+")
        )
        # Strip Num+ prefix when followed by an arrow/letter key name (e.g. Num+Up -> Up)
        k = re.sub(r"Num\+(?=[A-Za-z])", "", k)
        return (
            k.replace("Num+", "+")
            .replace("Num-", "-")
            .replace("Num*", "*")
            .replace("Num/", "/")
        )


    @classmethod
    def get_default_bindings(cls) -> dict[str, dict[str, str]]:
        """Return the built-in default bindings from CommandRegistry grouped by context."""
        import atbcmder.core.commands  # noqa: F401 - registers built-in commands
        from .cmd_registry import get_registry
        reg = get_registry()
        defaults: dict[str, dict[str, str]] = {}
        for cmd_id in reg.list_all():
            info = reg.get_info(cmd_id)
            if info and info.default_shortcuts:
                ctx = info.hotkey_context
                if ctx not in defaults:
                    defaults[ctx] = {}
                for key in info.default_shortcuts:
                    norm_key = cls._normalize_key(key)
                    if norm_key:
                        defaults[ctx][norm_key] = cmd_id
        if sys.platform.startswith("linux"):
            apply_linux_default_overrides(defaults)
        return defaults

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
        self._save_blocked = False

        # 1. Load defaults from CommandRegistry
        defaults = self.get_default_bindings()
        for ctx, bindings in defaults.items():
            if ctx not in self._bindings:
                self._bindings[ctx] = {}
            self._bindings[ctx].update(bindings)

        # 2. Apply user overrides from standalone XML
        self.load_user_hotkeys()


    def load_user_hotkeys(self) -> None:
        path = hotkey_config_path()
        if not path.exists():
            return
        try:
            tree = defused_ET.parse(path)
            root = tree.getroot()
            for ctx_node in root.findall("context"):
                ctx_name = ctx_node.attrib.get("name", "Main")
                if ctx_name not in self._bindings:
                    self._bindings[ctx_name] = {}
                for sc_node in ctx_node.findall("shortcut"):
                    key = self._normalize_key(sc_node.attrib.get("key", "").strip())
                    cmd = sc_node.attrib.get("command", "").strip()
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
            self._handle_corrupt_file(path)

    def _handle_corrupt_file(self, path: Path) -> None:
        """Back up an unreadable hotkey file so a later save cannot destroy it.

        Partially applied overrides are discarded (defaults stay active). If the
        backup cannot be made, saving is blocked for this session so the only
        copy of the user's bindings is never overwritten.
        """
        import shutil
        import time

        self._user_overrides = {}
        defaults = self.get_default_bindings()
        for ctx in self._bindings:
            self._bindings[ctx] = dict(defaults.get(ctx, {}))
        backup = path.with_name(f"{path.name}.bak.{int(time.time())}")
        try:
            shutil.copy2(path, backup)
        except OSError as exc:
            self._save_blocked = True
            logger.error(
                "Could not back up corrupt hotkey file %s (%s); hotkey changes will not be saved this session",
                path, exc,
            )
        else:
            logger.warning("Corrupt hotkey file backed up to %s", backup)

    def save_user_hotkeys(self) -> None:
        path = hotkey_config_path()
        if getattr(self, "_save_blocked", False):
            logger.error("Not saving hotkeys: %s is corrupt and could not be backed up", path)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        from .version_manager import get_current_version

        defaults = self.get_default_bindings()

        # Sanitize overrides: purge no-op and orphan unbinds, deduplicate normalized keys
        sanitized_overrides: dict[str, dict[str, str]] = {}
        for ctx, bindings in self._user_overrides.items():
            ctx_defaults = defaults.get(ctx, {})
            clean_ctx_bindings: dict[str, str] = {}
            for raw_key, cmd in bindings.items():
                norm_key = self._normalize_key(raw_key.strip())
                if not norm_key:
                    continue
                cmd_clean = cmd.strip()
                def_cmd = ctx_defaults.get(norm_key)

                # Purge if no-op override matching default
                if cmd_clean and cmd_clean == def_cmd:
                    continue
                # Purge if unbind for a key that is not in defaults
                if not cmd_clean and def_cmd is None:
                    continue

                clean_ctx_bindings[norm_key] = cmd_clean

            if clean_ctx_bindings:
                sanitized_overrides[ctx] = clean_ctx_bindings

        self._user_overrides = sanitized_overrides

        root = ET.Element("atbcmder_hotkeys", version="1.0", app_version=get_current_version())
        for ctx in sorted(sanitized_overrides.keys()):
            ctx_elem = ET.SubElement(root, "context", name=ctx)
            ctx_bindings = sanitized_overrides[ctx]
            for key in sorted(ctx_bindings.keys()):
                ET.SubElement(ctx_elem, "shortcut", key=key, command=ctx_bindings[key])

        ET.indent(root, space="  ")
        xml_bytes = to_xml_bytes(root)
        tmp_path = path.with_suffix(f"{path.suffix}.tmp")
        tmp_path.write_bytes(xml_bytes + b"\n")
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
