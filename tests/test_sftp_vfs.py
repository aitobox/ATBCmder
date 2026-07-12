"""
Tests for SFTP VFS driver.
"""

import stat
import pytest
from unittest.mock import MagicMock, patch

pytest.importorskip("paramiko")
import paramiko

from atbcmder.vfs.base_network import parse_vfs_url
from atbcmder.vfs.sftp_vfs import SFTPVFS

@pytest.fixture
def mock_ssh_client():
    with patch("paramiko.SSHClient") as mock_cls:
        mock_ssh = MagicMock()
        mock_cls.return_value = mock_ssh
        
        mock_sftp = MagicMock()
        mock_ssh.open_sftp.return_value = mock_sftp
        
        yield mock_cls, mock_ssh, mock_sftp


def test_connect_success(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    
    url = parse_vfs_url("vfs://sftp://user:pass@host:2222/")
    vfs = SFTPVFS(url)
    
    assert vfs.connect() is True
    assert vfs.is_connected is True
    
    mock_ssh.connect.assert_called_once_with(
        hostname="host",
        port=2222,
        username="user",
        password="pass",
        timeout=vfs.CONNECT_TIMEOUT
    )
    mock_ssh.open_sftp.assert_called_once()


def test_connect_failure(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    mock_ssh.connect.side_effect = paramiko.SSHException("Connection failed")
    
    url = parse_vfs_url("vfs://sftp://user:pass@host/")
    vfs = SFTPVFS(url)
    
    assert vfs.connect() is False
    assert vfs.is_connected is False


def test_listdir(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    
    attr1 = paramiko.SFTPAttributes()
    attr1.filename = "file.txt"
    attr1.st_mode = stat.S_IFREG | 0o644
    attr1.st_size = 100
    attr1.st_mtime = 1600000000
    
    attr2 = paramiko.SFTPAttributes()
    attr2.filename = "dir"
    attr2.st_mode = stat.S_IFDIR | 0o755
    attr2.st_size = 4096
    attr2.st_mtime = 1600000000
    
    attr3 = paramiko.SFTPAttributes()
    attr3.filename = "."
    attr3.st_mode = stat.S_IFDIR
    
    mock_sftp.listdir_attr.return_value = [attr1, attr2, attr3]
    
    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()
    
    entries = vfs.listdir("/remote")
    
    mock_sftp.listdir_attr.assert_called_once_with("/remote")
    assert len(entries) == 2
    
    e1 = entries[0]
    assert e1.name == "file.txt"
    assert e1.path == "/remote/file.txt"
    assert e1.is_dir is False
    assert e1.size == 100
    assert e1.mtime == 1600000000.0
    
    e2 = entries[1]
    assert e2.name == "dir"
    assert e2.path == "/remote/dir"
    assert e2.is_dir is True
    assert e2.size == -1


def test_stat(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    
    attr = paramiko.SFTPAttributes()
    attr.st_mode = stat.S_IFREG | 0o644
    attr.st_size = 200
    attr.st_mtime = 1600000000
    
    mock_sftp.stat.return_value = attr
    
    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()
    
    entry = vfs.stat("/remote/test.txt")
    
    mock_sftp.stat.assert_called_once_with("/remote/test.txt")
    assert entry.name == "test.txt"
    assert entry.path == "/remote/test.txt"
    assert entry.size == 200
    assert entry.mtime == 1600000000.0


def test_operations(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    
    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()
    
    assert vfs.mkdir("/remote/newdir") is True
    mock_sftp.mkdir.assert_called_once_with("/remote/newdir")
    
    assert vfs.rmdir("/remote/olddir") is True
    mock_sftp.rmdir.assert_called_once_with("/remote/olddir")
    
    assert vfs.remove("/remote/file.txt") is True
    mock_sftp.remove.assert_called_once_with("/remote/file.txt")
    
    assert vfs.rename("/remote/a", "/remote/b") is True
    mock_sftp.rename.assert_called_once_with("/remote/a", "/remote/b")


def test_transfer(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    
    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()
    
    assert vfs.upload("/local/path", "/remote/path") is True
    mock_sftp.put.assert_called_once_with("/local/path", "/remote/path")
    
    assert vfs.download("/remote/path", "/local/path") is True
    mock_sftp.get.assert_called_once_with("/remote/path", "/local/path")


def test_error_handling(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    mock_sftp.mkdir.side_effect = paramiko.SSHException("Error")
    
    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()
    
    assert vfs.mkdir("/remote/newdir") is False
    
    mock_sftp.listdir_attr.side_effect = paramiko.SSHException("Error")
    assert vfs.listdir("/remote") == []
    
    mock_sftp.stat.side_effect = OSError("Error")
    assert vfs.stat("/remote/test.txt") is None
