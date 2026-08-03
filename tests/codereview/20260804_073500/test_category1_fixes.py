"""
Category 1 Verification Tests: Critical Bugs, Security Risks & i18n Data Integrity.
Stored under timestamped directory tests/codereview/20260804_073500/ as required by audit workflow.
"""
import os
import pytest
from unittest.mock import MagicMock, patch

from atbcmder.core.cmd_registry import CommandRegistry
from atbcmder.core.elevation import MacOSElevator
from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.base_network import parse_vfs_url
from atbcmder.vfs.sftp_vfs import SFTPVFS
from atbcmder.core.file_ops import CopyMoveWorker, DeleteWorker


def test_command_registry_shortcut_map_population():
    registry = CommandRegistry()
    registry.register(
        "cm_test_cmd",
        callback=lambda: None,
        description="Test Command",
        default_shortcut="Ctrl+Alt+T"
    )
    cmd_info = registry.get_command_by_shortcut("Ctrl+Alt+T")
    assert cmd_info is not None
    assert cmd_info.id == "cm_test_cmd"

    registry.register_stub(
        "cm_stub_cmd",
        description="Stub Command",
        default_shortcuts=["Ctrl+Shift+X"]
    )
    stub_info = registry.get_command_by_shortcut("Ctrl+Shift+X")
    assert stub_info is not None
    assert stub_info.id == "cm_stub_cmd"


def test_elevation_applescript_escaping():
    mgr = MacOSElevator()
    with patch("subprocess.run") as mock_run:
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = "ok"
        mock_run.return_value.stderr = ""
        
        mgr.run_elevated(["echo", 'hello "world" \\ test'], description="Test Escaping")
        
        assert mock_run.called
        args, kwargs = mock_run.call_args
        applescript_arg = args[0][2]
        # Verify backslashes and double quotes are escaped for AppleScript
        assert '\\"' in applescript_arg
        assert '\\\\' in applescript_arg


def test_move_local_file_failure_prevents_unlink(tmp_path):
    src = tmp_path / "source.txt"
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    src.write_text("important data")

    worker = NetworkTransferWorker(
        sources=[str(src)],
        dest_dir=str(dest_dir),
        move=True
    )
    
    # Simulate cross-device link error on os.rename, and copy failure in _copy_file_chunked
    with patch("os.rename", side_effect=OSError("Cross-device link")):
        with patch.object(worker, "_copy_file_chunked", return_value=False):
            worker._transfer_local_to_local(str(src), str(dest_dir))
    
    # Source file MUST NOT be unlinked if copy failed
    assert src.exists()
    assert src.read_text() == "important data"


def test_sftp_host_key_security_policy():
    url = parse_vfs_url("vfs://sftp://user:pass@127.0.0.1:22/tmp")
    assert url is not None
    vfs = SFTPVFS(url)
    with patch("paramiko.SSHClient") as mock_ssh_cls:
        mock_ssh = MagicMock()
        mock_ssh_cls.return_value = mock_ssh
        mock_ssh.connect.side_effect = Exception("Connection refused")
        
        result = vfs.connect()
        assert result is False
        # Verify RejectPolicy is used instead of AutoAddPolicy
        assert mock_ssh.set_missing_host_key_policy.called
        import paramiko
        policy = mock_ssh.set_missing_host_key_policy.call_args[0][0]
        assert isinstance(policy, paramiko.RejectPolicy) or policy == paramiko.RejectPolicy
        # Verify close() was called on failure
        assert mock_ssh.close.called
