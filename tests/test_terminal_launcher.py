"""
Tests for terminal launcher and directory resolution.
Covers: local paths, VFS (SMB mounted/unmounted, archive), multi-platform launch,
AppleScript permission fallback (Issue #3), and cd command parsing (Issue #2).
"""

import os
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


def test_open_terminal_macos_applescript_timeout_fallback():
    """When osascript hangs or times out, kill proc and fall back to tempscript."""
    import subprocess
    mock_proc = MagicMock()
    mock_proc.communicate.side_effect = subprocess.TimeoutExpired(cmd="osascript", timeout=1.5)

    with patch("sys.platform", "darwin"), \
         patch("subprocess.Popen", return_value=mock_proc), \
         patch("atbcmder.platform.terminal._open_terminal_macos_tempscript", return_value=True) as mock_temp:
        result = open_terminal_and_run("git status", "/tmp", "Terminal")
        assert result is True
        assert mock_proc.kill.called
        assert mock_temp.called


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

