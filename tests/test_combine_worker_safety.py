"""Safety tests for CombineWorker: no truncation, atomic output, cancel cleanup."""
from __future__ import annotations

import os

from atbcmder.ui.split_link_dlg import CombineWorker


def _make_parts(tmp_path, n=3):
    base = tmp_path / "big.bin"
    for i in range(1, n + 1):
        (tmp_path / f"big.bin.{i:03d}").write_bytes(f"part{i};".encode())
    return str(tmp_path / "big.bin.001")


def _run(first, dest):
    results = []
    w = CombineWorker(first, dest)
    w.finished_combine.connect(lambda ok, msg: results.append((ok, msg)))
    w.run()  # synchronous: avoids thread timing in tests
    return results[0]


def test_combine_success_creates_output(tmp_path):
    first = _make_parts(tmp_path)
    dest = str(tmp_path / "out.bin")
    ok, _ = _run(first, dest)
    assert ok
    assert (tmp_path / "out.bin").read_bytes() == b"part1;part2;part3;"
    assert not [p for p in os.listdir(tmp_path) if p.startswith(".atb_combine_")]


def test_combine_refuses_dest_equal_to_part(tmp_path):
    first = _make_parts(tmp_path)
    part2 = str(tmp_path / "big.bin.002")
    ok, _ = _run(first, part2)
    assert not ok
    assert (tmp_path / "big.bin.002").read_bytes() == b"part2;"


def test_combine_cancel_preserves_existing_dest(tmp_path):
    first = _make_parts(tmp_path)
    dest = tmp_path / "out.bin"
    dest.write_bytes(b"PRECIOUS")
    w = CombineWorker(first, str(dest))
    w.cancel()
    results = []
    w.finished_combine.connect(lambda ok, msg: results.append(ok))
    w.run()
    assert results == [False]
    assert dest.read_bytes() == b"PRECIOUS"
    assert not [p for p in os.listdir(tmp_path) if p.startswith(".atb_combine_")]
