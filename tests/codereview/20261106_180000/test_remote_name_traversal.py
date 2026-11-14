"""Issue #118: remote names and archive symlinks must never write outside the destination."""

from __future__ import annotations

import logging
import os
import stat
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core.archive_drivers import ZipDriver
from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL
from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.remote_names import (
    is_safe_remote_name,
    safe_local_child,
    sanitize_display_name,
)

MALICIOUS = ["../../evil.txt", "a/../../x.txt", "..", ".", "", "/abs.txt", "nul\x00.txt"]


# --------------------------------------------------------------------------- helpers

@pytest.mark.parametrize("name", MALICIOUS)
def test_unsafe_names_rejected(name: str) -> None:
    assert not is_safe_remote_name(name)


@pytest.mark.parametrize("name", ["ok.txt", "..hidden", "a..b", ".bashrc", "имя файла.txt"])
def test_safe_names_accepted(name: str) -> None:
    assert is_safe_remote_name(name)


def test_safe_local_child_contains(tmp_path: Path) -> None:
    assert safe_local_child(str(tmp_path), "ok.txt") == os.path.join(str(tmp_path), "ok.txt")
    for name in MALICIOUS:
        assert safe_local_child(str(tmp_path), name) is None


@pytest.mark.parametrize(
    "raw, expected",
    [("a/b", "a_b"), ("../../x", ".._.._x"), ("..", "_.."), (".", "_."), ("", "_"), ("x\\y", "x_y"), ("n\x00", "n")],
)
def test_sanitize_display_name(raw: str, expected: str) -> None:
    out = sanitize_display_name(raw)
    assert out == expected
    assert is_safe_remote_name(out)


# --------------------------------------------------------------------------- transfer worker

class _HostileVFS(BaseNetworkVFS):
    """FTP-style server returning attacker-controlled names inside /share."""

    def __init__(self) -> None:
        super().__init__(VFSURL(scheme="ftp", user="", password="", host="h", port=0, path="/"))
        self._connected = True
        self.downloads: list[str] = []
        self.removed: list[str] = []
        self.created: list[str] = []
        self.uploads: list[str] = []

    def connect(self) -> bool:
        return True

    def close(self) -> None:
        pass

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        if path.rstrip("/") == "/share":
            names = ["ok.txt", "../../evil.txt", "a/../../x.txt", "..", "."]
            return [RemoteEntry(name=n, path=f"/share/{n}", is_dir=False, size=4) for n in names]
        return []

    def stat(self, path: str) -> RemoteEntry | None:
        if path.rstrip("/") in ("/share", "/dest", "/dest/share"):
            return RemoteEntry(name=path.rsplit("/", 1)[-1], path=path, is_dir=True)
        if path.startswith("/share/"):
            return RemoteEntry(name="f", path=path, is_dir=False, size=4)
        return None

    def download(self, remote_path: str, local_path: str, progress_callback=None) -> bool:
        self.downloads.append(remote_path)
        with open(local_path, "wb") as f:
            f.write(b"data")
        return True

    def upload(self, local_path: str, remote_path: str, progress_callback=None) -> bool:
        self.uploads.append(remote_path)
        return True

    def mkdir(self, path: str) -> bool:
        self.created.append(path)
        return True

    def remove(self, path: str) -> bool:
        self.removed.append(path)
        return True

    def rmdir(self, path: str) -> bool:
        self.removed.append(path)
        return True

    def rename(self, old: str, new: str) -> bool:
        return True


def _worker(dest: str, move: bool = False) -> NetworkTransferWorker:
    return NetworkTransferWorker(sources=[], dest_dir=dest, move=move)


def test_download_skips_escaping_names(tmp_path: Path) -> None:
    root = tmp_path / "a" / "b"
    dest = root / "share"
    root.mkdir(parents=True)
    vfs = _HostileVFS()
    worker = _worker(str(root))
    worker._copy_or_move_vfs_to_local_recursive(vfs, "/share", str(dest), False)

    assert (dest / "ok.txt").read_bytes() == b"data"
    assert vfs.downloads == ["/share/ok.txt"]
    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path / "a" / "x.txt").exists()
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["ok.txt"]
    assert any("../../evil.txt" in e for e in worker._errors)


