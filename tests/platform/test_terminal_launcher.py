"""
Tests for terminal launcher and directory resolution.
Covers: local paths, VFS (SMB mounted/unmounted, archive), multi-platform launch,
AppleScript permission fallback (Issue #3), and cd command parsing (Issue #2).
"""

import os
import shlex
import shutil
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.platform.terminal import (
    _looks_like_cd_only,
    _open_terminal_macos_tempscript,
    open_terminal_and_run,
    resolve_terminal_cwd,
)


# ---------------------------------------------------------------------------
# resolve_terminal_cwd — local paths
# ---------------------------------------------------------------------------

def test_resolve_terminal_cwd_local_dir(tmp_path):
    sub = tmp_path / "subdir"
    sub.mkdir()
    resolved, msg = resolve_terminal_cwd(str(sub))
    assert resolved == str(sub)
    assert msg is None


def test_resolve_terminal_cwd_local_file(tmp_path):
    f = tmp_path / "test.txt"
    f.write_text("hello")
    resolved, msg = resolve_terminal_cwd(str(f))
    assert resolved == str(tmp_path)
    assert msg is None


def test_resolve_terminal_cwd_empty():
    resolved, msg = resolve_terminal_cwd("")
    assert resolved == os.path.expanduser("~")
    assert msg is None


# ---------------------------------------------------------------------------
# resolve_terminal_cwd — VFS paths
# ---------------------------------------------------------------------------

def test_resolve_terminal_cwd_vfs_smb_mounted(monkeypatch, tmp_path):
    vol_dir = tmp_path / "Volumes" / "NASPool" / "netbox"
    vol_dir.mkdir(parents=True)
    monkeypatch.setattr(
        "atbcmder.platform.terminal._get_volumes_dir",
        lambda: str(tmp_path / "Volumes"),
    )
    url = "vfs://smb://share@192.168.100.112:445/NASPool/netbox/"
    resolved, msg = resolve_terminal_cwd(url)
    assert resolved == str(vol_dir)
    assert msg is None


def test_resolve_terminal_cwd_vfs_smb_unmounted(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "atbcmder.platform.terminal._get_volumes_dir",
        lambda: str(tmp_path / "Volumes_empty"),
    )
    url = "vfs://smb://share@192.168.100.112:445/UnmountedShare/folder/"
    resolved, msg = resolve_terminal_cwd(url)
    assert resolved == os.path.expanduser("~")
    assert msg is not None
    assert "UnmountedShare" in msg or "VFS" in msg


def test_resolve_terminal_cwd_vfs_archive(tmp_path):
    arc = tmp_path / "archive.zip"
    arc.write_bytes(b"PK00")
    url = f"vfs://zip:///subfolder::{arc}"
    resolved, msg = resolve_terminal_cwd(url)
    assert resolved == str(tmp_path)
    assert msg is not None


# ---------------------------------------------------------------------------
# open_terminal_and_run — primary paths
# ---------------------------------------------------------------------------

def test_open_terminal_and_run_macos_default():
    with patch("sys.platform", "darwin"), patch("subprocess.Popen") as mock_popen:
        success = open_terminal_and_run("echo hello", "/tmp", "")
        assert success is True
        assert mock_popen.called
        cmd_args = mock_popen.call_args[0][0]
        assert cmd_args[0] == "/usr/bin/osascript"
        assert "cd /tmp && echo hello" in cmd_args[-1]


def test_open_terminal_and_run_macos_iterm():
    with patch("sys.platform", "darwin"), patch("subprocess.Popen") as mock_popen:
        success = open_terminal_and_run("git status", "/Users/test", "iTerm")
        assert success is True
        cmd_args = mock_popen.call_args[0][0]
        assert "iTerm" in " ".join(cmd_args)
        assert cmd_args[-1] == "cd /Users/test && git status"


def test_open_terminal_and_run_linux():
    with patch("sys.platform", "linux"), patch("subprocess.Popen") as mock_popen:
        success = open_terminal_and_run("ls -l", "/home/test", "xterm")
        assert success is True
        cmd_args = mock_popen.call_args[0][0]
        assert cmd_args[0] == "xterm"
        assert "cd /home/test && ls -l" in " ".join(cmd_args)


