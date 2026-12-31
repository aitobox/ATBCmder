"""An SFTP server opened again gets a new SSH connection, and unused ones are closed.

Regression: fsspec kept every SFTP connection for good and returned it again, so dropping a
dead one with ``remove_from_cache`` and retrying reached the same dead connection.
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from pytestqt.qtbot import QtBot

import atbcmder.vfs.sftp_fsspec as sftp_fsspec
import atbcmder.vfs.sftp_vfs as sftp_vfs
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager
from tests.vfs._helpers import SSHStub


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SSHStub]:
    """A server whose host key is already known."""
    stub = SSHStub()
    key = stub.host_key
    known_hosts = tmp_path / "known_hosts"
    known_hosts.write_text(f"{stub.known_hosts_name} {key.get_name()} {base64.b64encode(key.asbytes()).decode()}\n")
    monkeypatch.setattr(sftp_vfs, "_known_hosts_path", lambda: str(known_hosts))
    monkeypatch.setattr(sftp_fsspec, "_known_hosts_path", lambda: str(known_hosts))
    VFSManager.reset_instance()
    yield stub
    VFSManager.reset_instance()
    stub.close()


def _uri(server: SSHStub) -> str:
    return f"vfs://sftp://alice:s3cret@127.0.0.1:{server.port}/"


def _open(server: SSHStub) -> Any:
    # Without these options paramiko would offer the developer's own SSH keys.
    return VFSManager.get_instance().get_fs(_uri(server), look_for_keys=False, allow_agent=False)[0]


drops = pytest.mark.parametrize("drop", [
    VFSSessionCache.disconnect,
    lambda uri: VFSManager.get_instance().remove_from_cache(uri),
], ids=["disconnect", "remove_from_cache"])


@drops
def test_dead_connection_is_replaced(server: SSHStub, drop: Callable[[str], None]) -> None:
    dead = _open(server)
    server.drop_connections()
    drop(_uri(server))

    fs = _open(server)
    assert fs is not dead
    assert fs.cat_file("/a.txt") == b"hello"
    assert server.server.auth_attempts == ["s3cret", "s3cret"]


def test_open_connection_is_reused(server: SSHStub) -> None:
    assert _open(server) is _open(server)
    assert server.server.auth_attempts == ["s3cret"]


@drops
def test_dropped_connection_closes_once_unused(
    qtbot: QtBot, server: SSHStub, drop: Callable[[str], None],
) -> None:
    held = _open(server)  # as a running copy holds it
    drop(_uri(server))
    assert held.cat_file("/a.txt") == b"hello"

    del held
    qtbot.waitUntil(lambda: server.open_connections == 0)


def test_open_file_keeps_its_connection(qtbot: QtBot, server: SSHStub) -> None:
    file = _open(server).open("/a.txt", "rb")
    VFSManager.get_instance().remove_from_cache(_uri(server))
    assert file.read() == b"hello"

    file.close()
    del file
    qtbot.waitUntil(lambda: server.open_connections == 0)
