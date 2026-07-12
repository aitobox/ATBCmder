"""
Tests for NavigationHistory, CommandParser, ColumnManager, CLI parser.
"""

import os
import pytest

from atbcmder.core.navigation_history import NavigationHistory
from atbcmder.ui.command_parser import CommandParser, CommandHistory, CommandResult
from atbcmder.core.column_manager import ColumnManager, ColumnProfile, ColumnDef
from atbcmder.core.cli import parse_args, CLIOptions


# ---------------------------------------------------------------------------
# NavigationHistory
# ---------------------------------------------------------------------------

class TestNavigationHistory:
    def test_push_and_current(self):
        hist = NavigationHistory()
        hist.push("/path/a")
        assert hist.current == "/path/a"

    def test_back_forward(self):
        hist = NavigationHistory()
        hist.push("/a")
        hist.push("/b")
        hist.push("/c")
        assert hist.can_go_back() is True
        result = hist.back()
        assert result == "/b"
        assert hist.can_go_forward() is True
        result = hist.forward()
        assert result == "/c"

    def test_push_clears_forward(self):
        hist = NavigationHistory()
        hist.push("/a")
        hist.push("/b")
        hist.back()  # now at /a
        hist.push("/d")  # Push should clear forward
        assert hist.can_go_forward() is False

    def test_back_empty(self):
        hist = NavigationHistory()
        assert hist.back() is None
        assert hist.can_go_back() is False

    def test_save_selection(self):
        hist = NavigationHistory()
        hist.save_selection("/dir", {"file1.txt", "file2.txt"})
        sel = hist.get_selection("/dir")
        assert "file1.txt" in sel
        assert "file2.txt" in sel

    def test_get_back_list(self):
        hist = NavigationHistory()
        for p in ["/a", "/b", "/c", "/d"]:
            hist.push(p)
        back_list = hist.get_back_list(2)
        assert len(back_list) == 2
        assert back_list[0] == "/c"

    def test_clear(self):
        hist = NavigationHistory()
        hist.push("/a")
        hist.clear()
        assert hist.current is None
        assert hist.can_go_back() is False


# ---------------------------------------------------------------------------
# CommandParser
# ---------------------------------------------------------------------------

class TestCommandParser:
    def test_cd_command(self, tmp_path):
        called = []
        parser = CommandParser(navigate_callback=lambda p: called.append(p) or True)
        result = parser.parse_and_execute(f"cd {tmp_path}")
        assert result.success is True
        assert called == [str(tmp_path)]

    def test_cd_nonexistent(self):
        parser = CommandParser(navigate_callback=lambda p: True)
        result = parser.parse_and_execute("cd /nonexistent/path/abc123")
        assert result.success is False

    def test_cm_command_unknown(self):
        parser = CommandParser()
        result = parser.parse_and_execute("cm_Nonexistent_cmd")
        assert result.success is False

    def test_empty_input(self):
        parser = CommandParser()
        result = parser.parse_and_execute("")
        assert result.success is True

    def test_external_command(self):
        parser = CommandParser(run_external_callback=lambda parts: 0)
        result = parser.parse_and_execute("echo hello")
        assert result.success is True


class TestCommandHistory:
    def test_add_and_up(self):
        hist = CommandHistory()
        hist.add("ls")
        hist.add("cd /")
        assert hist.up() == "cd /"
        assert hist.up() == "ls"

    def test_down(self):
        hist = CommandHistory()
        hist.add("ls")
        hist.add("cd /")
        hist.up()  # cd /
        hist.up()  # ls
        assert hist.down() == "cd /"

    def test_no_duplicate_consecutive(self):
        hist = CommandHistory()
        hist.add("ls")
        hist.add("ls")
        assert len(hist.get_all()) == 1

    def test_clear(self):
        hist = CommandHistory()
        hist.add("ls")
        hist.clear()
        assert len(hist.get_all()) == 0

    def test_reset_cursor(self):
        hist = CommandHistory()
        hist.add("ls")
        hist.add("cd")
        hist.up()
        hist.reset_cursor()
        assert hist.up() == "cd"


# ---------------------------------------------------------------------------
# ColumnManager
# ---------------------------------------------------------------------------

class TestColumnManager:
    def test_load_defaults(self):
        mgr = ColumnManager()
        profile = mgr.get_profile("Default")
        assert profile is not None
        assert len(profile.columns) >= 3
        assert any(c.column_type == "name" for c in profile.columns)

    def test_list_profiles(self):
        mgr = ColumnManager()
        names = [p.name for p in mgr.list_profiles()]
        assert "Default" in names
        assert "Brief" in names

    def test_add_profile(self):
        mgr = ColumnManager()
        profile = ColumnProfile(name="Test", columns=[ColumnDef(column_type="size", title="Size")])
        assert mgr.add_profile(profile) is True
        assert mgr.get_profile("Test") is not None
        mgr.delete_profile("Test")

    def test_add_duplicate(self):
        mgr = ColumnManager()
        p = ColumnProfile(name="Default")
        assert mgr.add_profile(p) is False

    def test_active(self):
        mgr = ColumnManager()
        mgr.set_active("Brief")
        active = mgr.active
        assert active is not None
        assert active.name == "Brief"

    def test_delete(self):
        mgr = ColumnManager()
        p = ColumnProfile(name="DelMe")
        mgr.add_profile(p)
        assert mgr.delete_profile("DelMe") is True
        assert mgr.get_profile("DelMe") is None


# ---------------------------------------------------------------------------
# CLI parser
# ---------------------------------------------------------------------------

class TestCLIParser:
    def test_defaults(self):
        opts = parse_args([])
        assert opts.version is False
        assert opts.no_plugins is False
        assert opts.debug_log is False

    def test_left_right(self):
        opts = parse_args(["-l", "/left", "-r", "/right"])
        assert opts.left_path == "/left"
        assert opts.right_path == "/right"

    def test_active(self):
        opts = parse_args(["-c", "/active"])
        assert opts.active_path == "/active"

    def test_positional_paths(self):
        opts = parse_args(["/path1", "/path2"])
        assert opts.left_path == "/path1"
        assert opts.right_path == "/path2"

    def test_config_dir(self):
        opts = parse_args(["--config", "/custom/config"])
        assert opts.config_dir == "/custom/config"

    def test_no_plugins(self):
        opts = parse_args(["--no-plugins"])
        assert opts.no_plugins is True

    def test_log(self):
        opts = parse_args(["--log"])
        assert opts.debug_log is True

    def test_terminal(self):
        opts = parse_args(["-t"])
        assert opts.start_terminal is True

    def test_version(self):
        opts = parse_args(["--version"])
        assert opts.version is True