"""
Hotkey/shortcut management — load, save, validate, and detect conflicts
for keyboard shortcut bindings.

All commands from the command registry can be bound to keyboard shortcuts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from atbcmder.core.cmd_registry import get_registry


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class ShortcutBinding:
    """A single keyboard shortcut binding."""
    command_id: str                     # e.g. "cm_Copy"
    keys: list[str]                     # e.g. ["Ctrl+C"] or ["Ctrl+K", "Ctrl+B"] (chord)
    context: str = "global"             # "global" | "panel" | "editor" | "viewer"
    source: Literal["default", "user", "imported"] = "default"


# ---------------------------------------------------------------------------
# Default shortcuts (subset — full set determined at registration time)
# ---------------------------------------------------------------------------

DEFAULT_SHORTCUTS: dict[str, list[str]] = {
    "cm_Copy": ["F5"],
    "cm_Move": ["F6"],
    "cm_Delete": ["F8"],
    "cm_Rename": ["F2"],
    "cm_MkDir": ["F7"],
    "cm_View": ["F3"],
    "cm_Edit": ["F4"],
    "cm_NewTab": ["Ctrl+T"],
    "cm_CloseTab": ["Ctrl+W"],
    "cm_NextTab": ["Ctrl+Tab"],
    "cm_PrevTab": ["Ctrl+Shift+Tab"],
    "cm_ToggleBetweenPanels": ["Tab"],
    "cm_Refresh": ["Ctrl+R"],
    "cm_Options": ["Alt+F3"],
    "cm_HelpIndex": ["F1"],
    "cm_Exit": ["Alt+F4"],
    "cm_MarkAll": ["Ctrl+A"],
    "cm_UnmarkAll": ["Ctrl+Shift+A"],
    "cm_MarkInvert": ["*"],
    "cm_SortByName": ["Ctrl+F1"],
    "cm_SortByExt": ["Ctrl+F2"],
    "cm_SortByDate": ["Ctrl+F3"],
    "cm_SortBySize": ["Ctrl+F4"],
    "cm_ShowHiddenFiles": ["Ctrl+H"],
    "cm_FullScreen": ["F11"],
    "cm_GoToParent": ["Backspace"],
    "cm_GoToHome": ["Alt+Home"],
    "cm_DirHistory": ["Alt+Down"],
    "cm_FTPConnect": ["Ctrl+S"],
    "cm_MultiRename": ["Ctrl+M"],
    "cm_FileSearch": ["Alt+F7"],
    "cm_PackFiles": ["Alt+F5"],
    "cm_ExtractFiles": ["Alt+F6"],
    "cm_Split": ["Alt+F6"],
    "cm_CalculateChecksum": ["Ctrl+X"],
    "cm_SetFileProperties": ["Alt+Enter"],
    "cm_SyncDirs": ["Ctrl+D"],
    "cm_Exchange": ["Ctrl+U"],
    "cm_Drives": ["Alt+D"],
}


# ---------------------------------------------------------------------------
# Hotkey manager
# ---------------------------------------------------------------------------

class HotkeyManager:
    """Manages keyboard shortcut bindings — load, save, conflict detection."""

    def __init__(self) -> None:
        self._bindings: dict[str, ShortcutBinding] = {}
        self._reverse: dict[str, str] = {}  # normalized key string → command_id
        self.load_defaults()

    def load_defaults(self) -> None:
        """Load default shortcuts for all registered commands."""
        self._bindings.clear()
        self._reverse.clear()

        # Also scan the registry for any default shortcuts stored in CommandInfo
        reg = get_registry()

        for cmd_id, keys_list in DEFAULT_SHORTCUTS.items():
            if reg.is_registered(cmd_id):
                self._add_binding(ShortcutBinding(
                    command_id=cmd_id,
                    keys=keys_list,
                    source="default",
                ))

        # Also pick up shortcuts registered in CommandInfo
        for cmd_id in reg.list_all():
            info = reg.get_info(cmd_id)
            if info and info.default_shortcuts and cmd_id not in self._bindings:
                self._add_binding(ShortcutBinding(
                    command_id=cmd_id,
                    keys=info.default_shortcuts,
                    source="default",
                ))

    def _add_binding(self, binding: ShortcutBinding) -> None:
        """Add a binding, updating the reverse index."""
        self._bindings[binding.command_id] = binding
        for key in binding.keys:
            self._reverse[self._normalize_key(key)] = binding.command_id

    # --- assign ---

    def assign(self, command_id: str, keys: list[str], context: str = "global",
               source: Literal["default", "user", "imported"] = "user") -> Optional[str]:
        """Assign *keys* to *command_id*.

        Returns the conflicting command_id if there's a conflict, or ``None`` on success.
        Caller should check return value and handle conflicts.
        """
        conflict = self.detect_conflict(keys)
        if conflict and conflict != command_id:
            return conflict

        # Remove old reverse entries for this command
        old = self._bindings.get(command_id)
        if old:
            for key in old.keys:
                norm = self._normalize_key(key)
                if self._reverse.get(norm) == command_id:
                    del self._reverse[norm]

        self._add_binding(ShortcutBinding(
            command_id=command_id,
            keys=keys,
            context=context,
            source=source,
        ))
        return None

    # --- conflicts ---

    def detect_conflict(self, keys: list[str]) -> Optional[str]:
        """Check if *keys* are already assigned. Returns the conflicting command_id or None."""
        for key in keys:
            norm = self._normalize_key(key)
            if norm in self._reverse:
                return self._reverse[norm]
        return None

    # --- reset ---

    def reset(self, command_id: Optional[str] = None) -> None:
        """Reset to defaults — per command or all."""
        if command_id is not None:
            # Remove user override for this command
            if command_id in self._bindings:
                old = self._bindings[command_id]
                for key in old.keys:
                    norm = self._normalize_key(key)
                    if self._reverse.get(norm) == command_id:
                        del self._reverse[norm]
                del self._bindings[command_id]

            # Restore default if exists
            keys = DEFAULT_SHORTCUTS.get(command_id, [])
            info = get_registry().get_info(command_id)
            if info and info.default_shortcuts:
                for sc in info.default_shortcuts:
                    if sc not in keys:
                        keys.append(sc)
            if keys:
                self._add_binding(ShortcutBinding(
                    command_id=command_id, keys=keys, source="default",
                ))
        else:
            # Reset all
            self.load_defaults()

    # --- query ---

    def get_binding(self, command_id: str) -> Optional[ShortcutBinding]:
        """Return the binding for *command_id*, or None."""
        return self._bindings.get(command_id)

    def get_keys_string(self, command_id: str) -> str:
        """Return a human-readable keys string for *command_id*."""
        binding = self._bindings.get(command_id)
        if binding is None:
            return ""
        return ", ".join(binding.keys)

    def list_bindings(self) -> list[ShortcutBinding]:
        """Return all current bindings."""
        return list(self._bindings.values())

    def list_by_context(self, context: str) -> list[ShortcutBinding]:
        """Return bindings in a specific context."""
        return [b for b in self._bindings.values() if b.context == context]

    @staticmethod
    def _normalize_key(key: str) -> str:
        """Normalize a key sequence for comparison."""
        key = key.strip().lower()
        # Normalize Ctrl+/Cmd+ to Ctrl+ (Cmd maps to Ctrl on macOS)
        key = key.replace("cmd+", "ctrl+")
        return key