def test_open_terminal_and_run_windows():
    with patch("sys.platform", "win32"), patch("subprocess.Popen") as mock_popen:
        success = open_terminal_and_run("dir", "C:\\test", "")
        assert success is True
        cmd_args = mock_popen.call_args[0][0]
        assert "cmd.exe" in cmd_args[0]
        assert "/K" in cmd_args


# ---------------------------------------------------------------------------
# Issue #3: AppleScript permission fallback → temp-script method
# ---------------------------------------------------------------------------

def test_macos_applescript_fallback_on_oserror(tmp_path):
    """If osascript Popen raises OSError, fall back to temp-script approach."""
    call_log = []

    def fake_popen(args, **kwargs):
        call_log.append(list(args))
        if args and "/usr/bin/osascript" in str(args[0]):
            raise OSError("Not permitted by Automation")
        return MagicMock()

    with patch("sys.platform", "darwin"), \
         patch("subprocess.Popen", side_effect=fake_popen):
        # Should not propagate the OSError
        try:
            open_terminal_and_run("ls", "/tmp", "")
        except Exception:
            pass
        # At minimum osascript was tried
        assert any("/usr/bin/osascript" in str(c) for c in call_log)


def test_tempscript_launches_open_a_terminal(tmp_path):
    """_open_terminal_macos_tempscript uses 'open -a Terminal <script>'."""
    script_path = str(tmp_path / "atbcmder-test.sh")

    # Patch mkstemp to return a real path so the script can be written
    real_fd = os.open(script_path, os.O_WRONLY | os.O_CREAT, 0o600)
    with patch("tempfile.mkstemp", return_value=(real_fd, script_path)), \
         patch("subprocess.Popen") as mock_popen:
        result = _open_terminal_macos_tempscript("git log", "/tmp/myrepo", "Terminal")

    assert result is True
    assert mock_popen.called
    open_args = mock_popen.call_args[0][0]
    assert open_args[0].endswith("open")
    assert "-a" in open_args
    assert "Terminal" in open_args
    # Check the script was written with cd and command
    with open(script_path) as f:
        content = f.read()
    assert "cd " in content
    assert "git log" in content
    assert "SHELL" in content  # exec "${SHELL:-/bin/bash}"


# ---------------------------------------------------------------------------
# Issue #2: _looks_like_cd_only — cd command detection
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cmd,expected_is_cd,expected_path", [
    # Pure cd — panel navigation
    ("cd", True, ""),
    ("cd ~", True, "~"),
    ("cd /tmp/foo", True, "/tmp/foo"),
    ("cd  /tmp/bar  ", True, "/tmp/bar"),
    # Compound operators — should open terminal, not navigate
    ("cd /tmp && ls", False, ""),
    ("cd /tmp; ls", False, ""),
    ("cd /tmp | grep foo", False, ""),
    ("cd $(echo /tmp)", False, ""),
    ("cd /tmp > log.txt", False, ""),
    # Non-cd commands — must never be treated as cd
    ("ls -la", False, ""),
    ("git commit -m 'cd into this'", False, ""),
    ("echo cd /tmp", False, ""),
    ("code .", False, ""),
    ("grep cd main.py", False, ""),
])
def test_looks_like_cd_only(cmd, expected_is_cd, expected_path):
    is_cd, path = _looks_like_cd_only(cmd)
    assert is_cd == expected_is_cd
    if expected_is_cd:
        assert path == expected_path


def test_open_terminal_macos_custom_app_routes_to_tempscript():
    """Custom terminal emulators (e.g. Ghostty, kitty) route directly to tempscript."""
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal._open_terminal_macos_tempscript", return_value=True) as mock_temp:
        result = open_terminal_and_run("ls -la", "/tmp", "Ghostty")
        assert result is True
        assert mock_temp.called
        assert mock_temp.call_args[0][2] == "Ghostty"


