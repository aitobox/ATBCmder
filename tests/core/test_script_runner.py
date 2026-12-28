"""Issue #207: ScriptRunner runs Lua off the GUI thread and confirms commands on it."""

from __future__ import annotations

import threading

import pytest

from atbcmder.scripting.lua_engine import LuaEngine
from atbcmder.scripting.script_runner import ScriptRunner, _GuiConfirmer

needs_lupa = pytest.mark.skipif(not LuaEngine.is_available(), reason="lupa not installed")


@needs_lupa
def test_runner_returns_result(qtbot) -> None:
    runner = ScriptRunner("return 40 + 2")
    with qtbot.waitSignal(runner.finished_ok, timeout=5000) as blocker:
        runner.start()
    assert blocker.args == [42]
    runner.wait()


@needs_lupa
def test_runner_reports_timeout(qtbot) -> None:
    runner = ScriptRunner("while true do end", timeout=0.2)
    with qtbot.waitSignal(runner.failed, timeout=5000) as blocker:
        runner.start()
    assert "0.2" in blocker.args[0]
    runner.wait()


@needs_lupa
def test_runner_cancel(qtbot) -> None:
    runner = ScriptRunner("while true do end", timeout=0)
    with qtbot.waitSignal(runner.failed, timeout=5000):
        runner.start()
        qtbot.wait(100)
        runner.cancel()
    runner.wait()


@needs_lupa
def test_runner_confirms_on_gui_thread(qtbot) -> None:
    threads: list[threading.Thread] = []

    def confirm(command: str) -> bool:
        threads.append(threading.current_thread())
        return False

    runner = ScriptRunner("return DC.RunCommand('true')", confirm=confirm)
    with qtbot.waitSignal(runner.finished_ok, timeout=5000) as blocker:
        runner.start()
    assert blocker.args == [-1]
    assert threads == [threading.main_thread()]
    runner.wait()


def test_confirmer_cancel_releases_waiting_worker(qtbot) -> None:
    confirmer = _GuiConfirmer(lambda c: True)
    results: list[bool] = []
    worker = threading.Thread(target=lambda: results.append(confirmer.confirm("ls")))
    confirmer.cancel()
    worker.start()
    worker.join(2)
    assert results == [False]


def test_confirmer_exception_denies(qtbot) -> None:
    def boom(_c: str) -> bool:
        raise RuntimeError("x")

    confirmer = _GuiConfirmer(boom)
    results: list[bool] = []
    worker = threading.Thread(target=lambda: results.append(confirmer.confirm("ls")))
    worker.start()
    qtbot.waitUntil(lambda: bool(results), timeout=2000)
    assert results == [False]


def test_ask_user_to_run_command_uses_active_modal_as_default_parent(qtbot, monkeypatch) -> None:
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
    from atbcmder.scripting.script_runner import ask_user_to_run_command

    modal = QDialog()
    qtbot.addWidget(modal)
    seen: list[object] = []

    def _fake_warning(parent, *_a, **_kw):
        seen.append(parent)
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: modal))
    monkeypatch.setattr(QMessageBox, "warning", _fake_warning)

    assert ask_user_to_run_command("echo hi") is False
    assert seen == [modal]
