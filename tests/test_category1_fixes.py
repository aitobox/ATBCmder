"""
Tests for Category 1 Critical Bug Fixes:
- WindowsElevator metacharacter escaping
- SambaMounter credential sanitization in process arguments
- Config XML corruption backup mechanism
- CopyMoveWorker recursive single-file exception handling
- TextDiffer oversized file diff protection
"""

import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from atbcmder.core.elevation import WindowsElevator
from atbcmder.vfs.samba_mounter import SambaMounter
from atbcmder.core.config import Config, config_file_path
from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.differ import TextDiffer


def test_windows_elevator_quote_escaping():
    """Verify _quote escapes batch metacharacters like %, &, |, <, >, " to prevent command injection."""
    elevator = WindowsElevator()
    # Test argument containing space and quotes
    quoted = elevator._quote('file "with" space.txt')
    assert quoted == '"file ""with"" space.txt"'

    # Test argument containing percent and metacharacters
    quoted_meta = elevator._quote('test%name&whoami|dir<foo>bar.exe')
    assert quoted_meta == '"test%%name&whoami|dir<foo>bar.exe"'


from atbcmder.vfs.base_network import parse_vfs_url, VFSURL


@patch("atbcmder.vfs.samba_mounter.subprocess.run")
def test_samba_mounter_password_not_in_process_args(mock_run):
    """Verify mount_smbfs URL in process args does not contain cleartext password."""
    mock_run.return_value = MagicMock(returncode=0)
    url = VFSURL(scheme="smb", user="user", password="secret123", host="192.168.1.1", port=445, path="/share")
    mounter = SambaMounter(url, password="secret123")
    
    success = mounter.connect()
    assert success is True
    
    assert mock_run.called
    cmd_args = mock_run.call_args[0][0]
    smb_url = cmd_args[1]
    
    # Password must NOT be present in the URL string passed to process
    assert "secret123" not in smb_url
    assert "user@" in smb_url
    
    # Password must be passed securely via stdin
    stdin_input = mock_run.call_args[1].get("input")
    assert stdin_input == b"secret123\n"


def test_config_corrupt_xml_creates_backup(tmp_path, monkeypatch):
    """Verify corrupt XML config file creates a .bak backup file instead of silent data loss."""
    config_file = tmp_path / "atbcmder.xml"
    config_file.write_text("<invalid_xml_tag>corrupted", encoding="utf-8")
    
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", config_file)
    
    # Reset singleton instance
    Config._instance = None
    cfg = Config()
    
    # Verify backup files created
    bak_files = list(tmp_path.glob("atbcmder.xml.bak.*"))
    assert len(bak_files) >= 1, "Backup file should be created for corrupt XML"


def test_copy_worker_recursive_single_file_resilience(tmp_path):
    """Verify recursive copy continues even if a single file raises an exception."""
    src_dir = tmp_path / "src"
    dest_dir = tmp_path / "dest"
    src_dir.mkdir()
    
    file1 = src_dir / "file1.txt"
    file2 = src_dir / "file2.txt"
    file1.write_text("hello 1")
    file2.write_text("hello 2")
    
    worker = CopyMoveWorker([str(src_dir)], str(dest_dir), move=False)
    
    # Mock _copy_file_chunked to fail specifically on file1
    original_copy_chunked = worker._copy_file_chunked
    def mock_copy_chunked(src, dest):
        if "file1" in str(src):
            raise PermissionError("Access denied")
        return original_copy_chunked(src, dest)
        
    worker._copy_file_chunked = mock_copy_chunked
    
    # Execute recursive copy logic directly
    worker._copy_or_move_recursive(str(src_dir), str(dest_dir / "src"), is_move=False)
    
    # file2 should still be copied despite file1 failing
    copied_file2 = dest_dir / "src" / "file2.txt"
    assert copied_file2.exists()
    assert copied_file2.read_text() == "hello 2"
    assert len(worker._errors) == 1
    assert "file1.txt" in worker._errors[0]


def test_text_differ_oversized_file_protection(tmp_path):
    """Verify TextDiffer truncates or protects against opening oversized files."""
    large_file = tmp_path / "large.txt"
    large_file.write_text("dummy")
    
    differ = TextDiffer()
    
    # Mock os.path.getsize to report > 50MB
    with patch("os.path.getsize", return_value=60 * 1024 * 1024):
        lines = differ._read_lines(str(large_file), "utf-8")
        assert len(lines) == 1
        assert "exceeds maximum diff size limit" in lines[0]
