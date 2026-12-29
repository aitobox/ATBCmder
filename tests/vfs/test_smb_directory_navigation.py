"""Browsing a mounted SMB share must stay on remote paths (issue #464).

The driver, session cache and VFSManager are real. Only the system calls that
mount a share are faked, so asking for the wrong share fails as it would on a
real server.
"""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from atbcmder.core.fs_model import DirectoryLoader, FileEntry
from atbcmder.vfs.base_network import parse_vfs_url
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager
from tests._platform import pretend_platform

SHARE_URI = "vfs://smb://alice@nas.local:445/home"


@pytest.fixture
def share(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A share named "home" that Finder has already mounted; returns its mount point."""
    pretend_platform(monkeypatch, "darwin")
    mount_point = tmp_path / "Volumes" / "home"
    mount_point.mkdir(parents=True)
    table = f"//alice@nas.local/home on {mount_point} (smbfs, nodev, nosuid, mounted by alice)\n"

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        if cmd == ["mount"]:
            return MagicMock(returncode=0, stdout=table, stderr="")
        return MagicMock(returncode=68, stdout=b"", stderr=b"No such file or directory")

    real_ismount = os.path.ismount
    monkeypatch.setattr("subprocess.run", fake_run)
    monkeypatch.setattr(
        "os.path.ismount", lambda p: str(p) == str(mount_point) or real_ismount(p)
    )
    VFSManager.reset_instance()
    VFSSessionCache.close_all()
    yield mount_point
    VFSSessionCache.close_all()
    VFSManager.reset_instance()


def _open(uri: str) -> dict[str, FileEntry]:
    """Load *uri* the way a file panel does and return its entries by name."""
    loaded: list[FileEntry] = []
    errors: list[str] = []
    loader = DirectoryLoader(uri, show_hidden=False)
    loader.loaded.connect(lambda entries, _path: loaded.extend(entries))
    loader.error.connect(lambda message, _path: errors.append(message))
    loader.run()
    assert errors == []
    return {entry.name: entry for entry in loaded}


def _remote_path(entry: FileEntry) -> str:
    url = parse_vfs_url(entry.path)
    assert url is not None
    return url.path


@pytest.mark.parametrize("root", [SHARE_URI, SHARE_URI + "/", SHARE_URI.removeprefix("vfs://")])
def test_subfolders_open_from_the_share_root(share: Path, root: str) -> None:
    (share / "Documents" / "2026").mkdir(parents=True)
    (share / "Documents" / "2026" / "report.txt").write_text("report")

    documents = _open(root)["Documents"]
    assert documents.is_dir
    assert _remote_path(documents) == "/home/Documents"

    year = _open(documents.path)["2026"]
    assert _remote_path(year) == "/home/Documents/2026"

    report = _open(year.path)["report.txt"]
    assert _remote_path(report) == "/home/Documents/2026/report.txt"


def test_parent_entry_leads_back_to_the_share_root(share: Path) -> None:
    (share / "Documents").mkdir()

    documents = _open(SHARE_URI)["Documents"]
    parent = _open(documents.path)[".."]

    assert _remote_path(parent).rstrip("/") == "/home"
    assert "Documents" in _open(parent.path)


@pytest.mark.parametrize(
    "name", ["home", "Volumes", "50% off", "a%20b", "C# notes", "why?", "Überblick 日本"]
)
def test_unusual_folder_names_open(share: Path, name: str) -> None:
    (share / name).mkdir()
    (share / name / "inside.txt").write_text("x")

    folder = _open(SHARE_URI)[name]

    assert _remote_path(folder) == f"/home/{name}"
    assert "inside.txt" in _open(folder.path)


def test_listed_files_resolve_to_the_mounted_file(share: Path) -> None:
    (share / "Documents").mkdir()
    (share / "Documents" / "note.txt").write_text("hello")

    documents = _open(SHARE_URI)["Documents"]
    note = _open(documents.path)["note.txt"]

    fs, local_path = VFSManager.get_instance().get_fs(note.path)
    assert Path(local_path) == share / "Documents" / "note.txt"
    assert fs.cat_file(local_path) == b"hello"


def test_listed_uris_do_not_carry_the_password(share: Path) -> None:
    (share / "Documents").mkdir()

    entries = _open("vfs://smb://alice:s3cret@nas.local:445/home")

    assert not [entry.path for entry in entries.values() if "s3cret" in entry.path]
