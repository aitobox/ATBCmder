"""SevenZipDriver: password is honoured and integrity test detects corruption."""
from __future__ import annotations

import pytest

py7zr = pytest.importorskip("py7zr")

from atbcmder.core.archive_drivers import SevenZipDriver


def _make(path, password=None):
    src = path.parent / "payload.txt"
    src.write_bytes(b"A" * 5000 + b"secret data")
    drv = SevenZipDriver(str(path), "w", password=password)
    drv.add_file(str(src), "payload.txt")
    drv.close()


def test_password_actually_encrypts(tmp_path):
    arc = tmp_path / "enc.7z"
    _make(arc, password="pw123")
    with py7zr.SevenZipFile(str(arc), "r") as z:
        assert z.needs_password()


def test_encrypted_roundtrip_with_password(tmp_path):
    arc = tmp_path / "enc.7z"
    _make(arc, password="pw123")
    out = tmp_path / "out"
    out.mkdir()
    drv = SevenZipDriver(str(arc), "r", password="pw123")
    members = drv.get_members()
    drv.extract_members(members, str(out))
    drv.close()
    assert (out / "payload.txt").read_bytes().endswith(b"secret data")


def test_integrity_ok_for_valid_archive(tmp_path):
    arc = tmp_path / "ok.7z"
    _make(arc)
    drv = SevenZipDriver(str(arc), "r")
    try:
        assert drv.test_integrity() is True
    finally:
        drv.close()


def test_integrity_detects_corruption(tmp_path):
    arc = tmp_path / "bad.7z"
    _make(arc)
    raw = bytearray(arc.read_bytes())
    raw[40] ^= 0xFF  # flip a byte inside the packed stream (after 32-byte header)
    arc.write_bytes(bytes(raw))
    try:
        drv = SevenZipDriver(str(arc), "r")
    except Exception:
        return  # corruption already rejected at open time: also acceptable
    try:
        assert drv.test_integrity() is False
    finally:
        drv.close()


def test_extract_member_blocks_path_traversal(tmp_path):
    from atbcmder.core.archive_drivers import ArchiveMember

    arc = tmp_path / "ok.7z"
    _make(arc)
    out = tmp_path / "out"
    out.mkdir()
    drv = SevenZipDriver(str(arc), "r")
    try:
        evil = ArchiveMember(name="../escape.txt", size=10, is_dir=False, original_obj="../escape.txt")
        with pytest.raises(PermissionError):
            drv.extract_member(evil, str(out))
        with pytest.raises(PermissionError):
            drv.extract_members([evil], str(out))
    finally:
        drv.close()

