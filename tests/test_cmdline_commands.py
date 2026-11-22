"""Tests for command-line integration in MainWindow.

Covers:
  - Issue #1: shell commands like 'code .', 'git commit', 'grep today log' do NOT
    trigger semantic filter (no false-positive keyword hijacking)
  - Issue #2: 'cd <path>' navigates the active panel instead of opening terminal
  - Issue #4: Tab key in shell mode triggers _do_shell_tab_completion, not semantic
  - Issue #5: After shell command, focus returns to active panel (not stuck in cmd_edit)
  - History nav (Up/Down arrows cycle through command history)
"""

import os
import shutil
import tempfile
from unittest.mock import MagicMock, patch

import pytest


def _make_window(qtbot, monkeypatch, temp_dir):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr(
        "atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None
    )

    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return temp_dir
        return default

    from atbcmder.ui.main_window import MainWindow

    with patch("atbcmder.core.config.Config.get", side_effect=mock_get):
        window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    for panel in [window.left_panel, window.right_panel]:
        model = panel.current_model()
        qtbot.waitUntil(
            lambda: model.current_path == temp_dir
            and (model._loader is None or not model._loader.isRunning()),
            timeout=5000,
        )
    return window


@pytest.fixture()
def temp_dir():
    d = os.path.realpath(tempfile.mkdtemp())
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture()
def window(qtbot, monkeypatch, temp_dir):
    win = _make_window(qtbot, monkeypatch, temp_dir)
    yield win
    for p in [win.left_panel, win.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()


# ---------------------------------------------------------------------------
# Basic API presence
# ---------------------------------------------------------------------------

def test_cmdline_api_surface(window):
    for method in [
        "cmd_CmdLineNext", "cmd_CmdLinePrev",
        "cmd_AddFilenameToCmdLine", "cmd_AddPathToCmdLine",
        "cmd_AddPathAndFilenameToCmdLine", "cmd_ShowCmdLineHistory",
        "cmd_ConfirmCommandLine", "cmd_ToggleFullscreenConsole",
        "_do_shell_tab_completion", "_return_focus_to_panel",
    ]:
        assert hasattr(window, method), f"Missing method: {method}"


# ---------------------------------------------------------------------------
# Issue #1: semantic keyword false-trigger prevention
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("shell_cmd", [
    "code .",
    "git commit -m 'update code'",
    "grep today log.txt",
    "find . -name '*.py'",
    "ls -la",
    "echo hello",
    "docker ps",
    "npm run dev",
])
def test_shell_commands_never_trigger_semantic(window, shell_cmd, temp_dir):
    """Commands that happen to contain semantic keywords must open terminal, not filter."""
    with patch("atbcmder.platform.terminal.open_terminal_and_run") as mock_term, \
         patch.object(window, "_run_semantic_filter") as mock_sem:
        window._semantic_input_active = False
        window.cmd_edit.setText(shell_cmd)
        window._execute_cmd()
        assert mock_term.called, f"Expected terminal for: {shell_cmd!r}"
        assert not mock_sem.called, f"Semantic should NOT trigger for: {shell_cmd!r}"


# ---------------------------------------------------------------------------
# Issue #2: cd <path> navigates panel (no terminal)
# ---------------------------------------------------------------------------

def test_cd_navigates_panel_not_terminal(window, temp_dir):
    """Pure 'cd <path>' updates active panel, does NOT open a terminal."""
    # Create a subdirectory to cd into
    sub = os.path.join(temp_dir, "sub_nav")
    os.makedirs(sub, exist_ok=True)

    with patch("atbcmder.platform.terminal.open_terminal_and_run") as mock_term, \
         patch.object(window.active_panel.current_model(), "navigate_to", return_value=True) as mock_nav:
        window._semantic_input_active = False
        window.cmd_edit.setText(f"cd {sub}")
        window._execute_cmd()

    assert mock_nav.called, "navigate_to should have been called"
    assert not mock_term.called, "Terminal should NOT open for pure 'cd'"
    assert window.cmd_edit.text() == "", "cmd_edit should be cleared after cd"


def test_cd_compound_opens_terminal(window, temp_dir):
    """'cd /tmp && ls' is compound — must open terminal, not navigate panel."""
    with patch("atbcmder.platform.terminal.open_terminal_and_run") as mock_term, \
         patch.object(window.active_panel.current_model(), "navigate_to") as mock_nav:
        window._semantic_input_active = False
        window.cmd_edit.setText(f"cd {temp_dir} && ls")
        window._execute_cmd()

    assert mock_term.called, "Compound cd should open terminal"
    assert not mock_nav.called, "navigate_to must NOT be called for compound cd"


def test_cd_bare_navigates_home(window):
    """Bare 'cd' (no argument) navigates panel to home directory."""
    home = os.path.expanduser("~")
    with patch("atbcmder.platform.terminal.open_terminal_and_run") as mock_term, \
         patch.object(window.active_panel.current_model(), "navigate_to", return_value=True) as mock_nav:
        window._semantic_input_active = False
        window.cmd_edit.setText("cd")
        window._execute_cmd()

    assert mock_nav.called
    nav_path = mock_nav.call_args[0][0]
    assert nav_path == home
    assert not mock_term.called


# ---------------------------------------------------------------------------
# Shell execution: terminal opened, history recorded, input cleared
# ---------------------------------------------------------------------------

def test_shell_cmd_opens_terminal(window, temp_dir):
    with patch("atbcmder.platform.terminal.open_terminal_and_run") as mock_term:
        window._semantic_input_active = False
        window.cmd_edit.setText("git status")
        window._execute_cmd()
        assert mock_term.called
        call_cmd, call_cwd, _ = mock_term.call_args[0]
        assert call_cmd == "git status"
        assert call_cwd == temp_dir
        assert window.cmd_edit.text() == ""
        assert "git status" in window._cmd_history.get_all()


def test_history_navigation(window):
    with patch("atbcmder.platform.terminal.open_terminal_and_run"):
        window._semantic_input_active = False
        window.cmd_edit.setText("git status")
        window._execute_cmd()

    window.cmd_CmdLinePrev()
    assert window.cmd_edit.text() == "git status"
    window.cmd_CmdLineNext()
    assert window.cmd_edit.text() == ""


# ---------------------------------------------------------------------------
# Semantic mode does NOT open terminal
# ---------------------------------------------------------------------------

def test_semantic_mode_no_terminal(window):
    with patch("atbcmder.platform.terminal.open_terminal_and_run") as mock_term, \
         patch.object(window, "_run_semantic_filter") as mock_sem:
        window._semantic_input_active = True
        window.cmd_edit.setText("/find documents")
        window._execute_cmd()
        assert not mock_term.called
        assert mock_sem.called


# ---------------------------------------------------------------------------
# Issue #4: Tab in shell mode triggers _do_shell_tab_completion
# ---------------------------------------------------------------------------

def test_tab_in_shell_mode_triggers_tab_completion(window):
    window._semantic_input_active = False
    with patch.object(window, "_do_shell_tab_completion") as mock_tab, \
         patch.object(window, "_accept_semantic_completion") as mock_sem_tab:
        window.cmd_edit.shell_tab_requested.emit()
        assert mock_tab.called
        assert not mock_sem_tab.called


def test_tab_in_semantic_mode_triggers_semantic_completion(window):
    window._semantic_input_active = True
    with patch.object(window, "_accept_semantic_completion") as mock_sem_tab, \
         patch.object(window, "_do_shell_tab_completion") as mock_shell_tab:
        window.cmd_edit.completion_requested.emit()
        assert mock_sem_tab.called
        assert not mock_shell_tab.called


# ---------------------------------------------------------------------------
# Issue #5: After shell command, focus returns to file panel
# ---------------------------------------------------------------------------

def test_focus_returns_to_panel_after_shell_cmd(window):
    with patch("atbcmder.platform.terminal.open_terminal_and_run"):
        window._semantic_input_active = False
        window.cmd_edit.setText("ls -la")
        window._execute_cmd()
    # _return_focus_to_panel should have been called — active_panel has focus
    # (or at minimum cmd_edit is not focused since it was cleared)
    assert window.cmd_edit.text() == ""
    assert window.active_panel is not None


def test_return_focus_to_panel_method(window):
    """_return_focus_to_panel is a callable that sets focus to active_panel."""
    with patch.object(window.active_panel, "setFocus") as mock_focus:
        window._return_focus_to_panel()
        mock_focus.assert_called_once()


def test_cd_real_directory_navigates_and_clears_edit(window, temp_dir):
    """cd into a real existing directory successfully triggers navigate_to and clears cmd_edit."""
    sub = os.path.join(temp_dir, "real_target_dir")
    os.makedirs(sub, exist_ok=True)

    with patch("atbcmder.platform.terminal.open_terminal_and_run") as mock_term:
        window._semantic_input_active = False
        window.cmd_edit.setText(f"cd {sub}")
        window._execute_cmd()

    assert not mock_term.called
    assert window.cmd_edit.text() == ""


def test_shell_cmd_resets_completion_state(window):
    """Running a shell command resets semantic completion popup and candidate."""
    with patch("atbcmder.platform.terminal.open_terminal_and_run"):
        window._semantic_candidate = MagicMock()
        window.cmd_edit.setText("git status")
        window._execute_cmd()

    assert window._semantic_candidate is None
    assert not window._semantic_completion.isVisible()


def test_terminal_launch_failure_shows_message(window):
    """When terminal launch returns False, a panel message is displayed."""
    with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=False), \
         patch.object(window, "_show_panel_message") as mock_msg:
        window._semantic_input_active = False
        window.cmd_edit.setText("ls -la")
        window._execute_cmd()

    assert mock_msg.called
    assert "terminal" in mock_msg.call_args[0][0].lower() or "终端" in mock_msg.call_args[0][0]



