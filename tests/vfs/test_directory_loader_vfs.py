"""
Tests for DirectoryLoader network VFS integration.

Verifies that DirectoryLoader._load_network_vfs() correctly handles:
  - vfs://<scheme>://... paths (network VFS via VFSSessionCache)
  - smb://... paths (direct SMB via VFSSessionCache)
  - error cases: driver unavailable, listdir raises
"""
from __future__ import annotations

import shutil

import pytest

import atbcmder.vfs.registry as reg
from atbcmder.core.fs_model import DirectoryLoader
from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL
from tests._paths import TESTS_ROOT


# ---------------------------------------------------------------------------
# Fixtures: registry cleanup + session cache teardown + local tmp dir
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clean_registry():
    """Save/restore the global driver registry and clear VFSSessionCache after each test."""
    from atbcmder.vfs.session_cache import VFSSessionCache
    saved = dict(reg._DRIVER_REGISTRY)
    yield
    VFSSessionCache.close_all()   # clear cached connections
    reg._DRIVER_REGISTRY.clear()
    reg._DRIVER_REGISTRY.update(saved)


TEST_TMP = TESTS_ROOT / "tmp"


@pytest.fixture
def test_dir():
    """Provide an isolated temp directory inside atbcmder/tests/tmp/."""
    d = TEST_TMP / "loader_regression"
    d.mkdir(parents=True, exist_ok=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------
# Minimal stub VFS driver for tests
# ---------------------------------------------------------------------------

class DummyVFS(BaseNetworkVFS):
    """In-memory stub driver that returns predictable entries."""

    def connect(self) -> bool:
        self._connected = True
        return True

    def close(self) -> None:
        self._connected = False

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        return [
            RemoteEntry("file.txt", "/file.txt", False, size=42, mtime=1000.0),
            RemoteEntry("subdir",   "/subdir",   True,  size=0,  mtime=2000.0),
        ]

    def stat(self, path: str) -> RemoteEntry | None:
        return None

    def download(self, remote_path: str, local_path: str) -> bool:
        return True

    def upload(self, local_path: str, remote_path: str) -> bool:
        return True

    def rmdir(self, path: str) -> bool:
        return True

    def remove(self, path: str) -> bool:
        return True

    def mkdir(self, path: str) -> bool:
        return True

    def rename(self, old_path: str, new_path: str) -> bool:
        return True


class FailingVFS(DummyVFS):
    """Stub driver whose listdir always raises."""

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        raise RuntimeError("simulated network error")


# ---------------------------------------------------------------------------
# Helper: call _load_network_vfs() synchronously (bypassing QThread.run)
# ---------------------------------------------------------------------------

def _load(path: str) -> list:
    """Create a DirectoryLoader for *path* and call _load_network_vfs() directly."""
    loader = DirectoryLoader(path, show_hidden=False)
    return loader._load_network_vfs()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_vfs_scheme_returns_entries():
    """vfs://dummy://... should list entries via DummyVFS."""
    reg.register_driver("dummy", DummyVFS)
    entries = _load("vfs://dummy://user@host/")
    names = [e.name for e in entries]
    assert "file.txt" in names
    assert "subdir" in names


def test_vfs_scheme_preserves_metadata():
    """FileEntry metadata should match RemoteEntry fields."""
    reg.register_driver("dummy", DummyVFS)
    entries = _load("vfs://dummy://user@host/")
    by_name = {e.name: e for e in entries}

    assert by_name["file.txt"].size == 42
    assert by_name["file.txt"].mtime == pytest.approx(1000.0)
    assert by_name["file.txt"].is_dir is False

    assert by_name["subdir"].is_dir is True


def test_vfs_smb_wrapper():
    """vfs://smb://... should be handled via VFSSessionCache using DummyVFS."""
    reg.register_driver("smb", DummyVFS)
    entries = _load("vfs://smb://user@host/share/")
    assert len(entries) >= 1
    assert any(e.name == "file.txt" for e in entries)


def test_smb_direct_path():
    """smb://... (no outer vfs://) should also be handled."""
    reg.register_driver("smb", DummyVFS)
    entries = _load("smb://user@host/share/")
    assert any(e.name == "file.txt" for e in entries)


def test_unknown_driver_returns_empty():
    """An unregistered scheme should return an empty list, not raise."""
    # Remove the scheme if accidentally registered
    reg._DRIVER_REGISTRY.pop("unknown_xyz", None)
    entries = _load("vfs://unknown_xyz://host/path/")
    assert entries == []


def test_listdir_raises_returns_empty():
    """If listdir raises, _load_network_vfs should return [] and not propagate."""
    reg.register_driver("failing", FailingVFS)
    entries = _load("vfs://failing://host/path/")
    assert entries == []


def test_existing_local_vfs_path_not_broken(test_dir):
    """Existing local-path and archive-vfs logic must not regress.

    We test by calling run() on a real local directory and checking the
    loaded signal fires with the expected entries.
    """
    # Create two files in the isolated test dir
    (test_dir / "alpha.txt").write_text("a")
    (test_dir / "beta.txt").write_text("b")

    received: list = []

    loader = DirectoryLoader(str(test_dir), show_hidden=False)
    loader.loaded.connect(lambda entries, path: received.extend(entries))
    loader.run()  # blocking call since we invoke run() directly

    names = [e.name for e in received if e.name != ".."]
    assert "alpha.txt" in names
    assert "beta.txt" in names
