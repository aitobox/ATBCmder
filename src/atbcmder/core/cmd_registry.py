"""
Command Registry for application commands.

Provides a central registry to bind command names (e.g. ``cm_Copy``) to
executable handlers, with metadata (description, category, default shortcut,
icon, status).  Commands not yet implemented are registered as stubs so
that menus, toolbars, and the command line can discover them without
crashing.

This module is separate from the ``commands`` package (directory of
command definition modules) to avoid circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Literal, Optional

from PySide6.QtCore import QObject, Signal


# ---------------------------------------------------------------------------
# Command metadata
# ---------------------------------------------------------------------------

CommandStatus = Literal["implemented", "stub", "partial"]


@dataclass
class CommandInfo:
    """Metadata for a single ``cm_*`` command."""

    id: str                              # e.g. "cm_Copy"
    description: str = ""                # user-facing description
    category: str = "Misc"               # grouping category
    default_shortcuts: list[str] = field(default_factory=list)  # primary, secondary
    hotkey_context: str = "Main"         # Context, e.g. "Main", "FilePanel"
    icon_name: Optional[str] = None      # icon identifier
    status: CommandStatus = "stub"       # implementation status
    handler: Optional[Callable[..., Any]] = field(default=None, repr=False)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class CommandRegistry(QObject):
    """Registry for mapping command names to handlers + metadata."""

    # Emitted whenever a command handler is successfully invoked.
    # Connected to by TutorialEngine to track command execution from all
    # code paths (menu actions, toolbar buttons, keyboard shortcuts).
    command_executed = Signal(str)  # cmd_name

    def __init__(self) -> None:
        super().__init__(None)
        self._commands: Dict[str, CommandInfo] = {}
        self._shortcut_map: Dict[str, str] = {}

    # --- registration --------------------------------------------------------

    def register(
        self,
        name: str,
        callback: Callable[..., Any],
        *,
        description: str = "",
        category: str = "Misc",
        default_shortcut: Optional[str] = None, # Deprecated
        default_shortcuts: list[str] | str | None = None,
        hotkey_context: str = "Main",
        icon_name: Optional[str] = None,
        status: CommandStatus = "implemented",
    ) -> None:
        """Register a callback for *name* with metadata."""
        if default_shortcuts is None:
            default_shortcuts = [default_shortcut] if default_shortcut else []
        elif isinstance(default_shortcuts, str):
            default_shortcuts = [default_shortcuts]
            
        self._commands[name] = CommandInfo(
            id=name,
            description=description,
            category=category,
            default_shortcuts=default_shortcuts,
            hotkey_context=hotkey_context,
            icon_name=icon_name,
            status=status,
            handler=callback,
        )
        for sc in default_shortcuts:
            if sc:
                self._shortcut_map[sc.strip().lower()] = name

    def register_stub(
        self,
        name: str,
        *,
        description: str = "",
        category: str = "Misc",
        default_shortcut: Optional[str] = None, # Deprecated
        default_shortcuts: list[str] | str | None = None,
        hotkey_context: str = "Main",
        icon_name: Optional[str] = None,
    ) -> None:
        """Register a stub command that does nothing (not yet implemented)."""
        if default_shortcuts is None:
            default_shortcuts = [default_shortcut] if default_shortcut else []
        elif isinstance(default_shortcuts, str):
            default_shortcuts = [default_shortcuts]
            
        self._commands[name] = CommandInfo(
            id=name,
            description=description,
            category=category,
            default_shortcuts=default_shortcuts,
            hotkey_context=hotkey_context,
            icon_name=icon_name,
            status="stub",
            handler=_stub_handler,
        )
        for sc in default_shortcuts:
            if sc:
                self._shortcut_map[sc.strip().lower()] = name

    def register_info(self, info: CommandInfo) -> None:
        """Register a pre-built :class:`CommandInfo`."""
        self._commands[info.id] = info
        for sc in info.default_shortcuts:
            if sc:
                self._shortcut_map[sc.strip().lower()] = info.id

    def bind_handler(self, name: str, callback: Callable[..., Any]) -> None:
        """Bind a handler to an existing command stub, marking it as implemented.
        If the command is not registered, raises ValueError.
        """
        if name not in self._commands:
            raise ValueError(f"Cannot bind handler to unknown command: {name}")
        info = self._commands[name]
        info.handler = callback
        info.status = "implemented"

    # --- dispatch ------------------------------------------------------------

    def execute(self, name: str, *args: Any, **kwargs: Any) -> Any:
        """Execute the command callback registered under *name*."""
        info = self._commands.get(name)
        if info is None or info.handler is None:
            return None
        result = info.handler(*args, **kwargs)
        # Notify all listeners (e.g. TutorialEngine) that a command ran.
        self.command_executed.emit(name)
        return result

    # --- query ---------------------------------------------------------------

    def get_info(self, name: str) -> Optional[CommandInfo]:
        """Return the :class:`CommandInfo` for *name*, or ``None``."""
        return self._commands.get(name)

    def is_registered(self, name: str) -> bool:
        """Check if *name* is registered."""
        return name in self._commands

    def get_command_by_shortcut(self, shortcut: str) -> Optional[CommandInfo]:
        """Return the CommandInfo matching shortcut via O(1) index lookup."""
        cmd_id = self._shortcut_map.get(shortcut.strip().lower())
        if cmd_id:
            return self._commands.get(cmd_id)
        return None

    def list_all(self) -> list[str]:
        """Return a sorted list of all registered command IDs."""
        return sorted(self._commands.keys())

    def list_by_category(self, category: Optional[str] = None) -> Dict[str, list[CommandInfo]]:
        """Group commands by category. If *category* given, return only that group."""
        result: Dict[str, list[CommandInfo]] = {}
        for info in self._commands.values():
            if category is not None and info.category != category:
                continue
            result.setdefault(info.category, []).append(info)
        for cat in result:
            result[cat].sort(key=lambda c: c.id)
        return result

    def list_categories(self) -> list[str]:
        """Return sorted list of all command categories."""
        return sorted({info.category for info in self._commands.values()})

    def list_stubs(self) -> list[str]:
        """Return sorted list of all stub command IDs."""
        return sorted(name for name, info in self._commands.items() if info.status == "stub")

    def list_implemented(self) -> list[str]:
        """Return sorted list of all implemented command IDs."""
        return sorted(name for name, info in self._commands.items() if info.status == "implemented")

    def __len__(self) -> int:
        return len(self._commands)

    def __contains__(self, name: str) -> bool:
        return name in self._commands


# ---------------------------------------------------------------------------
# Stub handler
# ---------------------------------------------------------------------------

def _stub_handler(*args: Any, **kwargs: Any) -> None:
    """Default handler for stub commands — does nothing."""
    pass


# ---------------------------------------------------------------------------
# Singleton accessor
# ---------------------------------------------------------------------------

_global_registry: Optional[CommandRegistry] = None


def get_registry() -> CommandRegistry:
    """Return the global :class:`CommandRegistry` singleton."""
    global _global_registry
    if _global_registry is None:
        _global_registry = CommandRegistry()
        _auto_register()
    return _global_registry


def reset_registry() -> None:
    """Reset the global registry (for testing)."""
    global _global_registry
    _global_registry = None


def _auto_register() -> None:
    """Automatically register all built-in command stubs."""
    try:
        from atbcmder.core.commands import register_all
        register_all()
    except Exception:
        pass  # avoid startup crash if commands package not ready