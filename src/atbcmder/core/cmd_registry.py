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

import functools
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Literal, Optional

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)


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


def _normalize_and_deduplicate_shortcuts(shortcuts: list[str] | str | None) -> list[str]:
    """Normalize and deduplicate shortcuts, preserving insertion order with canonical casing."""
    if not shortcuts:
        return []
    if isinstance(shortcuts, str):
        raw_list = [shortcuts]
    else:
        raw_list = list(shortcuts)

    import re
    from atbcmder.core.hotkeys import HotkeyManager

    seen: set[str] = set()
    result: list[str] = []
    for sc in raw_list:
        if not sc or not sc.strip():
            continue
        cleaned = sc.strip()
        norm = HotkeyManager._normalize_key(cleaned)
        # Canonicalize modifier casing
        norm = re.sub(r'(?i)\bctrl\+', 'Ctrl+', norm)
        norm = re.sub(r'(?i)\balt\+', 'Alt+', norm)
        norm = re.sub(r'(?i)\bshift\+', 'Shift+', norm)
        norm = re.sub(r'(?i)\bmeta\+', 'Meta+', norm)
        parts = norm.split("+")
        if parts and len(parts[-1]) == 1 and parts[-1].islower():
            parts[-1] = parts[-1].upper()
        canonical = "+".join(parts)

        norm_lower = canonical.lower()
        if norm_lower not in seen:
            seen.add(norm_lower)
            result.append(canonical)
    return result


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class CommandRegistry(QObject):
    """Registry for mapping command names to handlers + metadata."""

    # Emitted whenever a command handler is successfully invoked.
    # Connected to by TutorialEngine to track command execution from all
    # code paths (menu actions, toolbar buttons, keyboard shortcuts).
    command_executed = Signal(str)  # cmd_name

    # Emitted whenever a registered but unimplemented command (``status ==
    # "stub"`` or no handler bound) is dispatched through :meth:`execute`.
    # ``MainWindow`` turns this into a transient status-bar notice so every
    # entry point (hotkeys, toolbar buttons, scripts) gives the same feedback.
    stub_executed = Signal(str)  # cmd_name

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
            raw_shortcuts = [default_shortcut] if default_shortcut else []
        elif isinstance(default_shortcuts, str):
            raw_shortcuts = [default_shortcuts]
        else:
            raw_shortcuts = default_shortcuts

        deduped_shortcuts = _normalize_and_deduplicate_shortcuts(raw_shortcuts)

        stale_shortcuts = [sc_key for sc_key, cmd_id in self._shortcut_map.items() if cmd_id == name]
        for sc_key in stale_shortcuts:
            del self._shortcut_map[sc_key]

        self._commands[name] = CommandInfo(
            id=name,
            description=description,
            category=category,
            default_shortcuts=deduped_shortcuts,
            hotkey_context=hotkey_context,
            icon_name=icon_name,
            status=status,
            handler=callback,
        )
        for sc in deduped_shortcuts:
            if sc:
                self._shortcut_map[sc.strip().lower()] = name

    # Alias for register()
    register_command = register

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
            raw_shortcuts = [default_shortcut] if default_shortcut else []
        elif isinstance(default_shortcuts, str):
            raw_shortcuts = [default_shortcuts]
        else:
            raw_shortcuts = default_shortcuts

        deduped_shortcuts = _normalize_and_deduplicate_shortcuts(raw_shortcuts)

        stale_shortcuts = [sc_key for sc_key, cmd_id in self._shortcut_map.items() if cmd_id == name]
        for sc_key in stale_shortcuts:
            del self._shortcut_map[sc_key]

        self._commands[name] = CommandInfo(
            id=name,
            description=description,
            category=category,
            default_shortcuts=deduped_shortcuts,
            hotkey_context=hotkey_context,
            icon_name=icon_name,
            status="stub",
            handler=_stub_handler,
        )
        for sc in deduped_shortcuts:
            if sc:
                self._shortcut_map[sc.strip().lower()] = name

    def register_info(self, info: CommandInfo) -> None:
        """Register a pre-built :class:`CommandInfo`."""
        info.default_shortcuts = _normalize_and_deduplicate_shortcuts(info.default_shortcuts)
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
        if info is None:
            logger.warning("Unknown command: %s", name)
            return None
        if info.handler is None:
            logger.warning("Command %s has no handler bound (not implemented)", name)
            self.stub_executed.emit(name)
            return None
        if info.status == "stub":
            logger.warning("Command %s is not implemented yet (stub)", name)
            self.stub_executed.emit(name)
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
        from atbcmder.core.hotkeys import HotkeyManager
        norm = HotkeyManager._normalize_key(shortcut).strip().lower()
        cmd_id = self._shortcut_map.get(norm)
        if not cmd_id:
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

    def is_stub(self, name: str) -> bool:
        """Return ``True`` if *name* is registered but has no working handler."""
        info = self._commands.get(name)
        return info is not None and (info.status == "stub" or info.handler is None)

    def list_pickable(self, keep: Iterable[str] | None = None) -> list[str]:
        """Return command IDs suitable for interactive pickers (hotkeys, toolbar).

        Unimplemented stubs are hidden so users cannot bind a silent no-op.
        IDs in *keep* that are registered are always included, so commands
        already referenced by an existing or imported configuration stay
        visible and editable even when they are still stubs.
        """
        result = {name for name in self._commands if not self.is_stub(name)}
        if keep:
            result.update(name for name in keep if name in self._commands)
        return sorted(result)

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


def stub_command(func: Callable[..., Any]) -> Callable[..., Any]:
    """Mark a ``MainWindow.cmd_*`` placeholder method as an unimplemented stub."""

    @functools.wraps(func)
    def _stub_wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        cm_name = f"cm_{func.__name__[4:]}" if func.__name__.startswith("cmd_") else func.__name__
        try:
            sb = self.statusBar() if hasattr(self, "statusBar") and callable(self.statusBar) else None
            if sb is not None:
                from .i18n import safe_tr
                sb.showMessage(safe_tr("%s is not yet implemented.", cm_name), 4000)
        except (AttributeError, RuntimeError):
            pass
        return func(self, *args, **kwargs)

    _stub_wrapper._is_stub_command = True  # type: ignore[attr-defined]
    return _stub_wrapper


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
    except Exception as exc:
        logger.debug("Auto-register commands skipped: %s", exc)  # avoid startup crash if commands package not ready