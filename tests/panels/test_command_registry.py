"""
Tests for the enhanced command registry and command modules.
"""

import pytest

from atbcmder.core.cmd_registry import (
    CommandRegistry, CommandInfo, get_registry, reset_registry,
)
from atbcmder.core.commands import register_all


class TestCommandRegistry:
    def test_register_and_execute(self):
        reg = CommandRegistry()
        called = []
        reg.register("cm_Test", lambda x: called.append(x), description="Test cmd")
        reg.execute("cm_Test", "hello")
        assert called == ["hello"]

    def test_get_info(self):
        reg = CommandRegistry()
        reg.register("cm_Info", lambda: None, description="Info", category="File",
                     default_shortcuts=["F5"], icon_name="copy")
        info = reg.get_info("cm_Info")
        assert info is not None
        assert info.id == "cm_Info"
        assert info.description == "Info"
        assert info.category == "File"
        assert info.default_shortcuts == ["F5"]
        assert info.icon_name == "copy"

    def test_register_stub(self):
        reg = CommandRegistry()
        reg.register_stub("cm_Stub1", description="Stub", category="Misc")
        info = reg.get_info("cm_Stub1")
        assert info is not None
        assert info.status == "stub"
        assert info.handler is not None

    def test_execute_unregistered_returns_none(self):
        reg = CommandRegistry()
        assert reg.execute("cm_Nonexistent") is None

    def test_is_registered(self):
        reg = CommandRegistry()
        reg.register("cm_Exists", lambda: None)
        assert reg.is_registered("cm_Exists") is True
        assert reg.is_registered("cm_NotExists") is False

    def test_list_all(self):
        reg = CommandRegistry()
        reg.register("cm_A", lambda: None)
        reg.register("cm_B", lambda: None)
        assert "cm_A" in reg.list_all()
        assert "cm_B" in reg.list_all()

    def test_list_by_category(self):
        reg = CommandRegistry()
        reg.register("cm_F1", lambda: None, category="File")
        reg.register("cm_F2", lambda: None, category="File")
        reg.register("cm_P1", lambda: None, category="Panel")
        groups = reg.list_by_category()
        assert "File" in groups
        assert "Panel" in groups
        assert any(c.id == "cm_F1" for c in groups["File"])

    def test_list_by_category_filtered(self):
        reg = CommandRegistry()
        reg.register("cm_F1", lambda: None, category="File")
        reg.register("cm_P1", lambda: None, category="Panel")
        groups = reg.list_by_category(category="File")
        assert "File" in groups
        assert "Panel" not in groups

    def test_list_categories(self):
        reg = CommandRegistry()
        reg.register("cm_F1", lambda: None, category="File")
        reg.register("cm_P1", lambda: None, category="Panel")
        cats = reg.list_categories()
        assert "File" in cats
        assert "Panel" in cats

    def test_list_stubs(self):
        reg = CommandRegistry()
        reg.register("cm_Impl", lambda: None, status="implemented")
        reg.register_stub("cm_Stub")
        stubs = reg.list_stubs()
        assert "cm_Stub" in stubs
        assert "cm_Impl" not in stubs

    def test_len_and_contains(self):
        reg = CommandRegistry()
        reg.register("cm_X", lambda: None)
        assert len(reg) == 1
        assert "cm_X" in reg

    def test_reset_registry(self):
        reset_registry()
        reg = get_registry()
        assert isinstance(reg, CommandRegistry)


class TestFullCommandRegistration:
    def test_all_commands_registered(self):
        """All ~230 commands should be registered."""
        reset_registry()
        reg = get_registry()
        register_all()
        stubs = reg.list_stubs()
        all_cmds = reg.list_all()
        # We expect at least 200 commands registered
        assert len(all_cmds) >= 200, f"Only {len(all_cmds)} commands registered, expected >= 200"

    def test_categories_present(self):
        reset_registry()
        reg = get_registry()
        register_all()
        cats = reg.list_categories()
        assert "File" in cats
        assert "Panel" in cats
        assert "Mark" in cats
        assert "Sort" in cats
        assert "View" in cats
        assert "Network" in cats
        assert "Operations" in cats
        assert "Window" in cats
        assert "Help" in cats
        assert "Configuration" in cats
        assert "Plugins" in cats

    def test_well_known_commands(self):
        reset_registry()
        reg = get_registry()
        register_all()
        for cmd in ["cm_Copy", "cm_Move", "cm_Delete", "cm_Rename", "cm_MkDir",
                     "cm_NewTab", "cm_CloseTab", "cm_NextTab", "cm_PrevTab",
                     "cm_Options", "cm_Exit", "cm_HelpIndex"]:
            assert reg.is_registered(cmd), f"{cmd} should be registered"