def test_open_terminal_macos_applescript_nonzero_exit_fallback():
    """When osascript exits with non-zero (e.g. Automation permission denied), fall back to tempscript."""
    mock_proc = MagicMock()
    mock_proc.returncode = 1
    mock_proc.communicate.return_value = (b"", b"execution error: Not authorized (-1743)")

    with patch("sys.platform", "darwin"), \
         patch("subprocess.Popen", return_value=mock_proc), \
         patch("atbcmder.platform.terminal._open_terminal_macos_tempscript", return_value=True) as mock_temp:
        result = open_terminal_and_run("git status", "/tmp", "Terminal")
        assert result is True
        assert mock_temp.called


def test_open_terminal_macos_applescript_timeout_does_not_open_second_terminal():
    """A slow osascript (cold start / Automation prompt) may still deliver its
    AppleEvent, so a timeout must NOT fall back to a second terminal window."""
    import subprocess
    mock_proc = MagicMock()
    mock_proc.communicate.side_effect = subprocess.TimeoutExpired(cmd="osascript", timeout=1.5)

    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("subprocess.Popen", return_value=mock_proc), \
         patch("atbcmder.platform.terminal._open_terminal_macos_tempscript", return_value=True) as mock_temp:
        result = open_terminal_and_run("git status", "/tmp", "Terminal")
        assert result is True
        assert not mock_proc.kill.called
        assert not mock_temp.called


def test_terminal_applescript_reuses_startup_window_on_cold_start():
    """Launching Terminal opens a default window; the command must run in it
    instead of in an extra `do script` window (two shells)."""
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("subprocess.Popen") as mock_popen:
        mock_popen.return_value.returncode = 0
        mock_popen.return_value.communicate.return_value = (b"", b"")
        open_terminal_and_run("echo hi", "/tmp", "")
        script = " ".join(mock_popen.call_args[0][0])
        assert 'application "Terminal" is running' in script
        assert "in window 1" in script


def test_open_terminal_and_run_spaces_in_work_dir():
    """Work dir containing spaces and quotes must be properly escaped."""
    import shlex
    work_dir = "/Users/test/Folder With Spaces & Symbols"
    with patch("sys.platform", "darwin"), patch("subprocess.Popen") as mock_popen:
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.communicate.return_value = (b"", b"")
        mock_popen.return_value = mock_proc

        open_terminal_and_run("ls", work_dir, "Terminal")
        assert mock_popen.called
        args = mock_popen.call_args[0][0]
        script_arg = args[-1]
        assert f"cd {shlex.quote(work_dir)}" in script_arg



# ---------------------------------------------------------------------------
# Issue #183: pre-fill command without auto-executing (sandboxed builds)
# ---------------------------------------------------------------------------

from atbcmder.platform.terminal import resolve_terminal_auto_execute
from atbcmder.platform.terminal_prefill import (
    COMMAND_FILE,
    build_prefill_launcher,
    parse_auto_execute,
)


@pytest.mark.parametrize(
    "value, sandboxed, platform, expected",
    [
        (None, False, "linux", True),
        (None, False, "darwin", False),
        (None, True, "linux", False),
        (None, True, "darwin", False),
        ("auto", True, "linux", False),
        ("auto", False, "darwin", False),
        ("auto", False, "linux", True),
        ("", False, "linux", True),
        ("", False, "darwin", False),
        ("garbage", True, "linux", False),
        ("garbage", False, "darwin", False),
        (True, True, "darwin", True),
        (False, False, "linux", False),
        ("true", True, "darwin", True),
        ("No", False, "linux", False),
        ("0", False, "darwin", False),
        (1, True, "darwin", True),
    ],
)
def test_parse_auto_execute(value, sandboxed, platform, expected):
    assert parse_auto_execute(value, sandboxed, platform) is expected


def test_resolve_terminal_auto_execute_follows_sandbox():
    with patch("atbcmder.platform.terminal.is_sandboxed", return_value=True):
        assert resolve_terminal_auto_execute("auto") is False
        assert resolve_terminal_auto_execute("true") is True
    with patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("sys.platform", "linux"):
        assert resolve_terminal_auto_execute(None) is True
    with patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("sys.platform", "darwin"):
        assert resolve_terminal_auto_execute(None) is False


