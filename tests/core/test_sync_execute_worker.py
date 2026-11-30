"""SyncExecuteWorker collision, cancellation and error paths, exercised through its split helpers."""
from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from atbcmder.core.sync_dirs_common import (
    OP_COPY_LEFT,
    OP_COPY_RIGHT,
    OP_DELETE_BOTH,
    OP_DELETE_RIGHT,
    SyncDiffItem,
    _path_snapshot,
)
from atbcmder.core.sync_dirs_workers import SyncExecuteWorker, _direct_children


@pytest.fixture()
def twin_dirs(tmp_path: Path) -> tuple[Path, Path]:
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    return left, right


def _copy_diff(name: str, left: Path, right: Path, operation: str = OP_COPY_RIGHT) -> SyncDiffItem:
    return SyncDiffItem(name, operation, "copy", str(left / name), str(right / name))


def _run(worker: SyncExecuteWorker) -> tuple[bool, str, int]:
    results: list[tuple[bool, str, int]] = []
    worker.finished_sync.connect(lambda ok, message, errors: results.append((ok, message, errors)))
    worker.run()
    assert len(results) == 1
    return results[0]


def _answer_overwrites(worker: SyncExecuteWorker, answers: list[str]) -> list[str]:
    """Reply to each overwrite prompt in turn; returns the destinations that were asked about."""
    asked: list[str] = []

    def reply(src, dst, src_size, src_mtime, dst_size, dst_mtime, event, response) -> None:
        asked.append(dst)
        response[0] = answers[len(asked) - 1]
        event.set()

    worker.request_overwrite_confirm.connect(reply)
    return asked


def _leftover_stages(root: Path) -> list[Path]:
    return [p for p in root.rglob(".atbcmder-sync-*")]


# --- collisions -------------------------------------------------------------------------------


def test_overwrite_all_stops_asking_for_later_collisions(twin_dirs) -> None:
    left, right = twin_dirs
    for name in ("a.txt", "b.txt"):
        (left / name).write_text(f"new {name}")
        (right / name).write_text(f"old {name}")
    worker = SyncExecuteWorker(
        [_copy_diff("a.txt", left, right), _copy_diff("b.txt", left, right)],
        str(left),
        str(right),
        confirm_overwrites=True,
    )
    asked = _answer_overwrites(worker, ["overwrite_all"])

    ok, _message, errors = _run(worker)

    assert (ok, errors, worker.success_count) == (True, 0, 2)
    assert asked == [str(right / "a.txt")]
    assert (right / "b.txt").read_text() == "new b.txt"


def test_skip_all_leaves_every_later_collision_untouched(twin_dirs) -> None:
    left, right = twin_dirs
    for name in ("a.txt", "b.txt"):
        (left / name).write_text(f"new {name}")
        (right / name).write_text(f"old {name}")
    (left / "c.txt").write_text("no collision")
    diffs = [_copy_diff(name, left, right) for name in ("a.txt", "b.txt", "c.txt")]
    worker = SyncExecuteWorker(diffs, str(left), str(right), confirm_overwrites=True)
    asked = _answer_overwrites(worker, ["skip_all"])

    ok, _message, _errors = _run(worker)

    assert ok and asked == [str(right / "a.txt")]
    assert (right / "a.txt").read_text() == "old a.txt"
    assert (right / "b.txt").read_text() == "old b.txt"
    assert (right / "c.txt").read_text() == "no collision"
    assert worker.success_count == 1


def test_cancel_at_overwrite_prompt_stops_before_copying(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "a.txt").write_text("new")
    (right / "a.txt").write_text("old")
    (left / "b.txt").write_text("later")
    worker = SyncExecuteWorker(
        [_copy_diff("a.txt", left, right), _copy_diff("b.txt", left, right)],
        str(left),
        str(right),
        confirm_overwrites=True,
    )
    _answer_overwrites(worker, ["cancel"])

    ok, message, _errors = _run(worker)

    assert not ok and message == "Cancelled."
    assert (right / "a.txt").read_text() == "old"
    assert not (right / "b.txt").exists()


def test_copy_left_prompts_with_right_side_as_source(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "a.txt").write_text("old left")
    (right / "a.txt").write_text("newer right")
    worker = SyncExecuteWorker(
        [_copy_diff("a.txt", left, right, OP_COPY_LEFT)], str(left), str(right), confirm_overwrites=True
    )
    asked = _answer_overwrites(worker, ["overwrite"])

    ok, _message, _errors = _run(worker)

    assert ok and asked == [str(left / "a.txt")]
    assert (left / "a.txt").read_text() == "newer right"


def test_overwrite_replaces_file_atomically_and_keeps_mode(twin_dirs) -> None:
    left, right = twin_dirs
    source = left / "run.sh"
    source.write_text("#!/bin/sh\necho new\n")
    source.chmod(0o750)
    (right / "run.sh").write_text("old")
    worker = SyncExecuteWorker([_copy_diff("run.sh", left, right)], str(left), str(right))

    ok, _message, _errors = _run(worker)

    assert ok
    assert (right / "run.sh").read_text() == source.read_text()
    assert stat.S_IMODE((right / "run.sh").stat().st_mode) == 0o750
    assert _leftover_stages(right) == []


def test_type_conflict_is_refused_before_any_change(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "item").write_text("file on the left")
    (right / "item").mkdir()
    (left / "other.txt").write_text("would be copied")
    worker = SyncExecuteWorker(
        [_copy_diff("other.txt", left, right), _copy_diff("item", left, right)], str(left), str(right)
    )

    ok, message, errors = _run(worker)

    assert (ok, errors) == (False, 1)
    assert "Type conflicts" in message
    assert not (right / "other.txt").exists()


