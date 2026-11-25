"""
Tests for the Lua scripting engine, DC API, sandbox, and script manager.
"""

import os
import tempfile
from pathlib import Path

import pytest

from atbcmder.scripting.lua_engine import LuaEngine
from atbcmder.scripting.dc_api import DCApi
from atbcmder.scripting.sandbox import create_sandbox, DANGEROUS_GLOBALS
from atbcmder.scripting.script_manager import ScriptManager, ScriptInfo


# ---------------------------------------------------------------------------
# LuaEngine availability
# ---------------------------------------------------------------------------

class TestLuaEngine:
    def test_is_available(self):
        """is_available() should return bool (True if lupa installed)."""
        assert isinstance(LuaEngine.is_available(), bool)

    def test_execute_without_lupa(self, monkeypatch):
        """If lupa not installed, execute() raises ImportError."""
        if LuaEngine.is_available():
            pytest.skip("lupa is installed, skip ImportError test")
        engine = LuaEngine()
        with pytest.raises(ImportError):
            engine.execute("return 42")

    @pytest.mark.skipif(not LuaEngine.is_available(), reason="lupa not installed")
    def test_execute_simple(self):
        engine = LuaEngine()
        result = engine.execute("return 1 + 2")
        assert result == 3

    @pytest.mark.skipif(not LuaEngine.is_available(), reason="lupa not installed")
    def test_dc_api_show_message(self):
        engine = LuaEngine(DCApi())
        engine.execute('DC.ShowMessage("hello")')
        assert "hello" in engine._dc_api.messages

    @pytest.mark.skipif(not LuaEngine.is_available(), reason="lupa not installed")
    def test_sandbox_removes_dangerous(self):
        engine = LuaEngine()
        # os.execute should be nil/removed
        result = engine.execute("return type(os)")
        assert result != "table"  # os should be removed


# ---------------------------------------------------------------------------
# DCApi
# ---------------------------------------------------------------------------

class TestDCApi:
    def test_get_current_path(self):
        api = DCApi()
        assert api.get_current_path() == "/"

    def test_set_panel_exists(self, tmp_path):
        api = DCApi()
        assert api.set_panel(str(tmp_path)) is True
        assert api.get_current_path() == str(tmp_path)

    def test_set_panel_nonexistent(self):
        api = DCApi()
        assert api.set_panel("/nonexistent/path/abc") is False

    def test_file_exists(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("x")
        assert DCApi.file_exists(str(f)) is True
        assert DCApi.file_exists(str(tmp_path / "nope")) is False

    def test_directory_exists(self, tmp_path):
        assert DCApi.directory_exists(str(tmp_path)) is True
        assert DCApi.directory_exists(str(tmp_path / "nope")) is False

    def test_show_message(self):
        api = DCApi()
        api.show_message("test")
        assert "test" in api.messages

    def test_get_selected_files(self):
        api = DCApi()
        assert api.get_selected_files() == []

    def test_rename_file(self, tmp_path):
        f = tmp_path / "old.txt"
        f.write_text("content")
        api = DCApi()
        assert api.rename_file(str(f), str(tmp_path / "new.txt")) is True
        assert not f.exists()
        assert (tmp_path / "new.txt").exists()


# ---------------------------------------------------------------------------
# ScriptManager
# ---------------------------------------------------------------------------

class TestScriptManager:
    def test_create_and_scan(self, tmp_path, monkeypatch):
        mgr = ScriptManager()
        monkeypatch.setattr(type(mgr), "scripts_dir", tmp_path)

        assert mgr.create_script("test_script") is True
        mgr.scan()
        info = mgr.get_script("test_script")
        assert info is not None
        assert info.name == "test_script"

    def test_duplicate_create_fails(self, tmp_path, monkeypatch):
        mgr = ScriptManager()
        monkeypatch.setattr(type(mgr), "scripts_dir", tmp_path)
        mgr.create_script("dup")
        assert mgr.create_script("dup") is False

    def test_delete(self, tmp_path, monkeypatch):
        mgr = ScriptManager()
        monkeypatch.setattr(type(mgr), "scripts_dir", tmp_path)
        mgr.create_script("del_me")
        mgr.scan()
        assert mgr.delete_script("del_me") is True
        assert mgr.get_script("del_me") is None

    def test_list_scripts(self, tmp_path, monkeypatch):
        mgr = ScriptManager()
        monkeypatch.setattr(type(mgr), "scripts_dir", tmp_path)
        mgr.create_script("a")
        mgr.create_script("b")
        mgr.scan()
        names = [s.name for s in mgr.list_scripts()]
        assert "a" in names
        assert "b" in names