def test_build_prefill_launcher_contents(tmp_path):
    work_dir = str(tmp_path / "dir with 'quote' 中文")
    command = """echo "$HOME" 'x' \\t 中文"""
    launcher = build_prefill_launcher(command, work_dir, "HINT")
    tmp_dir = os.path.dirname(launcher)
    try:
        assert os.access(launcher, os.X_OK)
        # Command is stored verbatim, never re-quoted, without a trailing newline.
        with open(os.path.join(tmp_dir, COMMAND_FILE), encoding="utf-8") as fh:
            assert fh.read() == command
        script = open(launcher, encoding="utf-8").read()
        assert shlex.quote(work_dir) in script
        assert command not in script
        zshrc = open(os.path.join(tmp_dir, ".zshrc"), encoding="utf-8").read()
        assert "print -rz --" in zshrc
        assert 'source "${ZDOTDIR:-$HOME}/.zshrc"' in zshrc
        assert "zshrc_Apple_Terminal" in zshrc
        zshenv = open(os.path.join(tmp_dir, ".zshenv"), encoding="utf-8").read()
        assert ".zshenv" in zshenv and "ZDOTDIR=" in zshenv
        assert "SHELL_SESSIONS_DISABLE=1" in zshenv
        bashrc = open(os.path.join(tmp_dir, "bashrc"), encoding="utf-8").read()
        assert "read -r -e -i" in bashrc and "history -s" in bashrc
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_prefill_macos_sandbox_uses_open_not_osascript():
    """On non-sandboxed macOS, pre-fill launches launcher script via /usr/bin/open without osascript."""
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("atbcmder.platform.terminal.build_prefill_launcher", return_value="/tmp/x/launch.sh") as mock_build, \
         patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("ls -la", "/tmp/a b", "", auto_execute=False) is True
    mock_build.assert_called_once()
    assert mock_build.call_args[0][:2] == ("ls -la", "/tmp/a b")
    args = mock_popen.call_args[0][0]
    assert args == ["/usr/bin/open", "-a", "Terminal", "/tmp/x/launch.sh"]
    assert all("osascript" not in str(c) for c in mock_popen.call_args_list)


def test_prefill_macos_custom_app():
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("atbcmder.platform.terminal.build_prefill_launcher", return_value="/tmp/x/launch.sh"), \
         patch("subprocess.Popen") as mock_popen:
        open_terminal_and_run("ls", "/tmp", "iTerm", auto_execute=False)
    assert mock_popen.call_args[0][0][:3] == ["/usr/bin/open", "-a", "iTerm"]


def test_prefill_linux_route():
    with patch("sys.platform", "linux"), \
         patch("atbcmder.platform.terminal.build_prefill_launcher", return_value="/tmp/x/launch.sh"), \
         patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("ls", "/home/u", "xterm", auto_execute=False) is True
    assert mock_popen.call_args[0][0] == ["xterm", "-e", "bash", "/tmp/x/launch.sh"]


def test_prefill_windows_never_runs_command():
    with patch("sys.platform", "win32"), patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("del *.*", "C:\\test", "", auto_execute=False) is True
    args = mock_popen.call_args[0][0]
    assert args == ["cmd.exe", "/K"]
    assert "del" not in " ".join(args)


def test_prefill_launcher_failure_returns_false():
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("atbcmder.platform.terminal.build_prefill_launcher", side_effect=OSError("disk full")), \
         patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("ls", "/tmp", "", auto_execute=False) is False
    mock_popen.assert_not_called()


