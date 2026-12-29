"""Test Connection workers must always report a result (issue #463)."""

from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.ui.connection_manager_dialog import _TestWorker
from atbcmder.ui.network_connection_dialog import ConnectionTestWorker
from atbcmder.vfs.base_network import VFSURL
from atbcmder.vfs.samba_mounter import SambaMounter
from tests._platform import pretend_platform

WORKERS = [
    pytest.param(ConnectionTestWorker, "finished_test", id="quick-connect"),
    pytest.param(_TestWorker, "done", id="connection-manager"),
]
SMB_URI = "vfs://smb://user@server:445/home"


def _run_worker(worker_cls, signal_name: str, uri: str, **kwargs) -> list[tuple[bool, str]]:
    worker = worker_cls(uri, "secret", **kwargs)
    results: list[tuple[bool, str]] = []
    getattr(worker, signal_name).connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    return results


def _fake_mount_run(mount_calls: list[dict], returncode: int = 0, stderr: bytes = b""):
    def run(cmd, **kwargs):
        if cmd[0] == "mount_smbfs":
            mount_calls.append(kwargs)
            return MagicMock(returncode=returncode, stdout=b"", stderr=stderr)
        return MagicMock(returncode=0, stdout="", stderr="")

    return run


@pytest.mark.parametrize("worker_cls, signal_name", WORKERS)
def test_smb_test_connection_uses_the_configured_timeout(
    qapp, monkeypatch, tmp_path, worker_cls, signal_name
) -> None:
    pretend_platform(monkeypatch, "darwin")
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    mount_calls: list[dict] = []
    with patch("subprocess.run", side_effect=_fake_mount_run(mount_calls)):
        results = _run_worker(worker_cls, signal_name, SMB_URI, timeout=42)

    assert [ok for ok, _ in results] == [True]
    assert [call["timeout"] for call in mount_calls] == [42]


@pytest.mark.parametrize("worker_cls, signal_name", WORKERS)
def test_smb_test_connection_reports_the_mount_error(
    qapp, monkeypatch, tmp_path, worker_cls, signal_name
) -> None:
    pretend_platform(monkeypatch, "darwin")
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    fake_run = _fake_mount_run([], returncode=68, stderr=b"server connection failed")
    with patch("subprocess.run", side_effect=fake_run):
        results = _run_worker(worker_cls, signal_name, SMB_URI)

    assert results == [(False, "server connection failed")]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("worker_cls, signal_name", WORKERS)
def test_driver_construction_error_is_reported(qapp, worker_cls, signal_name) -> None:
    """An error raised before connect() must not leave the dialog on "Testing..."."""
    with patch(
        f"{worker_cls.__module__}.create_driver", side_effect=TypeError("bad driver argument")
    ):
        results = _run_worker(worker_cls, signal_name, SMB_URI)

    assert results == [(False, "bad driver argument")]


def test_samba_mounter_defaults_to_a_bounded_mount_timeout(monkeypatch, tmp_path) -> None:
    pretend_platform(monkeypatch, "darwin")
    mount_calls: list[dict] = []
    mounter = SambaMounter(
        VFSURL("smb", "user", "", "server", 445, "/home"), base_mount_dir=str(tmp_path)
    )
    with patch("subprocess.run", side_effect=_fake_mount_run(mount_calls)):
        assert mounter.connect() is True

    assert [call["timeout"] for call in mount_calls] == [15]


def test_samba_mounter_cleans_up_after_a_mount_timeout(monkeypatch, tmp_path) -> None:
    pretend_platform(monkeypatch, "darwin")

    def run(cmd, **kwargs):
        if cmd[0] == "mount_smbfs":
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return MagicMock(returncode=0, stdout="", stderr="")

    mounter = SambaMounter(
        VFSURL("smb", "user", "secret", "server", 445, "/home"),
        base_mount_dir=str(tmp_path),
        timeout=3,
    )
    with patch("subprocess.run", side_effect=run):
        assert mounter.connect() is False

    assert "timed out after 3 seconds" in mounter.last_error
    assert "secret" not in mounter.last_error
    assert list(tmp_path.iterdir()) == []
