"""
Command handler modules — grouped by category.

Importing this package registers all ~230 ``cm_*`` commands into the
global :class:`~atbcmder.core.cmd_registry.CommandRegistry`.
"""

from atbcmder.core.cmd_registry import CommandRegistry, CommandInfo, get_registry, reset_registry

# Import each module to trigger registration
from atbcmder.core.commands import (
    file_commands,
    panel_commands,
    mark_commands,
    sort_commands,
    view_commands,
    network_commands,
    operation_commands,
    window_commands,
    plugin_commands,
    help_commands,
    config_commands,
    stub_commands,
)


def register_all() -> None:
    """Explicitly call ``register`` on every module (idempotent)."""
    for mod in [
        file_commands, panel_commands, mark_commands, sort_commands,
        view_commands, network_commands, operation_commands, window_commands,
        plugin_commands, help_commands, config_commands, stub_commands,
    ]:
        if hasattr(mod, "register"):
            mod.register(get_registry())


# Auto-register on import
register_all()

__all__ = ["CommandRegistry", "CommandInfo", "get_registry", "reset_registry", "register_all"]