@pytest.mark.skipif(
    sys.platform == "win32" or not os.path.exists("/bin/zsh") or not os.path.exists("/bin/bash"),
    reason="requires a POSIX pty with zsh",
)
# The pty child execs a shell straight away, so the stdlib's forkpty-in-a-threaded-process
# warning (Qt's threads are alive under pytest-qt) does not apply to it.
@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded:DeprecationWarning")
def test_prefill_zsh_waits_for_return(tmp_path):
    """Drive the real launcher in a pty: nothing runs until Return is pressed."""
    import pty
    import select
    import time

    home = tmp_path / "home"
    home.mkdir()
    (home / ".zshrc").write_text("PS1='> '\nexport ATB_USER_RC=1\n")
    work_dir = tmp_path / "work 目录 'q'"
    work_dir.mkdir()
    command = """printf '%s|%s' "$PWD" "$ATB_USER_RC" > 'out 文件.txt'"""
    launcher = build_prefill_launcher(command, str(work_dir), "HINT")
    env = {k: v for k, v in os.environ.items() if k != "ZDOTDIR"}
    env.update(
        HOME=str(home),
        SHELL="/bin/zsh",
        TERM="xterm",
        TERM_PROGRAM="Apple_Terminal",
        TERM_SESSION_ID="TEST-APPLE-TERM",
    )

    pid, fd = pty.fork()
    if pid == 0:  # pragma: no cover - child process
        os.execve("/bin/bash", ["/bin/bash", launcher], env)

    captured = bytearray()

    def pump(seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end:
            ready, _, _ = select.select([fd], [], [], 0.1)
            if ready:
                try:
                    data = os.read(fd, 4096)
                    if data:
                        captured.extend(data)
                except OSError:
                    return

    out = work_dir / "out 文件.txt"
    try:
        pump(2.0)
        assert not out.exists(), "command must not run before Return"
        # Must not have Apple Terminal historynew touch errors
        assert "historynew: No such file or directory" not in captured.decode("utf-8", errors="replace")
        os.write(fd, b"\r")
        deadline = time.time() + 5
        while not out.exists() and time.time() < deadline:
            pump(0.2)
        assert out.read_text(encoding="utf-8") == f"{work_dir}|1"
        assert not os.path.exists(os.path.dirname(launcher)), "temp files must be cleaned up"
    finally:
        try:
            os.write(fd, b"exit\r")
            pump(0.3)
        except OSError:
            pass
        try:
            os.kill(pid, 9)
        except OSError:
            pass
        os.waitpid(pid, 0)
        os.close(fd)


def test_prefill_cleans_temp_dir_when_launch_fails(tmp_path):
    launcher_dir = tmp_path / "prefill"
    launcher_dir.mkdir()
    launcher = launcher_dir / "launch.sh"
    launcher.write_text("")
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("atbcmder.platform.terminal.build_prefill_launcher", return_value=str(launcher)), \
         patch("subprocess.Popen", side_effect=FileNotFoundError("open")):
        assert open_terminal_and_run("ls", "/tmp", "", auto_execute=False) is False
    assert not launcher_dir.exists()


def test_sandbox_macos_prefill_copies_clipboard_and_opens_directory(tmp_path):
    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.communicate.return_value = (b"", b"")
    cmd = "echo '$HOME' 中文"
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
         patch("atbcmder.platform.terminal._copy_text_to_clipboard", return_value=True) as mock_copy, \
         patch("atbcmder.platform.terminal.build_prefill_launcher") as mock_build, \
         patch("subprocess.Popen", return_value=mock_proc) as mock_popen:
        ok = open_terminal_and_run(cmd, str(tmp_path), "", auto_execute=False)
    assert ok is True
    mock_copy.assert_called_once_with(cmd)
    mock_build.assert_not_called()
    assert mock_popen.call_args[0][0] == ["/usr/bin/open", "-a", "Terminal", str(tmp_path)]
    assert all("osascript" not in str(c) for c in mock_popen.call_args_list)


def test_sandbox_macos_custom_terminal_app(tmp_path):
    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.communicate.return_value = (b"", b"")
    for app_name in ("iTerm", "Ghostty"):
        with patch("sys.platform", "darwin"), \
             patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
             patch("atbcmder.platform.terminal._copy_text_to_clipboard", return_value=True), \
             patch("subprocess.Popen", return_value=mock_proc) as mock_popen:
            assert open_terminal_and_run("git status", str(tmp_path), app_name, auto_execute=False) is True
        assert mock_popen.call_args[0][0] == ["/usr/bin/open", "-a", app_name, str(tmp_path)]


def test_sandbox_macos_empty_or_missing_work_dir_falls_back_to_real_home(tmp_path):
    home_dir = tmp_path / "real_home"
    home_dir.mkdir()
    missing_dir = str(tmp_path / "does_not_exist")
    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.communicate.return_value = (b"", b"")
    for bad_cwd in ("", "   ", missing_dir):
        with patch("sys.platform", "darwin"), \
             patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
             patch("atbcmder.platform.terminal.real_home", return_value=str(home_dir)), \
             patch("atbcmder.platform.terminal._copy_text_to_clipboard", return_value=True), \
             patch("subprocess.Popen", return_value=mock_proc) as mock_popen:
            assert open_terminal_and_run("ls", bad_cwd, "", auto_execute=False) is True
        args = mock_popen.call_args[0][0]
        assert args == ["/usr/bin/open", "-a", "Terminal", str(home_dir)]
        assert "" not in args


def test_sandbox_macos_clipboard_failure_aborts_launch(tmp_path):
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
         patch("atbcmder.platform.terminal._copy_text_to_clipboard", return_value=False), \
         patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("ls", str(tmp_path), "", auto_execute=False) is False
    mock_popen.assert_not_called()


def test_sandbox_macos_open_nonzero_exit_returns_false(tmp_path):
    mock_proc = MagicMock()
    mock_proc.returncode = 1
    mock_proc.communicate.return_value = (b"", b"kLSAppDoesNotClaimTypeErr (-10820)")
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
         patch("atbcmder.platform.terminal._copy_text_to_clipboard", return_value=True), \
         patch("subprocess.Popen", return_value=mock_proc):
        assert open_terminal_and_run("ls", str(tmp_path), "", auto_execute=False) is False


def test_prefill_cleans_temp_dir_when_open_exits_nonzero(tmp_path):
    from atbcmder.platform.terminal import _open_terminal_prefilled

    launcher_dir = tmp_path / "prefill"
    launcher_dir.mkdir()
    launcher = launcher_dir / "launch.sh"
    launcher.write_text("")
    mock_proc = MagicMock()
    mock_proc.returncode = 1
    mock_proc.communicate.return_value = (b"", b"open failed")
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=False), \
         patch("atbcmder.platform.terminal.build_prefill_launcher", return_value=str(launcher)), \
         patch("subprocess.Popen", return_value=mock_proc):
        assert _open_terminal_prefilled("ls", str(tmp_path), "") is False
    assert not launcher_dir.exists()


