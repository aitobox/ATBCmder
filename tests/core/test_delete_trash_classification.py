"""Tests for issue #198: trash-error classification and skipped-item counts in DeleteWorker."""

from __future__ import annotations

import errno
from pathlib import Path
from unittest import mock

import pytest

from atbcmder.core.file_ops import DeleteWorker, TrashUnavailableError

classify = DeleteWorker._is_trash_unavailable_error


# --- real errors must never be offered permanent deletion -------------------

@pytest.mark.parametrize(
    "path",
    [
        "/Volumes/Data/a.txt",
        "/Users/me/Library/Application Support/App/x.db",
        "/Users/me/trash/notes.txt",
        "/Users/me/no trash here/b.txt",
        "/Volumes/not supported/c.txt",
    ],
)
def test_permission_error_is_not_trash_unavailable(path: str) -> None:
    exc = PermissionError(errno.EACCES, "Permission denied", path)
    assert classify(exc, path) is False
    # Same with the message-only form (no errno), as produced by some backends.
    assert classify(OSError(f"[Errno 13] Permission denied: '{path}'"), path) is False


def test_other_errno_errors_are_not_trash_unavailable() -> None:
    for code in (errno.ENOENT, errno.EBUSY, errno.EROFS, errno.ENOSPC):
        assert classify(OSError(code, "boom", "/Volumes/Trash/x"), "/Volumes/Trash/x") is False


def test_macos_permission_failure_reason_with_quoted_names() -> None:
    path = "/Volumes/Share/trash.txt"
    exc = OSError("You don’t have permission to access “trash.txt” in “Application Support”.")
    assert classify(exc, path) is False


def test_path_text_is_ignored_even_when_it_looks_like_a_phrase() -> None:
    path = "/Volumes/no trash/doesn't support.txt"
    assert classify(OSError(f"Something failed: {path}"), path) is False
    assert classify(OSError("doesn't support.txt: I/O error"), path) is False


# --- genuine "no trash on this volume" conditions still prompt ---------------

@pytest.mark.parametrize("code", [errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV, errno.ENOSYS])
def test_unsupported_errnos_are_trash_unavailable(code: int) -> None:
    assert classify(OSError(code, "nope", "/Volumes/Share/a"), "/Volumes/Share/a") is True


def test_send2trash_trash_permission_error_is_trash_unavailable() -> None:
    send2trash_exc = pytest.importorskip("send2trash.exceptions")
    exc = send2trash_exc.TrashPermissionError("/Volumes/Share/a")
    assert classify(exc, "/Volumes/Share/a") is True


def test_missing_backend_is_trash_unavailable() -> None:
    assert classify(TrashUnavailableError("Trash backend unavailable")) is True


@pytest.mark.parametrize(
    "message",
    [
        "The volume doesn’t have a Trash.",
        "The volume does not support a trash folder.",
        "Operation not supported",
        "Directory has no trash bin",
        "The volume doesn't support 'Trash' for 'a.txt'.",
        "该宗卷没有废纸篓。",
        "“a.txt”无法移到废纸篓，因为该宗卷不支持废纸篓。",
    ],
)
def test_macos_no_trash_messages_are_trash_unavailable(message: str) -> None:
    assert classify(OSError(message), "/Volumes/Share/a.txt") is True


# --- completion message counts ---------------------------------------------

def _run_worker(paths: list[str], trash_side_effect: Exception, resolution: str) -> tuple[bool, str]:
    worker = DeleteWorker(paths, use_trash=True)
    worker.resolve_no_trash(resolution, apply_to_all=True)
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    with mock.patch("atbcmder.platform.macos.send_to_trash", side_effect=trash_side_effect):
        worker.run()
    assert len(results) == 1
    return results[0]


def test_skipped_items_are_reported_separately(tmp_path: Path) -> None:
    files = [tmp_path / f"f{i}.txt" for i in range(3)]
    for f in files:
        f.write_text("x")
    ok, msg = _run_worker([str(f) for f in files], OSError(errno.ENOTSUP, "nope"), "skip")
    assert ok is True
    assert "Deleted 0 item(s)" in msg
    assert "skipped 3" in msg
    assert all(f.exists() for f in files)


def test_permanent_delete_after_confirmation_counts_deleted(tmp_path: Path) -> None:
    f = tmp_path / "a.txt"
    f.write_text("x")
    ok, msg = _run_worker([str(f)], OSError(errno.ENOTSUP, "nope"), "delete")
    assert ok is True
    assert msg == "Deleted 1 item(s)"
    assert not f.exists()


def test_permission_error_on_volumes_path_reports_error_without_prompt(tmp_path: Path) -> None:
    f = tmp_path / "Volumes" / "a.txt"
    f.parent.mkdir()
    f.write_text("x")
    worker = DeleteWorker([str(f)], use_trash=True)
    prompts: list[str] = []
    results: list[tuple[bool, str]] = []
    worker.trash_unavailable.connect(lambda p, m: prompts.append(p))
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    exc = PermissionError(errno.EACCES, "Permission denied", str(f))
    with mock.patch("atbcmder.platform.macos.send_to_trash", side_effect=exc):
        worker.run()
    assert prompts == []
    assert results and results[0][0] is False
    assert "Permission denied" in results[0][1]
    assert f.exists()