def test_move_download_does_not_delete_escaping_names(tmp_path: Path) -> None:
    vfs = _HostileVFS()
    worker = _worker(str(tmp_path), move=True)
    worker._copy_or_move_vfs_to_local_recursive(vfs, "/share", str(tmp_path / "share"), True)
    assert all(p in ("/share/ok.txt", "/share") for p in vfs.removed)


def test_vfs_to_vfs_skips_escaping_names() -> None:
    src, dst = _HostileVFS(), _HostileVFS()
    worker = _worker("/dest")
    worker._copy_or_move_vfs_to_vfs_recursive(src, "/share", dst, "/dest/share", False)
    for p in dst.uploads + dst.created:
        assert p.startswith("/dest/share") and ".." not in p.split("/"), p
    assert src.downloads == ["/share/ok.txt"]


def test_scan_and_remove_skip_escaping_names() -> None:
    vfs = _HostileVFS()
    worker = _worker("/x")
    files, _ = worker._scan_vfs_recursive(vfs, "/share")
    assert files == 1
    # The escaping names are left alone, so the folder is not empty and is kept (#227).
    assert worker._remove_vfs_recursive(vfs, "/share") is False
    assert vfs.removed == ["/share/ok.txt"]


# --------------------------------------------------------------------------- Google Drive

@pytest.fixture
def drive_service():
    with patch("atbcmder.vfs.gdrive_vfs.build") as mock_build, \
         patch("atbcmder.vfs.gdrive_vfs.Credentials"), \
         patch("atbcmder.vfs.gdrive_vfs.CloudAuthManager") as mock_auth_cls:
        mock_auth = MagicMock()
        mock_auth.load_tokens.return_value = "token"
        mock_auth_cls.return_value = mock_auth
        service = MagicMock()
        mock_build.return_value = service
        yield service


def test_gdrive_names_with_separators_are_sanitized(drive_service) -> None:
    from atbcmder.vfs.gdrive_vfs import GDriveVFS

    drive_service.files.return_value.list.return_value.execute.return_value = {
        "files": [
            {"id": "1", "name": "../../.zshrc", "mimeType": "text/plain", "size": "1"},
            {"id": "2", "name": "a/b", "mimeType": "text/plain", "size": "1"},
            {"id": "3", "name": "..", "mimeType": "application/vnd.google-apps.folder"},
        ]
    }
    vfs = GDriveVFS(VFSURL(scheme="gdrive", user="u@t.com", password="", host="", port=0, path="/"))
    vfs.connect()
    entries = vfs.listdir("/")
    names = [e.name for e in entries]
    assert names == [".._.._.zshrc", "a_b", "_.."]
    for e in entries:
        assert is_safe_remote_name(e.name)
        assert e.path == "/" + e.name


# --------------------------------------------------------------------------- ZIP symlinks

def _add_symlink(zf: zipfile.ZipFile, name: str, target: str) -> None:
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    zf.writestr(info, target)


@pytest.mark.skipif(os.name == "nt", reason="symlinks require privileges on Windows")
def test_zip_symlinks_outside_root_are_skipped(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("sub/target.txt", "hi")
        _add_symlink(zf, "abs_link", "/etc/passwd")
        _add_symlink(zf, "sub/up_link", "../../outside")
        _add_symlink(zf, "sub/ok_link", "target.txt")
        _add_symlink(zf, "sub/ok_up", "../sub/target.txt")

    dest = tmp_path / "out"
    dest.mkdir()
    driver = ZipDriver(str(archive), "r")
    try:
        with caplog.at_level(logging.WARNING):
            for member in driver.get_members():
                driver.extract_member(member, str(dest))
    finally:
        driver.close()

    assert not os.path.lexists(dest / "abs_link")
    assert not os.path.lexists(dest / "sub" / "up_link")
    assert os.readlink(dest / "sub" / "ok_link") == "target.txt"
    assert (dest / "sub" / "ok_up").read_text() == "hi"
    assert "abs_link" in caplog.text and "up_link" in caplog.text