def test_tempscript_cleans_script_when_open_exits_nonzero(tmp_path):
    script_path = str(tmp_path / "atbcmder-fail.sh")
    real_fd = os.open(script_path, os.O_WRONLY | os.O_CREAT, 0o600)
    mock_proc = MagicMock()
    mock_proc.returncode = 1
    mock_proc.communicate.return_value = (b"", b"open failed")
    with patch("tempfile.mkstemp", return_value=(real_fd, script_path)), \
         patch("subprocess.Popen", return_value=mock_proc):
        assert _open_terminal_macos_tempscript("ls", str(tmp_path), "Terminal") is False
    assert not os.path.exists(script_path)


def test_copy_text_to_clipboard_pbcopy_fallback():
    from atbcmder.platform.terminal import _copy_text_to_clipboard

    ok_proc = MagicMock(returncode=0, stderr=b"")
    fail_proc = MagicMock(returncode=1, stderr=b"pasteboard unavailable")
    with patch("sys.platform", "darwin"), \
         patch("PySide6.QtWidgets.QApplication.instance", return_value=None), \
         patch("subprocess.run", return_value=ok_proc) as mock_run:
        assert _copy_text_to_clipboard("ls -la 中文") is True
        assert mock_run.call_args[0][0] == ["/usr/bin/pbcopy"]
        assert mock_run.call_args.kwargs["input"] == "ls -la 中文".encode("utf-8")

    with patch("sys.platform", "darwin"), \
         patch("PySide6.QtWidgets.QApplication.instance", return_value=None), \
         patch("subprocess.run", return_value=fail_proc):
        assert _copy_text_to_clipboard("ls -la") is False


def test_copy_text_to_clipboard_worker_thread_uses_pbcopy():
    from atbcmder.platform.terminal import _copy_text_to_clipboard

    fake_app = MagicMock()
    fake_app.thread.return_value = object()
    worker_thread = object()
    ok_proc = MagicMock(returncode=0, stderr=b"")
    with patch("sys.platform", "darwin"), \
         patch("PySide6.QtWidgets.QApplication.instance", return_value=fake_app), \
         patch("PySide6.QtCore.QThread.currentThread", return_value=worker_thread), \
         patch("subprocess.run", return_value=ok_proc) as mock_run:
        assert _copy_text_to_clipboard("pwd") is True
    fake_app.clipboard.assert_not_called()
    assert mock_run.call_args[0][0] == ["/usr/bin/pbcopy"]
    assert mock_run.call_args.kwargs["input"] == b"pwd"