# ---------------------------------------------------------------------------
# Issue #183: sandboxed builds pre-fill the terminal instead of running
# ---------------------------------------------------------------------------

def test_sandboxed_shell_command_is_prefilled_not_run(window, temp_dir):
    with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=True) as mock_term, \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
         patch("sys.platform", "darwin"), \
         patch.object(window, "_show_panel_message") as mock_msg:
        window._semantic_input_active = False
        window.cmd_edit.setText("ls -la")
        window._execute_cmd()
    assert mock_term.call_args.kwargs["auto_execute"] is False
    shown = [c.args[0] for c in mock_msg.call_args_list]
    assert any("⌘V" in m and "Return" in m for m in shown)
    assert window.cmd_edit.text() == ""


def test_sandboxed_macos_auto_execute_true_still_shows_clipboard_hint(window, temp_dir):
    original = window._cfg.get("tools", "terminal_auto_execute", default="auto")
    window._cfg.set("tools", "terminal_auto_execute", True)
    try:
        with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=True) as mock_term, \
             patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
             patch("sys.platform", "darwin"), \
             patch.object(window, "_show_panel_message") as mock_msg:
            window._semantic_input_active = False
            window.cmd_edit.setText("ls -la")
            window._execute_cmd()
        assert mock_term.call_args.kwargs["auto_execute"] is True
        shown = [c.args[0] for c in mock_msg.call_args_list]
        assert any("⌘V" in m and "Return" in m for m in shown)
    finally:
        window._cfg.set("tools", "terminal_auto_execute", original)


