"""
Tests for SFTP VFS driver.
"""

import base64
import hashlib
import os
import stat
import tempfile
import pytest
from unittest.mock import MagicMock, patch, call

pytest.importorskip("paramiko")
import paramiko

from atbcmder.vfs.base_network import parse_vfs_url
from atbcmder.vfs.sftp_vfs import SFTPVFS, _ATBHostKeyPolicy, _known_hosts_path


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
        timeout=vfs.CONNECT_TIMEOUT,
    )
    mock_ssh.open_sftp.assert_called_once()


def test_connect_failure(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    mock_ssh.connect.side_effect = paramiko.SSHException("Connection failed")

    url = parse_vfs_url("vfs://sftp://user:pass@host/")
    vfs = SFTPVFS(url)

    assert vfs.connect() is False
    assert vfs.is_connected is False


def test_connect_uses_tofu_policy(mock_ssh_client):
    """SFTPVFS must register _ATBHostKeyPolicy, never WarningPolicy/AutoAddPolicy."""
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client

    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()

    call_args = mock_ssh.set_missing_host_key_policy.call_args
    assert call_args is not None, "set_missing_host_key_policy was not called"
    policy = call_args[0][0]
    assert isinstance(policy, _ATBHostKeyPolicy), (
        f"Expected _ATBHostKeyPolicy, got {type(policy).__name__}"
    )


def test_connect_loads_known_hosts(mock_ssh_client, tmp_path):
    """SFTPVFS must attempt to load both system and user known_hosts."""
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    kh = tmp_path / "known_hosts"
    kh.write_text("# empty\n")

    with patch("atbcmder.vfs.sftp_vfs._known_hosts_path", return_value=str(kh)):
        url = parse_vfs_url("vfs://sftp://user@host/")
        vfs = SFTPVFS(url)
        vfs.connect()

    mock_ssh.load_system_host_keys.assert_called_once()
    mock_ssh.load_host_keys.assert_called_once_with(str(kh))


# ---------------------------------------------------------------------------
# _ATBHostKeyPolicy unit tests (no full SFTPVFS needed)
# ---------------------------------------------------------------------------

def _make_fake_key() -> MagicMock:
    """Return a mock paramiko key with a stable asbytes() / get_name()."""
    key = MagicMock()
    key.get_name.return_value = "ssh-ed25519"
    key.asbytes.return_value = b"\x00" * 32
    return key


def _fingerprint_of(raw_bytes: bytes) -> str:
    digest = hashlib.sha256(raw_bytes).digest()
    return "SHA256:" + base64.b64encode(digest).rstrip(b"=").decode()


def test_policy_rejects_unknown_key_by_default():
    """Default callback must raise SSHException for unknown keys."""
    policy = _ATBHostKeyPolicy(callback=lambda h, fp, kt: False)
    client = MagicMock()
    key = _make_fake_key()

    with pytest.raises(paramiko.SSHException, match="host1"):
        policy.missing_host_key(client, "host1", key)


def test_policy_accepts_and_persists_key(tmp_path):
    """When callback returns True the key must be written to known_hosts."""
    kh = tmp_path / "known_hosts"

    accepted_calls: list[tuple] = []

    def callback(hostname, fingerprint, key_type):
        accepted_calls.append((hostname, fingerprint, key_type))
        return True

    policy = _ATBHostKeyPolicy(callback=callback)
    client = MagicMock()
    client.get_host_keys.return_value = MagicMock()
    key = _make_fake_key()

    with patch("atbcmder.vfs.sftp_vfs._known_hosts_path", return_value=str(kh)):
        policy.missing_host_key(client, "myhost", key)

    assert len(accepted_calls) == 1
    hostname, fingerprint, key_type = accepted_calls[0]
    assert hostname == "myhost"
    assert fingerprint == _fingerprint_of(key.asbytes())
    assert key_type == "ssh-ed25519"

    # Key must be in known_hosts
    assert kh.exists()
    content = kh.read_text()
    b64 = base64.b64encode(key.asbytes()).decode()
    assert f"myhost ssh-ed25519 {b64}" in content


def test_policy_no_duplicate_in_known_hosts(tmp_path):
    """Accepting the same key twice must not produce duplicate lines."""
    kh = tmp_path / "known_hosts"
    key = _make_fake_key()
    b64 = base64.b64encode(key.asbytes()).decode()
    existing_line = f"myhost ssh-ed25519 {b64}"
    kh.write_text(existing_line + "\n")

    policy = _ATBHostKeyPolicy(callback=lambda h, fp, kt: True)
    client = MagicMock()
    client.get_host_keys.return_value = MagicMock()

    with patch("atbcmder.vfs.sftp_vfs._known_hosts_path", return_value=str(kh)):
        policy.missing_host_key(client, "myhost", key)

    lines = [l for l in kh.read_text().splitlines() if l.strip()]
    assert lines.count(existing_line) == 1, "Duplicate entry detected"


def test_policy_fingerprint_format():
    """Fingerprint must be SHA-256 in OpenSSH format (SHA256:<base64>)."""
    fingerprints: list[str] = []
    policy = _ATBHostKeyPolicy(callback=lambda h, fp, kt: (fingerprints.append(fp) or False))
    client = MagicMock()
    key = _make_fake_key()

    with pytest.raises(paramiko.SSHException):
        policy.missing_host_key(client, "host", key)

    assert len(fingerprints) == 1
    assert fingerprints[0].startswith("SHA256:")
    assert fingerprints[0] == _fingerprint_of(key.asbytes())


def test_policy_in_memory_cache_updated_on_accept(tmp_path):
    """After accepting, paramiko's in-memory host key cache must be updated."""
    kh = tmp_path / "known_hosts"
    policy = _ATBHostKeyPolicy(callback=lambda h, fp, kt: True)
    mock_host_keys = MagicMock()
    client = MagicMock()
    client.get_host_keys.return_value = mock_host_keys
    key = _make_fake_key()

    with patch("atbcmder.vfs.sftp_vfs._known_hosts_path", return_value=str(kh)):
        policy.missing_host_key(client, "host99", key)

    mock_host_keys.add.assert_called_once_with("host99", "ssh-ed25519", key)


def test_policy_persistence_failure_is_non_fatal(tmp_path):
    """If writing known_hosts fails the connection must still be allowed."""
    policy = _ATBHostKeyPolicy(callback=lambda h, fp, kt: True)
    client = MagicMock()
    client.get_host_keys.return_value = MagicMock()
    key = _make_fake_key()
    kh = str(tmp_path / "known_hosts")

    with patch("atbcmder.vfs.sftp_vfs._known_hosts_path", return_value=kh), \
         patch("builtins.open", side_effect=OSError("disk full")):
        # Must NOT raise; OSError is caught and logged as a warning
        policy.missing_host_key(client, "host", key)


def test_connect_with_custom_callback(mock_ssh_client):
    """host_key_callback passed to SFTPVFS must be wired into _ATBHostKeyPolicy."""
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    cb = MagicMock(return_value=True)

    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url, host_key_callback=cb)
    vfs.connect()

    policy_arg = mock_ssh.set_missing_host_key_policy.call_args[0][0]
    assert isinstance(policy_arg, _ATBHostKeyPolicy)
    assert policy_arg._callback is cb