# --- cancellation -----------------------------------------------------------------------------


def test_cancel_mid_stream_keeps_destination_and_removes_staging(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "big.bin").write_bytes(os.urandom(3 * 1024 * 1024))
    (right / "big.bin").write_bytes(b"original")
    worker = SyncExecuteWorker([_copy_diff("big.bin", left, right)], str(left), str(right))
    chunks: list[int] = []

    def cancel_after_first_chunk(path, copied, total) -> None:
        chunks.append(copied)
        worker.cancel()

    worker.progress_bytes.connect(cancel_after_first_chunk)

    ok, message, _errors = _run(worker)

    assert not ok and message == "Cancelled."
    assert chunks == [1024 * 1024]
    assert (right / "big.bin").read_bytes() == b"original"
    assert _leftover_stages(right) == []


def test_cancel_inside_directory_copy_stops_before_next_child(twin_dirs) -> None:
    left, right = twin_dirs
    tree = left / "tree"
    tree.mkdir()
    for name in ("a.txt", "b.txt", "c.txt"):
        (tree / name).write_text(name)
    diff = SyncDiffItem(
        "tree", OP_COPY_RIGHT, "copy", str(tree), str(right / "tree"), is_directory=True, left_is_dir=True
    )
    worker = SyncExecuteWorker([diff], str(left), str(right))
    worker.progress_bytes.connect(lambda *_: worker.cancel())

    ok, message, _errors = _run(worker)

    assert not ok and message == "Cancelled."
    assert sorted(p.name for p in (right / "tree").iterdir()) == []
    assert worker.success_count == 0


# --- errors -----------------------------------------------------------------------------------


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs FIFOs")
def test_special_source_file_is_reported_and_run_continues(twin_dirs) -> None:
    left, right = twin_dirs
    os.mkfifo(left / "pipe")
    (left / "ok.txt").write_text("fine")
    worker = SyncExecuteWorker(
        [_copy_diff("pipe", left, right), _copy_diff("ok.txt", left, right)], str(left), str(right)
    )

    ok, _message, errors = _run(worker)

    assert (ok, errors, worker.success_count) == (False, 1, 1)
    assert "pipe" in worker.errors[0] and "regular files" in worker.errors[0]
    assert (right / "ok.txt").read_text() == "fine"
    assert not (right / "pipe").exists()
    assert _leftover_stages(right) == []


def test_source_growing_during_copy_is_rejected(twin_dirs) -> None:
    left, right = twin_dirs
    source = left / "log.txt"
    source.write_bytes(b"x" * (2 * 1024 * 1024))
    (right / "log.txt").write_text("previous")
    worker = SyncExecuteWorker([_copy_diff("log.txt", left, right)], str(left), str(right))

    def append_once(path, copied, total) -> None:
        if copied == 1024 * 1024:
            with open(source, "ab") as handle:
                handle.write(b"appended")

    worker.progress_bytes.connect(append_once)

    ok, _message, errors = _run(worker)

    assert (ok, errors) == (False, 1)
    assert "changed while it was being copied" in worker.errors[0]
    assert (right / "log.txt").read_text() == "previous"
    assert _leftover_stages(right) == []


def test_source_replaced_after_snapshot_marks_run_stale(twin_dirs) -> None:
    left, right = twin_dirs
    source = left / "a.txt"
    source.write_text("reviewed")
    diff = _copy_diff("a.txt", left, right)._replace(
        left_snapshot=_path_snapshot(str(source)),
        right_snapshot=None,
        snapshot_captured=True,
    )
    source.unlink()
    source.write_text("swapped after review")
    worker = SyncExecuteWorker([diff], str(left), str(right))

    ok, message, _errors = _run(worker)

    assert not ok and worker.stale_detected
    assert "compare again" in message
    assert not (right / "a.txt").exists()


# --- deletes ----------------------------------------------------------------------------------


def test_delete_both_counts_once_and_skips_missing_side(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "gone.txt").write_text("left only")
    diff = SyncDiffItem("gone.txt", OP_DELETE_BOTH, "delete", str(left / "gone.txt"), str(right / "gone.txt"))
    worker = SyncExecuteWorker([diff], str(left), str(right))

    ok, _message, _errors = _run(worker)

    assert ok and worker.success_count == 1
    assert not (left / "gone.txt").exists()


def test_delete_of_already_missing_path_is_not_counted(twin_dirs) -> None:
    left, right = twin_dirs
    diff = SyncDiffItem("x.txt", OP_DELETE_RIGHT, "delete", str(left / "x.txt"), str(right / "x.txt"))
    worker = SyncExecuteWorker([diff], str(left), str(right))

    ok, _message, _errors = _run(worker)

    assert ok and worker.success_count == 0


# --- helpers ----------------------------------------------------------------------------------


def test_direct_children_rebases_each_subtree(tmp_path: Path) -> None:
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "inner.txt").write_text("1")
    (tmp_path / "a.txt").write_text("2")
    snapshot = _path_snapshot(str(tmp_path))
    assert snapshot is not None

    children = list(_direct_children(snapshot))

    assert [(name, is_dir) for name, is_dir, _ in children] == [("a.txt", False), ("b", True)]
    b_subtree = children[1][2]
    assert sorted(str(entry[0]) for entry in b_subtree) == ["", "inner.txt"]
    assert b_subtree == _path_snapshot(str(tmp_path / "b"))
