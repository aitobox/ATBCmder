"""The smb:// driver registered for network VFS (vfs/samba_vfs.py, #317).

mount_smbfs and the mount table are mocked; no share is mounted.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.vfs import registry
from atbcmder.vfs.base_network import VFSURL
from atbcmder.vfs.samba_mounter import SambaMounter
from atbcmder.vfs.samba_vfs import SambaVFS

from tests._platform import pretend_platform


@pytest.fixture(autouse=True)
def _macos_smb_mount(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests cover the macOS mount_smbfs path; pin it on Linux hosts too."""
    pretend_platform(monkeypatch, "darwin")


def _url(path: str = "/Share/dir", user: str = "alice") -> VFSURL:
    return VFSURL("smb", user, "", "nas.local", 0, path)


def _completed(returncode: int = 0, stdout: str = "", stderr: bytes = b"") -> MagicMock:
    result = MagicMock()
    result.returncode = returncode
    result.stdout = stdout
    result.stderr = stderr
    return result


def test_registry_resolves_smb_scheme_to_samba_vfs() -> None:
    assert registry.get_driver("smb") is SambaVFS
    assert registry.get_driver("SMB") is SambaVFS
    assert "smb" in registry.list_schemes()
    assert issubclass(SambaVFS, SambaMounter)


def test_create_driver_builds_samba_vfs_with_share() -> None:
    driver = registry.create_driver(_url(), password="secret")
    assert isinstance(driver, SambaVFS)
    assert driver._share == "Share"
    assert driver.is_connected is False


def test_connect_without_share_fails_without_running_mount() -> None:
    driver = SambaVFS(_url(path="/"))
    with patch("subprocess.run") as run:
        assert driver.connect() is False
    run.assert_not_called()
    assert "share" in driver.last_error.lower()


def test_connect_mounts_share_and_sends_password_on_stdin(tmp_path: Path) -> None:
    driver = SambaVFS(_url(), password="s3cret", base_mount_dir=str(tmp_path))

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        return _completed(stdout="") if cmd == ["mount"] else _completed()

    with patch("subprocess.run", side_effect=fake_run) as run, \
            patch("os.path.ismount", return_value=True):
        assert driver.connect() is True
        assert driver.is_connected is True

    mount_calls = [c for c in run.call_args_list if c.args[0][0] == "mount_smbfs"]
    assert len(mount_calls) == 1
    cmd = mount_calls[0].args[0]
    assert cmd[1] == "//alice@nas.local/Share"
    assert "s3cret" not in " ".join(cmd)
    assert mount_calls[0].kwargs["input"] == b"s3cret\n"
    assert Path(cmd[2]).parent == tmp_path


def test_connect_reuses_existing_finder_mount(tmp_path: Path) -> None:
    mount_point = tmp_path / "Share"
    mount_point.mkdir()
    table = f"//alice@nas.local/Share on {mount_point} (smbfs, nodev, nosuid, mounted by alice)\n"
    driver = SambaVFS(_url())

    with patch("subprocess.run", return_value=_completed(stdout=table)) as run, \
            patch("os.path.ismount", return_value=True):
        assert driver.connect() is True
    assert driver.local_mount_path == str(mount_point)
    assert all(c.args[0][0] != "mount_smbfs" for c in run.call_args_list)

    # Closing an external mount must never unmount the user's Finder share.
    with patch("subprocess.run") as run:
        driver.close()
    run.assert_not_called()
    assert mount_point.is_dir()


@pytest.mark.parametrize("stderr", [b"mount_smbfs: server connection failed: Authentication error", b""])
def test_failed_mount_reports_error_and_removes_temp_dir(tmp_path: Path, stderr: bytes) -> None:
    driver = SambaVFS(_url(), base_mount_dir=str(tmp_path))

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        return _completed(stdout="") if cmd == ["mount"] else _completed(returncode=68, stderr=stderr)

    with patch("subprocess.run", side_effect=fake_run):
        assert driver.connect() is False
    assert driver.last_error == (stderr.decode() or "mount_smbfs failed (code 68)")
    assert driver.local_mount_path is None
    assert list(tmp_path.iterdir()) == []
