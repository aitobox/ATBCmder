"""Opening a saved SMB connection must use the timeout saved with it.

Connections go through the real store, session cache and driver. Only the
keychain and the system calls that mount a share are faked.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.samba_mounter import SambaMounter
from atbcmder.vfs.session_cache import VFSSessionCache
from tests._platform import pretend_platform

HOME_URI = "vfs://smb://alice@nas.local:445/home"


@pytest.fixture
def mounts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict]]:
    """Keyword arguments of every mount_smbfs call, in order."""
    pretend_platform(monkeypatch, "darwin")
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    calls: list[dict] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        if cmd[0] == "mount_smbfs":
            calls.append(kwargs)
            return MagicMock(returncode=0, stdout=b"", stderr=b"")
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("subprocess.run", fake_run)
    monkeypatch.setattr(ConnectionManager, "_save_credentials", lambda self, conn, old_label="": None)
    monkeypatch.setattr(ConnectionManager, "get_password", lambda self, label: f"{label}-password")
    VFSSessionCache.close_all()
    yield calls
    VFSSessionCache.close_all()


def _save(share: str, timeout: int, **overrides: object) -> None:
    settings: dict = {
        "label": share,
        "scheme": "smb",
        "host": "nas.local",
        "port": 445,
        "user": "alice",
        "remote_path": f"/{share}",
        "timeout": timeout,
    }
    settings.update(overrides)
    assert ConnectionManager().add_connection(ConnectionConfig(**settings))


def _mount_timeout(mounts: list[dict], uri: str = HOME_URI) -> int:
    mounts.clear()
    assert VFSSessionCache.get_or_connect(uri) is not None
    assert len(mounts) == 1
    return mounts[0]["timeout"]


def test_saved_timeout_is_used(mounts: list[dict]) -> None:
    _save("home", 42)
    assert _mount_timeout(mounts) == 42


@pytest.mark.parametrize("remote_path", ["home", "/home/", "/home/Documents", "/HOME"])
def test_saved_timeout_is_used_however_the_share_was_typed(
    mounts: list[dict], remote_path: str
) -> None:
    _save("music", 7)
    _save("home", 42, remote_path=remote_path)
    assert _mount_timeout(mounts) == 42


@pytest.mark.parametrize("order", [("home", "music"), ("music", "home")])
def test_each_share_on_a_server_uses_its_own_timeout(
    mounts: list[dict], order: tuple[str, str]
) -> None:
    timeouts = {"home": 42, "music": 7}
    for share in order:
        _save(share, timeouts[share])

    assert _mount_timeout(mounts, HOME_URI) == 42
    assert _mount_timeout(mounts, "vfs://smb://alice@nas.local:445/music") == 7


def test_unsaved_share_uses_the_timeout_saved_for_its_server(mounts: list[dict]) -> None:
    _save("music", 42)
    assert _mount_timeout(mounts) == 42


@pytest.mark.parametrize(
    "other",
    [{"host": "other.local"}, {"user": "bob"}, {"port": 1445}, {"scheme": "sftp"}],
    ids=["host", "user", "port", "protocol"],
)
def test_other_connections_do_not_affect_the_timeout(mounts: list[dict], other: dict) -> None:
    _save("home", 42, **other)
    assert _mount_timeout(mounts) == SambaMounter.CONNECT_TIMEOUT


def test_unsaved_connection_uses_the_default_timeout(mounts: list[dict]) -> None:
    assert _mount_timeout(mounts) == SambaMounter.CONNECT_TIMEOUT


def test_choosing_a_timeout_does_not_change_which_password_is_used(mounts: list[dict]) -> None:
    """The password still comes from the first saved entry for the server."""
    _save("music", 7)
    _save("home", 42)
    assert _mount_timeout(mounts) == 42
    assert mounts[0]["input"] == b"music-password\n"
