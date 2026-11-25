"""Regression tests for issue #207: Lua sandbox, timeout and command confirmation."""

from __future__ import annotations

import threading
import time

import pytest

from atbcmder.scripting.dc_api import DCApi
from atbcmder.scripting.lua_engine import (
    LuaEngine,
    ScriptCancelledError,
    ScriptTimeoutError,
)

needs_lupa = pytest.mark.skipif(not LuaEngine.is_available(), reason="lupa not installed")


# --- timeout -----------------------------------------------------------------

@needs_lupa
def test_infinite_loop_is_interrupted() -> None:
    engine = LuaEngine()
    start = time.monotonic()
    with pytest.raises(ScriptTimeoutError):
        engine.execute("while true do end", timeout=0.3)
    assert time.monotonic() - start < 5


@needs_lupa
def test_pcall_cannot_swallow_timeout() -> None:
    engine = LuaEngine()
    src = "while true do pcall(function() while true do end end) end"
    with pytest.raises(ScriptTimeoutError):
        engine.execute(src, timeout=0.3)


@needs_lupa
def test_xpcall_cannot_swallow_timeout() -> None:
    engine = LuaEngine()
    src = "while true do xpcall(function() while true do end end, function(e) return e end) end"
    with pytest.raises(ScriptTimeoutError):
        engine.execute(src, timeout=0.3)


@needs_lupa
def test_coroutine_loop_is_interrupted() -> None:
    engine = LuaEngine()
    src = "while true do coroutine.resume(coroutine.create(function() while true do end end)) end"
    with pytest.raises(ScriptTimeoutError):
        engine.execute(src, timeout=0.3)


@needs_lupa
def test_call_function_honours_timeout() -> None:
    engine = LuaEngine()
    engine.execute("function Spin() while true do end end")
    with pytest.raises(ScriptTimeoutError):
        engine.call_function("Spin", timeout=0.3)


@needs_lupa
def test_engine_reusable_after_timeout() -> None:
    engine = LuaEngine()
    with pytest.raises(ScriptTimeoutError):
        engine.execute("while true do end", timeout=0.2)
    assert engine.execute("return 1 + 2") == 3


@needs_lupa
def test_cancel_from_other_thread() -> None:
    engine = LuaEngine()
    threading.Timer(0.2, engine.cancel).start()
    with pytest.raises(ScriptCancelledError):
        engine.execute("while true do end", timeout=0)


@needs_lupa
def test_normal_pcall_still_works() -> None:
    engine = LuaEngine()
    ok, msg = engine.execute("return pcall(error, 'boom', 0)")
    assert ok is False and msg == "boom"


# --- sandbox -----------------------------------------------------------------

@needs_lupa
@pytest.mark.parametrize(
    "name", ["python", "load", "loadstring", "loadfile", "dofile", "require",
             "package", "debug", "io", "os", "collectgarbage"],
)
def test_dangerous_global_removed(name: str) -> None:
    assert LuaEngine().execute(f"return {name} == nil") is True


@needs_lupa
def test_os_execute_unreachable() -> None:
    ok, _ = LuaEngine().execute("return pcall(function() return os.execute('true') end)")
    assert ok is False


@needs_lupa
def test_python_attribute_escape_blocked() -> None:
    engine = LuaEngine()
    ok, _ = engine.execute("return pcall(function() return DC.GetCurrentPath.__self__ end)")
    assert ok is False


@needs_lupa
def test_selected_files_is_lua_table() -> None:
    api = DCApi()
    api._selected_files = ["/a", "/b"]
    assert LuaEngine(api).execute("local t = DC.GetSelectedFiles(); return #t, t[2]") == (2, "/b")


@needs_lupa
def test_run_command_denied_without_confirmer() -> None:
    assert LuaEngine().execute("return DC.RunCommand('true')") == -1


# --- command confirmation (no lupa needed) ------------------------------------

def test_run_command_requires_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr("subprocess.run", lambda *a, **k: calls.append(a[0]))
    assert DCApi().run_command("echo hi") == -1
    assert DCApi(confirm_command=lambda c: False).run_command("echo hi") == -1
    assert calls == []


def test_run_command_runs_when_confirmed() -> None:
    asked: list[str] = []
    api = DCApi(confirm_command=lambda c: asked.append(c) or True)
    assert api.run_command("exit 3") == 3
    assert asked == ["exit 3"]


def test_execute_on_terminal_requires_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(
        "atbcmder.platform.terminal.open_terminal_and_run", lambda c: called.append(c) or True,
        raising=False,
    )
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: called.append(a[0]))
    assert DCApi().execute_on_terminal("ls") == -1
    assert called == []


def test_confirmer_exception_denies(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_c: str) -> bool:
        raise RuntimeError("x")
    assert DCApi(confirm_command=boom).run_command("true") == -1


# --- scripts directory ---------------------------------------------------------

def test_scripts_dir_under_config_directory(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.scripting import script_manager

    monkeypatch.setattr(script_manager, "config_directory", lambda: tmp_path)
    assert script_manager.ScriptManager().scripts_dir == tmp_path / "scripts"
    assert (tmp_path / "scripts").is_dir()


@needs_lupa
def test_coroutine_wrap_loop_is_interrupted() -> None:
    engine = LuaEngine()
    with pytest.raises(ScriptTimeoutError):
        engine.execute("coroutine.wrap(function() while true do end end)()", timeout=0.3)


@needs_lupa
def test_coroutine_wrap_still_yields_values() -> None:
    src = "local g = coroutine.wrap(function() coroutine.yield(1); return 2 end); return g(), g()"
    assert LuaEngine().execute(src) == (1, 2)