# ---------------------------------------------------------------------------
# Original functional tests (unchanged)
# ---------------------------------------------------------------------------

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

    mock_sftp.lstat.return_value = attr

    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()

    entry = vfs.stat("/remote/test.txt")

    # stat() uses lstat so links are never followed (#227); a regular file needs no second call.
    mock_sftp.lstat.assert_called_once_with("/remote/test.txt")
    mock_sftp.stat.assert_not_called()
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
    # callback=None is passed through to paramiko.put
    mock_sftp.put.assert_called_once_with("/local/path", "/remote/path", callback=None)

    assert vfs.download("/remote/path", "/local/path") is True
    mock_sftp.get.assert_called_once_with("/remote/path", "/local/path", callback=None)


def test_transfer_with_progress_callback(mock_ssh_client):
    """Issue 3: download/upload must forward progress_callback to paramiko."""
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client

    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()

    cb = MagicMock()

    assert vfs.upload("/local/path", "/remote/path", progress_callback=cb) is True
    mock_sftp.put.assert_called_once_with("/local/path", "/remote/path", callback=cb)

    mock_sftp.reset_mock()
    assert vfs.download("/remote/path", "/local/path", progress_callback=cb) is True
    mock_sftp.get.assert_called_once_with("/remote/path", "/local/path", callback=cb)


def test_error_handling(mock_ssh_client):
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client
    mock_sftp.mkdir.side_effect = paramiko.SSHException("Error")

    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url)
    vfs.connect()

    assert vfs.mkdir("/remote/newdir") is False

    mock_sftp.listdir_attr.side_effect = paramiko.SSHException("Error")
    assert vfs.listdir("/remote") == []

    mock_sftp.lstat.side_effect = OSError("Error")
    assert vfs.stat("/remote/test.txt") is None


# ---------------------------------------------------------------------------
# Regression test — Issue 2: SFTP private key authentication
# ---------------------------------------------------------------------------

def test_connect_with_private_key(mock_ssh_client, tmp_path):
    """Regression for Issue 2: when private_key is supplied, key_filename must
    be passed to ssh.connect() instead of only a password."""
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client

    key_file = tmp_path / "id_rsa"
    key_file.write_text("fake key content")

    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url, password="pw", private_key=str(key_file))
    result = vfs.connect()

    assert result is True
    call_kwargs = mock_ssh.connect.call_args[1]
    assert "key_filename" in call_kwargs, "key_filename must be passed when private_key is set"
    assert call_kwargs["key_filename"] == str(key_file)
    # password is still supplied (for encrypted keys / fallback)
    assert call_kwargs.get("password") == "pw"


def test_connect_without_private_key_uses_password_only(mock_ssh_client):
    """When private_key is not set, connect uses password-only auth."""
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client

    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url, password="secret")
    result = vfs.connect()

    assert result is True
    call_kwargs = mock_ssh.connect.call_args[1]
    assert "key_filename" not in call_kwargs, "key_filename must NOT be passed without private_key"
    assert call_kwargs.get("password") == "secret"


def test_connect_with_nonexistent_key_falls_back_to_password(mock_ssh_client):
    """When private_key points to a missing file, fall back to password-only."""
    mock_cls, mock_ssh, mock_sftp = mock_ssh_client

    url = parse_vfs_url("vfs://sftp://user@host/")
    vfs = SFTPVFS(url, password="secret", private_key="/no/such/file.pem")
    result = vfs.connect()

    assert result is True
    call_kwargs = mock_ssh.connect.call_args[1]
    assert "key_filename" not in call_kwargs
    assert call_kwargs.get("password") == "secret"
