"""Regression tests for P0-03 (IsDirChecker thread retirement) and P0-13 (SevenZipFileSystem)."""
from __future__ import annotations

import builtins
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
import io
from pathlib import Path
import threading
from unittest.mock import MagicMock

import py7zr
import pytest

from atbcmder.core import fs_model
from atbcmder.core.fs_model import FileSystemModel, IsDirChecker
from atbcmder.vfs import sevenzip_fs
from atbcmder.vfs.sevenzip_fs import SevenZipFileSystem


# ---------------------------------------------------------------------------
# P0-03: IsDirChecker retirement in FileSystemModel
# ---------------------------------------------------------------------------


def test_set_search_results_retires_running_mock_checkers(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hit = tmp_path / "hit.txt"
    hit.write_text("ok", encoding="utf-8")

    model = FileSystemModel()
    try:
        class _FullMockChecker:
            def __init__(self) -> None:
                self.result_ready = MagicMock()
                self.blocked: list[bool] = []
                self.interrupted = False
                self.deleted_immediately = False

            def isRunning(self) -> bool:
                return True

            def blockSignals(self, flag: bool) -> bool:
                self.blocked.append(flag)
                return False

            def requestInterruption(self) -> None:
                self.interrupted = True

            def deleteLater(self) -> None:
                self.deleted_immediately = True

        class _MinimalMockChecker:
            def __init__(self) -> None:
                self.result_ready = MagicMock()
                self.deleted_immediately = False

            def isRunning(self) -> bool:
                return True

            def deleteLater(self) -> None:
                self.deleted_immediately = True

        full_ch = _FullMockChecker()
        minimal_ch = _MinimalMockChecker()
        model._isdir_checkers.extend([full_ch, minimal_ch])  # type: ignore[list-item]

        retired: list[object] = []
        monkeypatch.setattr(
            fs_model,
            "delete_thread_when_finished",
            lambda t: retired.append(t),
        )

        model.set_search_results([str(hit)], search_name="Find")

        assert retired == [full_ch, minimal_ch]
        assert model._isdir_checkers == []
        assert full_ch.result_ready.disconnect.called
        assert minimal_ch.result_ready.disconnect.called
        assert full_ch.blocked == [True]
        assert full_ch.interrupted is True
        assert not full_ch.deleted_immediately
        assert not minimal_ch.deleted_immediately
    finally:
        model.shutdown()


def test_set_search_results_retires_real_running_isdir_checker(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()
    started = threading.Event()
    deleted_while_running: list[bool] = []

    class _BlockingChecker(IsDirChecker):
        def run(self) -> None:
            started.set()
            release.wait(timeout=5.0)
            super().run()

    monkeypatch.setattr(fs_model, "IsDirChecker", _BlockingChecker)

    retired: list[object] = []
    real_retire = fs_model.delete_thread_when_finished

    def _spy_retire(thread) -> None:
        retired.append(thread)
        real_retire(thread)

    monkeypatch.setattr(fs_model, "delete_thread_when_finished", _spy_retire)

    target_dir = tmp_path / "sub"
    target_dir.mkdir()
    hit = tmp_path / "found.txt"
    hit.write_text("hit", encoding="utf-8")

    model = FileSystemModel()
    try:
        model.navigate_to(str(target_dir))
        assert len(model._isdir_checkers) == 1
        checker = model._isdir_checkers[0]

        orig_delete_later = checker.deleteLater

        def _checked_delete_later() -> None:
            deleted_while_running.append(checker.isRunning())
            orig_delete_later()

        monkeypatch.setattr(checker, "deleteLater", _checked_delete_later)
        assert started.wait(timeout=3.0)

        model.set_search_results([str(hit)])

        assert retired == [checker]
        assert model._isdir_checkers == []
        assert checker.isInterruptionRequested() is True
        assert deleted_while_running == []
    finally:
        release.set()
        if "checker" in locals():
            checker.wait(3000)
        model.shutdown()


def test_remove_isdir_checker_running_vs_stopped(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()
    started = threading.Event()

    class _BlockingChecker(IsDirChecker):
        def run(self) -> None:
            started.set()
            release.wait(timeout=5.0)

    retired: list[object] = []
    real_retire = fs_model.delete_thread_when_finished

    def _spy_retire(thread) -> None:
        retired.append(thread)
        real_retire(thread)

    monkeypatch.setattr(fs_model, "delete_thread_when_finished", _spy_retire)

    model = FileSystemModel()
    running_ch = _BlockingChecker(str(tmp_path))
    stopped_ch = IsDirChecker(str(tmp_path))
    try:
        # 1. Running checker: retired without immediate deleteLater()
        running_deleted_while_active: list[bool] = []
        orig_running_del = running_ch.deleteLater

        def _running_del() -> None:
            running_deleted_while_active.append(running_ch.isRunning())
            orig_running_del()

        monkeypatch.setattr(running_ch, "deleteLater", _running_del)
        model._isdir_checkers.append(running_ch)
        running_ch.start()
        assert started.wait(timeout=3.0)

        model._remove_isdir_checker(running_ch)
        assert running_ch not in model._isdir_checkers
        assert running_deleted_while_active == []
        assert retired == [running_ch]

        # Idempotent when already removed
        model._remove_isdir_checker(running_ch)
        assert len(retired) == 2

        # 2. Stopped checker: removed and retired cleanly
        stopped_deleted_calls: list[bool] = []
        orig_stopped_del = stopped_ch.deleteLater

        def _stopped_del() -> None:
            stopped_deleted_calls.append(stopped_ch.isRunning())
            orig_stopped_del()

        monkeypatch.setattr(stopped_ch, "deleteLater", _stopped_del)
        model._isdir_checkers.append(stopped_ch)
        stopped_ch.start()
        assert stopped_ch.wait(3000)

        model._remove_isdir_checker(stopped_ch)
        assert stopped_ch not in model._isdir_checkers
        assert retired[-1] is stopped_ch
        assert stopped_deleted_calls == [False]
    finally:
        release.set()
        running_ch.wait(3000)
        stopped_ch.wait(3000)
        model.shutdown()


# ---------------------------------------------------------------------------
# P0-13: SevenZipFileSystem
# ---------------------------------------------------------------------------


def _build_sample_7z(path: Path, files: dict[str, bytes], dirs: list[Path] | None = None) -> None:
    with py7zr.SevenZipFile(path, "w") as sz:
        for d in dirs or []:
            sz.write(d, d.name)
        for name, data in files.items():
            sz.writestr(data, name)


def test_sevenzip_sequential_and_large_member_over_128kb(tmp_path: Path) -> None:
    arc = tmp_path / "large.7z"
    payload_large = bytes((i * 37) % 256 for i in range(256 * 1024))
    payload_small = b"hello 7z world"
    _build_sample_7z(
        arc,
        {
            "hello.txt": payload_small,
            "nested/big.bin": payload_large,
            "empty.bin": b"",
        },
    )

    fs = SevenZipFileSystem(str(arc))
    try:
        with fs._open("/nested/big.bin", "rb") as stream:
            got_large = stream.read()
        assert len(got_large) == 256 * 1024
        assert got_large == payload_large

        # Consecutive open must reset py7zr state cleanly
        with fs.open("/hello.txt", "rb") as stream:
            assert stream.read() == payload_small

        with fs.open("/nested/big.bin", "rb") as stream:
            assert stream.read() == payload_large

        with fs._open("/empty.bin", "rb") as stream:
            assert stream.read() == b""
    finally:
        fs.close()


def test_sevenzip_spool_spills_past_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arc = tmp_path / "spill.7z"
    payload = bytes((i * 13) % 256 for i in range(64 * 1024))
    _build_sample_7z(arc, {"spill.bin": payload})

    monkeypatch.setattr(sevenzip_fs, "_SPOOL_MAX_SIZE", 1024)

    fs = SevenZipFileSystem(str(arc))
    try:
        with fs._open("/spill.bin", "rb") as stream:
            assert getattr(stream, "_rolled", False) is True
            assert stream.read() == payload
    finally:
        fs.close()


def test_sevenzip_concurrent_multithreaded_reads(tmp_path: Path) -> None:
    arc = tmp_path / "concurrent.7z"
    members = {
        f"dir_{i}/file_{i}.bin": (f"item-{i}-".encode("ascii") * (30_000 if i == 0 else 200))
        for i in range(6)
    }
    _build_sample_7z(arc, members)

    fs = SevenZipFileSystem(str(arc))
    try:
        def _read_one(idx: int) -> tuple[str, bytes]:
            target = f"/dir_{idx}/file_{idx}.bin"
            info = fs.info(target)
            assert info["type"] == "file"
            assert f"/dir_{idx}" in fs.ls("/", detail=False)
            with fs.open(target, "rb") as stream:
                return target, stream.read()

        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(_read_one, i % 6) for i in range(24)]
            for fut in futures:
                target, data = fut.result()
                assert data == members[target.lstrip("/")]
    finally:
        fs.close()


def test_sevenzip_trailing_slash_dirs_dedup_and_o1_indexing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    @dataclass
    class _FakeInfo:
        filename: str
        uncompressed: int
        is_directory: bool
        creationtime: datetime | None = None
        lastwritetime: datetime | None = None

    explicit_ts = datetime(2025, 6, 1, 12, 0, tzinfo=timezone.utc)
    arc = tmp_path / "dirs.7z"
    sub = tmp_path / "subdir"
    sub.mkdir()
    _build_sample_7z(
        arc,
        {"subdir/inside.txt": b"inside", "deep/leaf/item.txt": b"leaf"},
        dirs=[sub],
    )

    fs = SevenZipFileSystem(str(arc))
    try:
        # Real archive directory verification
        assert "/subdir" in fs.ls("/", detail=False)
        assert fs.ls("/subdir", detail=False) == ["/subdir/inside.txt"]
        assert "/subdir" not in fs.ls("/subdir", detail=False)
        assert fs.info("/subdir")["type"] == "directory"
        assert fs.info("subdir/")["name"] == "/subdir"
        assert fs.info("/") == {"name": "/", "size": 0, "type": "directory"}

        # Reset cache and verify trailing-slash / out-of-order / backslash / duplicate handling
        fs.dir_cache = None
        fake_entries = [
            _FakeInfo("subdir/inside.txt", 6, False),
            _FakeInfo("subdir/", 0, False, creationtime=explicit_ts),  # trailing slash AFTER child
            _FakeInfo("subdir\\", 0, True),  # duplicate backslash variant
            _FakeInfo("win\\nested\\x.txt", 4, False),
            _FakeInfo("/", 0, True),
        ]
        monkeypatch.setattr(fs.sz, "list", lambda: fake_entries)

        root_names = fs.ls("/", detail=False)
        assert root_names.count("/subdir") == 1
        assert "/win" in root_names
        assert "/subdir/" not in root_names

        sub_names = fs.ls("/subdir", detail=False)
        assert sub_names == ["/subdir/inside.txt"]
        assert fs.ls("subdir/", detail=False) == ["/subdir/inside.txt"]
        assert fs.ls("/win/nested", detail=False) == ["/win/nested/x.txt"]

        sub_info = fs.info("/subdir/")
        assert sub_info["type"] == "directory"
        assert sub_info["name"] == "/subdir"
        assert sub_info["created"] == pytest.approx(explicit_ts.timestamp())
        assert fs._entries_by_path["/subdir"] is sub_info
        assert fs._raw_name_by_path["/win/nested/x.txt"] == "win\\nested\\x.txt"
    finally:
        fs.close()


def test_sevenzip_open_missing_and_directory_errors(tmp_path: Path) -> None:
    arc = tmp_path / "errors.7z"
    sub = tmp_path / "subdir"
    sub.mkdir()
    _build_sample_7z(arc, {"subdir/file.txt": b"data"}, dirs=[sub])

    fs = SevenZipFileSystem(str(arc))
    try:
        with pytest.raises(FileNotFoundError):
            fs._open("/missing.txt")
        with pytest.raises(FileNotFoundError):
            fs.info("/missing.txt")
        with pytest.raises(IsADirectoryError):
            fs._open("/subdir")
        with pytest.raises(IsADirectoryError):
            fs._open("/subdir/")
        with pytest.raises(IsADirectoryError):
            fs._open("/")
        with pytest.raises(NotImplementedError):
            fs._open("/subdir/file.txt", mode="wb")
    finally:
        fs.close()


def test_sevenzip_corrupt_archive_closes_owned_stream_without_fd_leak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "corrupt.7z"
    bad.write_bytes(b"definitely-not-a-valid-7z-archive")

    opened_streams: list[io.BufferedReader] = []
    real_open = builtins.open

    def _tracking_open(file, mode="r", *args, **kwargs):
        stream = real_open(file, mode, *args, **kwargs)
        if str(file) == str(bad):
            opened_streams.append(stream)
        return stream

    monkeypatch.setattr(builtins, "open", _tracking_open)

    with pytest.raises(Exception):
        SevenZipFileSystem(str(bad))

    assert len(opened_streams) == 1
    assert opened_streams[0].closed is True

    # Caller-provided stream must NOT be closed on failure
    external = io.BytesIO(b"corrupt-bytes")
    with pytest.raises(Exception):
        SevenZipFileSystem(external)
    assert external.closed is False


def test_sevenzip_close_idempotent_and_ownership(tmp_path: Path) -> None:
    arc = tmp_path / "close_test.7z"
    _build_sample_7z(arc, {"hello.txt": b"hi"})

    fs_owned = SevenZipFileSystem(str(arc))
    assert fs_owned._owns_f is True
    assert not fs_owned.f.closed
    fs_owned.close()
    assert fs_owned.f.closed is True
    fs_owned.close()  # idempotent second close must not raise
    with pytest.raises(ValueError):
        fs_owned._open("/hello.txt")

    with open(arc, "rb") as external:
        fs_borrowed = SevenZipFileSystem(external)
        assert fs_borrowed._owns_f is False
        fs_borrowed.close()
        fs_borrowed.close()
        assert external.closed is False


def test_sevenzip_py7zr_lt_1_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arc = tmp_path / "legacy.7z"
    _build_sample_7z(arc, {"hello.txt": b"unused"})

    fs = SevenZipFileSystem(str(arc))
    try:
        monkeypatch.delattr(py7zr.io, "WriterFactory", raising=False)
        monkeypatch.setattr(
            fs.sz,
            "read",
            lambda targets=None: {"hello.txt": io.BytesIO(b"legacy-bytes")},
            raising=False,
        )
        with fs._open("/hello.txt", "rb") as stream:
            assert stream.read() == b"legacy-bytes"
    finally:
        fs.close()


def test_sevenzip_fsspec_registration_and_predicates(tmp_path: Path) -> None:
    import fsspec

    arc = tmp_path / "registered.7z"
    sub = tmp_path / "folder"
    sub.mkdir()
    _build_sample_7z(arc, {"folder/note.txt": "hello text".encode("utf-8")}, dirs=[sub])

    fs = fsspec.filesystem("7zip", fo=str(arc))
    try:
        assert isinstance(fs, SevenZipFileSystem)
        assert fs.exists("/")
        assert fs.isdir("/")
        assert fs.exists("/folder")
        assert fs.isdir("/folder")
        assert not fs.isfile("/folder")
        assert fs.exists("/folder/note.txt")
        assert fs.isfile("/folder/note.txt")
        assert not fs.isdir("/folder/note.txt")
        assert not fs.exists("/nope.txt")
        with fs.open("7zip:///folder/note.txt", "r", encoding="utf-8") as txt:
            assert txt.read() == "hello text"
    finally:
        fs.close()