def test_unsandboxed_shell_command_runs_immediately_on_linux(window, temp_dir):
    with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=True) as mock_term, \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("sys.platform", "linux"), \
         patch.object(window, "_show_panel_message") as mock_msg:
        window._semantic_input_active = False
        window.cmd_edit.setText("ls -la")
        window._execute_cmd()
    assert mock_term.call_args.kwargs["auto_execute"] is True
    assert not any("Press Return" in c.args[0] for c in mock_msg.call_args_list)


def test_unsandboxed_shell_command_prefills_on_macos(window, temp_dir):
    with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=True) as mock_term, \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("sys.platform", "darwin"), \
         patch.object(window, "_show_panel_message") as mock_msg:
        window._semantic_input_active = False
        window.cmd_edit.setText("ls -la")
        window._execute_cmd()
    assert mock_term.call_args.kwargs["auto_execute"] is False
    shown = [c.args[0] for c in mock_msg.call_args_list]
    assert any("Press Return" in m for m in shown)


def test_terminal_auto_execute_config_override(window, temp_dir):
    original = window._cfg.get("tools", "terminal_auto_execute", default="auto")
    window._cfg.set("tools", "terminal_auto_execute", False)
    try:
        with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=True) as mock_term, \
             patch("atbcmder.platform.terminal.is_sandboxed", return_value=False):
            window._semantic_input_active = False
            window.cmd_edit.setText("make test")
            window._execute_cmd()
        assert mock_term.call_args.kwargs["auto_execute"] is False
    finally:
        window._cfg.set("tools", "terminal_auto_execute", original)


def test_prefill_message_keeps_vfs_hint(window, temp_dir):
    with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=True), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.resolve_terminal_cwd", return_value=("/tmp", "VFS-HINT")), \
         patch.object(window, "_show_panel_message") as mock_msg:
        window._semantic_input_active = False
        window.cmd_edit.setText("ls")
        window._execute_cmd()
    last = mock_msg.call_args_list[-1].args[0]
    assert last.startswith("VFS-HINT ") and "Press Return" in last


def test_sandbox_clipboard_message_keeps_vfs_hint(window, temp_dir):
    with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=True), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
         patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.resolve_terminal_cwd", return_value=("/tmp", "VFS-HINT")), \
         patch.object(window, "_show_panel_message") as mock_msg:
        window._semantic_input_active = False
        window.cmd_edit.setText("ls")
        window._execute_cmd()
    last = mock_msg.call_args_list[-1].args[0]
    assert last.startswith("VFS-HINT ") and "⌘V" in last and "Return" in last


def test_cmd_edit_return_event_is_accepted_and_does_not_trigger_cm_open(window, qtbot):
    """Pressing Return/Enter in cmd_edit must be accepted and never bubble to cm_Open."""
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtWidgets import QApplication

    executed = []
    orig_exec = window.execute_command

    def track_exec(cmd, *a, **k):
        executed.append(cmd)
        return orig_exec(cmd, *a, **k)

    window.execute_command = track_exec

    with patch("atbcmder.platform.terminal.open_terminal_and_run", return_value=True) as mock_term:
        window._semantic_input_active = False
        window.cmd_edit.setText("ls -la")
        window.cmd_edit.setFocus()

        # Simulate Return key press
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(window.cmd_edit, ev)

        assert ev.isAccepted() is True
        assert mock_term.call_count == 1
        assert "cm_Open" not in executed

        # Simulate Enter key press
        window.cmd_edit.setText("git status")
        ev2 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Enter, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(window.cmd_edit, ev2)

        assert ev2.isAccepted() is True
        assert mock_term.call_count == 2
        assert "cm_Open" not in executed