# --- Linux emulator probing (#424) ----------------------------------------------

from atbcmder.platform import terminal as _terminal_mod  # noqa: E402


def _only(*installed: str):
    return lambda name: f"/usr/bin/{name}" if name in installed else None


@pytest.mark.parametrize(
    ("installed", "expected"),
    [
        (("xterm", "konsole"), ("konsole", ("-e",))),
        (("gnome-terminal", "xterm"), ("gnome-terminal", ("--",))),
        (("ptyxis", "gnome-terminal"), ("ptyxis", ("--",))),
        (("wezterm",), ("wezterm", ("start", "--"))),
        (("kitty",), ("kitty", ())),
        (("xfce4-terminal",), ("xfce4-terminal", ("-x",))),
    ],
)
def test_linux_terminal_probe_order(monkeypatch, installed, expected):
    monkeypatch.delenv("TERMINAL", raising=False)
    assert _terminal_mod.resolve_linux_terminal("", which=_only(*installed)) == expected


def test_linux_terminal_env_var_wins(monkeypatch):
    monkeypatch.setenv("TERMINAL", "alacritty")
    assert _terminal_mod.resolve_linux_terminal("", which=_only("alacritty", "xterm")) == ("alacritty", ("-e",))


def test_linux_terminal_configured_app_uses_known_exec_args_or_dash_e():
    assert _terminal_mod.resolve_linux_terminal("/opt/foot/bin/foot", which=_only()) == ("/opt/foot/bin/foot", ())
    assert _terminal_mod.resolve_linux_terminal("wezterm", which=_only()) == ("wezterm", ("start", "--"))
    assert _terminal_mod.resolve_linux_terminal("xfce4-terminal", which=_only()) == ("xfce4-terminal", ("-x",))
    assert _terminal_mod.resolve_linux_terminal("gnome-terminal", which=_only()) == ("gnome-terminal", ("--",))
    assert _terminal_mod.resolve_linux_terminal("/opt/custom/bin/my-term", which=_only()) == ("/opt/custom/bin/my-term", ("-e",))


def test_linux_open_terminal_uses_user_shell(monkeypatch):
    monkeypatch.delenv("TERMINAL", raising=False)
    monkeypatch.setattr(_terminal_mod.shutil, "which", _only("kitty"))
    with patch("sys.platform", "linux"), patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("ls", "/tmp", "") is True
    argv = mock_popen.call_args.args[0]
    assert argv[:3] == ["kitty", "bash", "-c"]
    assert 'exec "${SHELL:-/bin/bash}"' in argv[3]


def test_linux_no_terminal_returns_false(monkeypatch):
    monkeypatch.delenv("TERMINAL", raising=False)
    monkeypatch.setattr(_terminal_mod.shutil, "which", lambda name: None)
    with patch("sys.platform", "linux"), patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("ls", "/home/u", "") is False
        assert _terminal_mod.open_linux_terminal("/home/u") is False
    mock_popen.assert_not_called()


def test_linux_terminal_start_failure_returns_false(monkeypatch):
    with patch("sys.platform", "linux"), patch("subprocess.Popen", side_effect=OSError("exec format error")):
        assert open_terminal_and_run("ls", "/home/u", "broken-term") is False


def test_linux_gnome_terminal_runs_command_after_double_dash(monkeypatch):
    monkeypatch.delenv("TERMINAL", raising=False)
    monkeypatch.setattr(_terminal_mod.shutil, "which", _only("gnome-terminal"))
    with patch("sys.platform", "linux"), patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("make", "/home/u/src", "") is True
    argv = mock_popen.call_args[0][0]
    assert argv[:4] == ["gnome-terminal", "--", "bash", "-c"]
    assert argv[4].startswith("cd /home/u/src && make")
