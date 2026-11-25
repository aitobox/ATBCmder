"""Tests for checksum-file parsing and the background verify worker (incl. SFV)."""
from __future__ import annotations

import hashlib
import zlib

from atbcmder.ui.checksum_dlg import ChecksumVerifyWorker, parse_checksum_file


def _run(worker: ChecksumVerifyWorker):
    out = []
    worker.finished_verify.connect(lambda log, ok, bad: out.append((log, ok, bad)))
    worker.run()  # synchronous
    return out[0]


def test_sfv_parse_and_verify(tmp_path):
    data = b"hello sfv"
    (tmp_path / "a.bin").write_bytes(data)
    crc = f"{zlib.crc32(data) & 0xFFFFFFFF:08X}"
    sfv = tmp_path / "list.sfv"
    sfv.write_text(f"; comment\na.bin {crc}\nmissing.bin DEADBEEF\n")

    algo, entries = parse_checksum_file(str(sfv), "sha256")
    assert algo == "crc32"
    assert entries[0] == (crc.lower(), "a.bin")

    log, ok, bad = _run(ChecksumVerifyWorker(str(tmp_path), algo, entries))
    assert (ok, bad) == (1, 1)
    assert "OK: a.bin" in log and "MISSING: missing.bin" in log


def test_sha256_file_uses_extension_algorithm_over_combo(tmp_path):
    data = b"payload"
    (tmp_path / "f.txt").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    lst = tmp_path / "sums.sha256"
    lst.write_text(f"{digest} *f.txt\n")

    algo, entries = parse_checksum_file(str(lst), "md5")  # combo says md5; extension wins
    assert algo == "sha256"
    log, ok, bad = _run(ChecksumVerifyWorker(str(tmp_path), algo, entries))
    assert (ok, bad) == (1, 0)


def test_mismatch_reported(tmp_path):
    (tmp_path / "f.txt").write_bytes(b"x")
    lst = tmp_path / "sums.md5"
    lst.write_text("0" * 32 + "  f.txt\n")
    algo, entries = parse_checksum_file(str(lst), "sha256")
    log, ok, bad = _run(ChecksumVerifyWorker(str(tmp_path), algo, entries))
    assert (ok, bad) == (0, 1)
    assert "FAILED: f.txt" in log


def test_verify_windows_backslash_relative_path(tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    data = b"nested payload"
    (sub / "win.txt").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    lst = tmp_path / "sums.sha256"
    lst.write_text(f"{digest}  sub\\win.txt\n")

    algo, entries = parse_checksum_file(str(lst), "sha256")
    assert entries == [(digest, "sub/win.txt")]
    log, ok, bad = _run(ChecksumVerifyWorker(str(tmp_path), algo, entries))
    assert (ok, bad) == (1, 0)
    assert "OK: sub/win.txt" in log

