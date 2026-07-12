"""
Tests for FTP VFS driver.
"""

import ftplib
import os
import pytest
from unittest.mock import MagicMock, patch, mock_open

from atbcmder.vfs.base_network import VFSURL
from atbcmder.vfs.ftp_vfs import FTPVFS


@pytest.fixture
def mock_ftp():
    with patch("ftplib.FTP") as mock_class:
        mock_instance = MagicMock()
        mock_class.return_value = mock_instance
        yield mock_instance

@pytest.fixture
def mock_ftp_tls():
    with patch("ftplib.FTP_TLS") as mock_class:
        mock_instance = MagicMock()
        mock_class.return_value = mock_instance
        yield mock_instance

def test_connect_success(mock_ftp):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/")
    vfs = FTPVFS(url)
    
    assert vfs.connect() is True
    assert vfs.is_connected is True
    
    mock_ftp.connect.assert_called_once_with("ftp.example.com", 21, timeout=vfs.CONNECT_TIMEOUT)
    mock_ftp.login.assert_called_once_with("user", "pass")
    mock_ftp.set_pasv.assert_called_once_with(True)

def test_connect_tls(mock_ftp_tls):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/")
    vfs = FTPVFS(url, tls=True)
    
    assert vfs.connect() is True
    mock_ftp_tls.prot_p.assert_called_once()

def test_close(mock_ftp):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/")
    vfs = FTPVFS(url)
    vfs.connect()
    assert vfs.is_connected is True
    
    vfs.close()
    assert vfs.is_connected is False
    mock_ftp.quit.assert_called_once()

def test_listdir_mlsd(mock_ftp):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/pub")
    vfs = FTPVFS(url)
    vfs.connect()
    
    # Mock mlsd output
    def mock_mlsd(path):
        yield "file.txt", {"type": "file", "size": "1234", "modify": "20230101123000"}
        yield "dir1", {"type": "dir", "modify": "20230101123000"}
        yield ".", {"type": "cdir"}
        yield "..", {"type": "pdir"}
    
    mock_ftp.mlsd.side_effect = mock_mlsd
    
    entries = vfs.listdir()
    assert len(entries) == 2
    assert entries[0].name == "file.txt"
    assert entries[0].is_dir is False
    assert entries[0].size == 1234
    assert entries[0].mtime > 0
    assert entries[0].path == "/pub/file.txt"
    
    assert entries[1].name == "dir1"
    assert entries[1].is_dir is True
    assert entries[1].size == -1

def test_listdir_fallback(mock_ftp):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/pub")
    vfs = FTPVFS(url)
    vfs.connect()
    
    # Make mlsd raise error to trigger fallback
    mock_ftp.mlsd.side_effect = ftplib.error_perm("500 Command not understood.")
    
    def mock_retrlines(cmd, callback):
        callback("-rw-r--r-- 1 ftp ftp 1234 Jan 01 12:30 file.txt")
        callback("drwxr-xr-x 2 ftp ftp 4096 Jan 01 12:30 dir1")
        callback("drwxr-xr-x 2 ftp ftp 4096 Jan 01 12:30 .")
        callback("drwxr-xr-x 2 ftp ftp 4096 Jan 01 12:30 ..")
    
    mock_ftp.retrlines.side_effect = mock_retrlines
    
    entries = vfs.listdir()
    assert len(entries) == 2
    assert entries[0].name == "file.txt"
    assert entries[0].is_dir is False
    assert entries[0].size == 1234
    
    assert entries[1].name == "dir1"
    assert entries[1].is_dir is True

def test_stat(mock_ftp):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/pub")
    vfs = FTPVFS(url)
    vfs.connect()
    
    def mock_sendcmd(cmd):
        if cmd == "MLST /pub/file.txt":
            return "250-Start of list\n modify=20230101123000;type=file;size=1234; /pub/file.txt\n250 End"
        raise ftplib.error_perm("550 File not found")
        
    mock_ftp.sendcmd.side_effect = mock_sendcmd
    mock_ftp.mlsd.return_value = []
    
    entry = vfs.stat("/pub/file.txt")
    assert entry is not None
    assert entry.name == "file.txt"
    assert entry.size == 1234

    assert vfs.stat("/pub/nonexistent.txt") is None

def test_download(mock_ftp):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/")
    vfs = FTPVFS(url)
    vfs.connect()
    
    def mock_retrbinary(cmd, callback):
        callback(b"data")
        
    mock_ftp.retrbinary.side_effect = mock_retrbinary
    
    m = mock_open()
    with patch("builtins.open", m):
        assert vfs.download("/remote.txt", "/local.txt") is True
        
    mock_ftp.retrbinary.assert_called_once()
    m.assert_called_once_with("/local.txt", "wb")
    m().write.assert_called_once_with(b"data")

def test_upload(mock_ftp):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/")
    vfs = FTPVFS(url)
    vfs.connect()
    
    m = mock_open(read_data=b"data")
    with patch("builtins.open", m):
        assert vfs.upload("/local.txt", "/remote.txt") is True
        
    mock_ftp.storbinary.assert_called_once()
    m.assert_called_once_with("/local.txt", "rb")

def test_operations(mock_ftp):
    url = VFSURL("ftp", "user", "pass", "ftp.example.com", 21, "/")
    vfs = FTPVFS(url)
    vfs.connect()
    
    assert vfs.mkdir("/newdir") is True
    mock_ftp.mkd.assert_called_once_with("/newdir")
    
    assert vfs.rmdir("/newdir") is True
    mock_ftp.rmd.assert_called_once_with("/newdir")
    
    assert vfs.remove("/file.txt") is True
    mock_ftp.delete.assert_called_once_with("/file.txt")
    
    assert vfs.rename("/old.txt", "/new.txt") is True
    mock_ftp.rename.assert_called_once_with("/old.txt", "/new.txt")
