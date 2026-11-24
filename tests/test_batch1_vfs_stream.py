"""Batch 1 regression tests for P0-05, P0-06, P0-11, P0-12 on StreamCopyWorker and NetworkTransferWorker."""
from __future__ import annotations

import os
import signal
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from fsspec.implementations.local import LocalFileSystem
from fsspec.implementations.memory import MemoryFileSystem

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL
from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager


@pytest.fixture(autouse=True)
def _fresh_vfs() -> None:
    VFSManager.reset_instance()


class _InMemoryVFS(BaseNetworkVFS):
    """Minimal in-memory BaseNetworkVFS supporting dirs, files, stat, download, upload, rename, and remove."""

    def __init__(self, scheme: str = "sftp") -> None:
        super().__init__(VFSURL(scheme=scheme, user="u", password="", host="h", port=22, path="/"))
        self._connected = True
        self.dirs: set[str] = {"/"}
        self.files: dict[str, bytes] = {}
        self.mtimes: dict[str, float] = {}

    def connect(self) -> bool:
        return True

    def close(self) -> None:
        pass

    def add_dir(self, path: str) -> None:
        self.dirs.add(path.rstrip("/") or "/")

    def add_file(self, path: str, data: bytes = b"x", mtime: float = 100.0) -> None:
        self.files[path] = data
        self.mtimes[path] = mtime

    def stat(self, path: str) -> RemoteEntry | None:
        norm = path.rstrip("/") or "/"
        name = norm.rsplit("/", 1)[-1]
        if norm in self.dirs:
            return RemoteEntry(name=name or "/", path=norm, is_dir=True)
        if norm in self.files:
            return RemoteEntry(
                name=name,
                path=norm,
                is_dir=False,
                size=len(self.files[norm]),
                mtime=self.mtimes.get(norm, 100.0),
            )
        return None

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        norm = path.rstrip("/") or "/"
        prefix = "/" if norm == "/" else norm + "/"
        entries: list[RemoteEntry] = []
        for d in sorted(self.dirs):
            if d != norm and d.startswith(prefix) and "/" not in d[len(prefix):]:
                entries.append(RemoteEntry(name=d[len(prefix):], path=d, is_dir=True))
        for f, data in sorted(self.files.items()):
            if f.startswith(prefix) and "/" not in f[len(prefix):]:
                entries.append(
                    RemoteEntry(
                        name=f[len(prefix):],
                        path=f,
                        is_dir=False,
                        size=len(data),
                        mtime=self.mtimes.get(f, 100.0),
                    )
                )
        return entries

    def download(self, remote_path: str, local_path: str, progress_callback=None) -> bool:
        if remote_path not in self.files:
            return False
        data = self.files[remote_path]
        Path(local_path).write_bytes(data)
        if progress_callback:
            progress_callback(len(data), len(data))
        return True

    def upload(self, local_path: str, remote_path: str, progress_callback=None) -> bool:
        data = Path(local_path).read_bytes()
        self.files[remote_path] = data
        self.mtimes[remote_path] = 200.0
        if progress_callback:
            progress_callback(len(data), len(data))
        return True

    def mkdir(self, path: str) -> bool:
        self.dirs.add(path.rstrip("/") or "/")
        return True

    def rmdir(self, path: str) -> bool:
        norm = path.rstrip("/") or "/"
        if norm in self.dirs and not self.listdir(norm):
            self.dirs.discard(norm)
            return True
        return False

    def remove(self, path: str) -> bool:
        if path in self.files:
            del self.files[path]
            self.mtimes.pop(path, None)
            return True
        return False

    def rename(self, old_path: str, new_path: str) -> bool:
        if old_path in self.files:
            self.files[new_path] = self.files.pop(old_path)
            self.mtimes[new_path] = self.mtimes.pop(old_path, 100.0)
            return True
        if old_path in self.dirs:
            self.dirs.discard(old_path)
            self.dirs.add(new_path)
            return True
        return False


def _run_stream(worker: StreamCopyWorker) -> tuple[list[tuple[bool, str]], list[tuple[str, str]], list[str]]:
    finished: list[tuple[bool, str]] = []
    conflicts: list[tuple[str, str]] = []
    failures: list[str] = []
    worker.finished.connect(lambda ok, msg: finished.append((ok, msg)))
    worker.conflict_detected.connect(lambda s, d: (conflicts.append((s, d)), worker.wake_for_conflict("cancel")))
    worker.operation_failed.connect(failures.append)
    worker.run()
    return finished, conflicts, failures


def _run_network(
    worker: NetworkTransferWorker,
    vfs_map: dict[str, _InMemoryVFS] | _InMemoryVFS | None = None,
    conflict_answer: str = "cancel",
) -> tuple[list[tuple[bool, str]], list[tuple[str, str]]]:
    finished: list[tuple[bool, str]] = []
    conflicts: list[tuple[str, str]] = []
    worker.finished.connect(lambda ok, msg: finished.append((ok, msg)))
    worker.conflict_detected.connect(
        lambda s, d: (conflicts.append((s, d)), worker.resolve_conflict(conflict_answer))
    )

    if vfs_map is None:
        worker.run()
    elif isinstance(vfs_map, _InMemoryVFS):
        with patch.object(VFSSessionCache, "get_or_connect", return_value=vfs_map):
            worker.run()
    else:
        def _lookup(url: str) -> _InMemoryVFS:
            for key, vfs in vfs_map.items():
                if key in url:
                    return vfs
            raise AssertionError(f"Unexpected VFS url: {url}")

        with patch.object(VFSSessionCache, "get_or_connect", side_effect=_lookup):
            worker.run()

    return finished, conflicts


def _run_with_alarm(func, timeout_s: int = 10) -> None:
    def _on_alarm(signum, frame):  # noqa: ARG001
        raise TimeoutError("Operation hung (FIFO opened?)")

    prev = signal.signal(signal.SIGALRM, _on_alarm)
    signal.alarm(timeout_s)
    try:
        func()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prev)


# --- TASK A: P0-05 (StreamCopyWorker case-insensitive APFS & broken symlink checks) --------


def test_p0_05_apfs_case_insensitive_safe_exists_skip_and_overwrite(tmp_path: Path) -> None:
    src = tmp_path / "src" / "file.txt"
    dst_dir = tmp_path / "dst"
    src.parent.mkdir()
    dst_dir.mkdir()
    src.write_bytes(b"new-payload")
    existing = dst_dir / "File.txt"
    existing.write_bytes(b"old-payload")

    if not (dst_dir / "file.txt").exists():
        pytest.skip("Underlying filesystem is case-sensitive")

    # SKIP must detect File.txt case-insensitively and leave it untouched.
    worker_skip = StreamCopyWorker(
        [str(src)],
        str(dst_dir),
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
    )
    finished, conflicts, _ = _run_stream(worker_skip)
    assert finished[-1][0] is True
    assert conflicts == []
    assert existing.read_bytes() == b"old-payload"

    # RENAME_COPIED must detect both File.txt and File (1).txt case-insensitively.
    (dst_dir / "File (1).txt").write_bytes(b"taken")
    worker_rename = StreamCopyWorker(
        [str(src)],
        str(dst_dir),
        options=CopyOptions(conflict_file=ConflictMode.RENAME_COPIED),
    )
    finished_r, _, _ = _run_stream(worker_rename)
    assert finished_r[-1][0] is True
    assert existing.read_bytes() == b"old-payload"
    assert (dst_dir / "File (1).txt").read_bytes() == b"taken"
    assert (dst_dir / "file (2).txt").read_bytes() == b"new-payload"

    # OVERWRITE must recognize existing target and overwrite cleanly.
    worker_ow = StreamCopyWorker(
        [str(src)],
        str(dst_dir),
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
    )
    finished_ow, _, _ = _run_stream(worker_ow)
    assert finished_ow[-1][0] is True
    assert existing.read_bytes() == b"new-payload"


def test_p0_05_stream_copy_detects_broken_symlink_conflict(tmp_path: Path) -> None:
    src = tmp_path / "src" / "link.txt"
    dst_dir = tmp_path / "dst"
    src.parent.mkdir()
    dst_dir.mkdir()
    src.write_bytes(b"new")
    broken = dst_dir / "link.txt"
    broken.symlink_to(tmp_path / "missing_target")

    worker = StreamCopyWorker(
        [str(src)],
        str(dst_dir),
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
    )
    finished, _, _ = _run_stream(worker)
    assert finished[-1][0] is True
    assert broken.is_symlink() and not broken.exists()


def test_p0_05_apfs_case_differing_self_or_descendant_rejected(tmp_path: Path) -> None:
    folder = tmp_path / "Folder"
    sub = folder / "sub"
    sub.mkdir(parents=True)
    (folder / "keep.txt").write_text("precious", encoding="utf-8")

    case_diff_dir = tmp_path / "folder"
    if not case_diff_dir.exists():
        pytest.skip("Underlying filesystem is case-sensitive")

    local_fs = LocalFileSystem()
    assert StreamCopyWorker._is_self_or_descendant(
        local_fs, str(folder), local_fs, str(case_diff_dir / "sub" / "Folder")
    )
    assert not StreamCopyWorker._is_self_or_descendant(
        local_fs, str(folder), local_fs, str(tmp_path / "Folder2" / "sub")
    )

    worker = StreamCopyWorker([str(folder)], str(case_diff_dir / "sub"), is_move=True)
    finished, _, failures = _run_stream(worker)
    assert finished[-1][0] is False
    assert failures
    assert (folder / "keep.txt").read_text(encoding="utf-8") == "precious"
    assert not (sub / "Folder").exists()


# --- TASK C: StreamCopyWorker rename_to & dest_may_be_file ------------------------------


def test_p0_06_stream_copy_rename_to_target_conflict_and_source_untouched(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()

    src_file = src_dir / "a.txt"
    src_file.write_text("from-src", encoding="utf-8")
    pre_existing_src_name = dst_dir / "a.txt"
    pre_existing_src_name.write_text("keep-a", encoding="utf-8")

    # Non-conflicting rename_to leaves dst/a.txt untouched and creates dst/renamed.txt.
    worker1 = StreamCopyWorker(
        [str(src_file)],
        str(dst_dir),
        is_move=False,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
        rename_to="renamed.txt",
    )
    finished1, conflicts1, _ = _run_stream(worker1)
    assert finished1[-1][0] is True
    assert conflicts1 == []
    assert pre_existing_src_name.read_text(encoding="utf-8") == "keep-a"
    assert (dst_dir / "renamed.txt").read_text(encoding="utf-8") == "from-src"

    # When dst/renamed.txt already exists with SKIP on move, keep both dst files and keep src_file!
    (dst_dir / "renamed.txt").write_text("keep-renamed", encoding="utf-8")
    worker2 = StreamCopyWorker(
        [str(src_file)],
        str(dst_dir),
        is_move=True,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
        rename_to="renamed.txt",
    )
    finished2, _, _ = _run_stream(worker2)
    assert finished2[-1][0] is True
    assert pre_existing_src_name.read_text(encoding="utf-8") == "keep-a"
    assert (dst_dir / "renamed.txt").read_text(encoding="utf-8") == "keep-renamed"
    assert src_file.read_text(encoding="utf-8") == "from-src"

    # OVERWRITE + move replaces dst/renamed.txt and deletes src_file while leaving dst/a.txt intact.
    worker3 = StreamCopyWorker(
        [str(src_file)],
        str(dst_dir),
        is_move=True,
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
        rename_to="renamed.txt",
    )
    finished3, _, _ = _run_stream(worker3)
    assert finished3[-1][0] is True
    assert pre_existing_src_name.read_text(encoding="utf-8") == "keep-a"
    assert (dst_dir / "renamed.txt").read_text(encoding="utf-8") == "from-src"
    assert not src_file.exists()


@pytest.mark.parametrize("bad_name", [".", "..", "sub/file.txt", "sub\\file.txt"])
def test_p0_06_stream_copy_rejects_invalid_rename_to(tmp_path: Path, bad_name: str) -> None:
    src = tmp_path / "a.txt"
    src.write_text("data", encoding="utf-8")
    dst = tmp_path / "dst"
    dst.mkdir()

    worker = StreamCopyWorker([str(src)], str(dst), rename_to=bad_name)
    finished, _, failures = _run_stream(worker)
    assert finished[-1][0] is False
    assert failures


def test_p0_06_stream_copy_dest_may_be_file_on_vfs() -> None:
    root = f"/sc_dmbf_{uuid.uuid4().hex[:8]}"
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/src/a.txt", b"new-content")
    mem.makedirs(f"{root}/dst", exist_ok=True)
    mem.pipe(f"{root}/dst/a.txt", b"pre-existing-a")

    # 1. Non-existent target file path -> writes directly to renamed.txt
    w1 = StreamCopyWorker(
        [f"memory://{root}/src/a.txt"],
        f"memory://{root}/dst/renamed.txt",
        dest_may_be_file=True,
    )
    fin1, _, _ = _run_stream(w1)
    assert fin1[-1][0] is True
    assert mem.cat(f"{root}/dst/renamed.txt") == b"new-content"
    assert mem.cat(f"{root}/dst/a.txt") == b"pre-existing-a"

    # 2. Existing file target with SKIP -> does not overwrite
    mem.pipe(f"{root}/dst/renamed.txt", b"keep-existing")
    w2 = StreamCopyWorker(
        [f"memory://{root}/src/a.txt"],
        f"memory://{root}/dst/renamed.txt",
        is_move=True,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
        dest_may_be_file=True,
    )
    fin2, _, _ = _run_stream(w2)
    assert fin2[-1][0] is True
    assert mem.cat(f"{root}/dst/renamed.txt") == b"keep-existing"
    assert mem.cat(f"{root}/src/a.txt") == b"new-content"

    # 3. Existing directory target -> copies inside directory as a.txt
    mem.makedirs(f"{root}/existing_dir", exist_ok=True)
    w3 = StreamCopyWorker(
        [f"memory://{root}/src/a.txt"],
        f"memory://{root}/existing_dir",
        dest_may_be_file=True,
    )
    fin3, _, _ = _run_stream(w3)
    assert fin3[-1][0] is True
    assert mem.cat(f"{root}/existing_dir/a.txt") == b"new-content"


# --- TASK B: P0-11 & P0-12 on NetworkTransferWorker --------------------------------------


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs POSIX FIFOs")
def test_p0_11_network_transfer_skips_local_fifo_without_hanging(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    (src_dir / "ok.txt").write_bytes(b"ok")
    fifo = src_dir / "pipe"
    os.mkfifo(fifo)

    worker = NetworkTransferWorker([str(src_dir)], str(dst_dir), move=True)
    results: list = []
    _run_with_alarm(lambda: results.extend(_run_network(worker)))
    finished, _ = results[0], results[1]
    assert finished[-1][0] is False
    assert (dst_dir / "src" / "ok.txt").read_bytes() == b"ok"
    assert not (dst_dir / "src" / "pipe").exists()
    assert fifo.exists()  # source FIFO preserved because move saw special-file skip
    assert any("pipe" in err for err in worker._errors)


def test_p0_11_network_transfer_local_and_vfs_dangling_symlink_conflicts(tmp_path: Path) -> None:
    src_file = tmp_path / "src.txt"
    src_file.write_bytes(b"fresh-data")
    dst_dir = tmp_path / "dst"
    dst_dir.mkdir()

    # Local -> Local dangling symlink: SKIP preserves, OVERWRITE_OLDER doesn't crash, OVERWRITE replaces.
    local_link = dst_dir / "src.txt"
    local_link.symlink_to(tmp_path / "missing1")

    w_skip = NetworkTransferWorker(
        [str(src_file)], str(dst_dir), move=False, options=CopyOptions(conflict_file=ConflictMode.SKIP),
    )
    fin_skip, _ = _run_network(w_skip)
    assert fin_skip[-1][0] is True
    assert local_link.is_symlink() and not local_link.exists()

    # OVERWRITE_OLDER must never raise FileNotFoundError on a dangling symlink.
    future = time.time() + 100
    os.utime(src_file, (future, future))
    w_older = NetworkTransferWorker(
        [str(src_file)],
        str(dst_dir),
        move=False,
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE_OLDER),
    )
    fin_older, _ = _run_network(w_older)
    assert fin_older[-1][0] is True
    assert not local_link.is_symlink() and local_link.read_bytes() == b"fresh-data"

    # Explicit OVERWRITE on another local dangling symlink replaces atomically.
    local_link2 = tmp_path / "dst2" / "src.txt"
    local_link2.parent.mkdir()
    local_link2.symlink_to(tmp_path / "missing_ow")
    w_local_ow = NetworkTransferWorker(
        [str(src_file)],
        str(local_link2.parent),
        move=False,
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
    )
    fin_local_ow, _ = _run_network(w_local_ow)
    assert fin_local_ow[-1][0] is True
    assert not local_link2.is_symlink() and local_link2.read_bytes() == b"fresh-data"

    # VFS -> Local dangling symlink: ASK detects conflict, SKIP keeps link & remote src, OVERWRITE replaces & moves.
    vfs = _InMemoryVFS()
    vfs.add_dir("/remote")
    vfs.add_file("/remote/item.txt", b"remote-data")
    vfs_link = dst_dir / "item.txt"
    vfs_link.symlink_to(tmp_path / "missing2")

    w_ask = NetworkTransferWorker(
        ["vfs://sftp://h/remote/item.txt"],
        str(dst_dir),
        move=True,
        options=CopyOptions(conflict_file=ConflictMode.ASK),
    )
    _, ask_conflicts = _run_network(w_ask, vfs, conflict_answer="skip")
    assert len(ask_conflicts) == 1
    assert vfs_link.is_symlink() and not vfs_link.exists()
    assert "/remote/item.txt" in vfs.files

    w_ow = NetworkTransferWorker(
        ["vfs://sftp://h/remote/item.txt"],
        str(dst_dir),
        move=True,
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
    )
    fin_vfs_ow, _ = _run_network(w_ow, vfs)
    assert fin_vfs_ow[-1][0] is True
    assert not vfs_link.is_symlink() and vfs_link.read_bytes() == b"remote-data"
    assert "/remote/item.txt" not in vfs.files


@pytest.mark.parametrize("bad_remote", ["/..", "/.", "/"])
def test_p0_12_network_transfer_rejects_unsafe_top_level_names(tmp_path: Path, bad_remote: str) -> None:
    dst_dir = tmp_path / "dst"
    dst_dir.mkdir()
    vfs = _InMemoryVFS()
    vfs.add_file("/../pwned.txt", b"evil")
    vfs.add_file("/pwned.txt", b"evil")

    worker = NetworkTransferWorker([f"vfs://sftp://h{bad_remote}"], str(dst_dir))
    finished, _ = _run_network(worker, vfs)
    assert finished[-1][0] is False
    assert any("unsafe" in e.lower() for e in worker._errors)
    assert not (tmp_path / "pwned.txt").exists()
    assert not (dst_dir / "pwned.txt").exists()

    # Local -> VFS and VFS -> VFS also reject unsafe rename_to / remote names.
    local_src = tmp_path / "ok.txt"
    local_src.write_bytes(b"ok")
    w_bad_ul = NetworkTransferWorker([str(local_src)], "vfs://sftp://h/remote", rename_to="../evil.txt")
    fin_ul, _ = _run_network(w_bad_ul, vfs)
    assert fin_ul[-1][0] is False
    assert "/evil.txt" not in vfs.files

    vfs.add_dir("/dst")
    w_bad_vv = NetworkTransferWorker(["vfs://sftp://h/.."], "vfs://sftp://h/dst")
    fin_vv, _ = _run_network(w_bad_vv, vfs)
    assert fin_vv[-1][0] is False
    assert any("unsafe" in e.lower() for e in w_bad_vv._errors)


def test_p0_12_network_transfer_rejects_local_and_vfs_self_descendant(tmp_path: Path) -> None:
    # Local -> Local (case-differing on APFS, or exact-case fallback)
    src_folder = tmp_path / "Folder"
    sub = src_folder / "sub"
    sub.mkdir(parents=True)
    (src_folder / "a.txt").write_text("keep", encoding="utf-8")

    target_parent = tmp_path / "folder" / "sub"
    if not target_parent.exists():
        target_parent = sub

    w_local = NetworkTransferWorker([str(src_folder)], str(target_parent), move=True)
    fin_l, _ = _run_network(w_local)
    assert fin_l[-1][0] is False
    assert any("into itself" in e for e in w_local._errors)
    assert (src_folder / "a.txt").read_text(encoding="utf-8") == "keep"
    assert not (sub / "Folder").exists()

    # VFS -> VFS self-descendant
    vfs = _InMemoryVFS()
    vfs.add_dir("/dir")
    vfs.add_dir("/dir/sub")
    vfs.add_file("/dir/a.txt", b"keep")

    w_vfs = NetworkTransferWorker(["vfs://sftp://h/dir"], "vfs://sftp://h/dir/sub", move=False)
    fin_v, _ = _run_network(w_vfs, vfs)
    assert fin_v[-1][0] is False
    assert any("into itself" in e for e in w_vfs._errors)
    assert "/dir/sub/dir/a.txt" not in vfs.files


# --- TASK C: NetworkTransferWorker rename_to & dest_may_be_file --------------------------


def test_p0_06_network_transfer_rename_to_and_dest_may_be_file(tmp_path: Path) -> None:
    vfs = _InMemoryVFS()
    vfs.add_dir("/remote")
    vfs.add_dir("/remote/existing_dir")
    vfs.add_file("/remote/a.txt", b"from-remote")

    dst_dir = tmp_path / "dst"
    dst_dir.mkdir()
    (dst_dir / "a.txt").write_text("keep-local-a", encoding="utf-8")
    (dst_dir / "renamed.txt").write_text("keep-local-renamed", encoding="utf-8")

    # VFS -> local with rename_to + SKIP + move=True: neither local file altered, remote source kept.
    w_skip = NetworkTransferWorker(
        ["vfs://sftp://h/remote/a.txt"],
        str(dst_dir),
        move=True,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
        rename_to="renamed.txt",
    )
    fin_skip, _ = _run_network(w_skip, vfs)
    assert fin_skip[-1][0] is True
    assert (dst_dir / "a.txt").read_text(encoding="utf-8") == "keep-local-a"
    assert (dst_dir / "renamed.txt").read_text(encoding="utf-8") == "keep-local-renamed"
    assert "/remote/a.txt" in vfs.files

    # VFS -> local with dest_may_be_file=True pointing to non-existing path -> downloads as fresh_name.txt
    w_dmbf = NetworkTransferWorker(
        ["vfs://sftp://h/remote/a.txt"],
        str(dst_dir / "fresh_name.txt"),
        dest_may_be_file=True,
    )
    fin_dmbf, _ = _run_network(w_dmbf, vfs)
    assert fin_dmbf[-1][0] is True
    assert (dst_dir / "fresh_name.txt").read_bytes() == b"from-remote"

    # Local -> VFS with dest_may_be_file=True to new remote name
    local_src = tmp_path / "upload.txt"
    local_src.write_bytes(b"up-data")
    w_ul = NetworkTransferWorker(
        [str(local_src)],
        "vfs://sftp://h/remote/uploaded_as.txt",
        dest_may_be_file=True,
    )
    fin_ul, _ = _run_network(w_ul, vfs)
    assert fin_ul[-1][0] is True
    assert vfs.files["/remote/uploaded_as.txt"] == b"up-data"

    # Local -> VFS with dest_may_be_file=True onto existing remote dir copies inside dir
    w_ul_dir = NetworkTransferWorker(
        [str(local_src)],
        "vfs://sftp://h/remote/existing_dir",
        dest_may_be_file=True,
    )
    fin_ul_dir, _ = _run_network(w_ul_dir, vfs)
    assert fin_ul_dir[-1][0] is True
    assert vfs.files["/remote/existing_dir/upload.txt"] == b"up-data"

    # VFS -> VFS move with dest_may_be_file=True (server-side rename)
    w_vv = NetworkTransferWorker(
        ["vfs://sftp://h/remote/uploaded_as.txt"],
        "vfs://sftp://h/remote/moved_as.txt",
        move=True,
        dest_may_be_file=True,
    )
    fin_vv, _ = _run_network(w_vv, vfs)
    assert fin_vv[-1][0] is True
    assert vfs.files["/remote/moved_as.txt"] == b"up-data"
    assert "/remote/uploaded_as.txt" not in vfs.files

    # Local -> Local relative dest_may_be_file (empty dirname parent handled safely)
    rel_src = tmp_path / "rel_src.txt"
    rel_src.write_bytes(b"rel-data")
    cwd = os.getcwd()
    os.chdir(dst_dir)
    try:
        w_rel = NetworkTransferWorker([str(rel_src)], "rel_dest.txt", dest_may_be_file=True)
        fin_rel, _ = _run_network(w_rel)
        assert fin_rel[-1][0] is True
        assert (dst_dir / "rel_dest.txt").read_bytes() == b"rel-data"
    finally:
        os.chdir(cwd)


def test_p0_06_stream_copy_directory_dest_may_be_file_and_ask_conflict() -> None:
    root = f"/sc_dir_{uuid.uuid4().hex[:8]}"
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/src/folder/inner.txt", b"hello")
    mem.makedirs(f"{root}/dst", exist_ok=True)

    # Single directory copy with dest_may_be_file=True renames folder when target doesn't exist
    w_dir = StreamCopyWorker(
        [f"memory://{root}/src/folder"],
        f"memory://{root}/dst/renamed_folder",
        dest_may_be_file=True,
    )
    fin_dir, _, _ = _run_stream(w_dir)
    assert fin_dir[-1][0] is True
    assert mem.cat(f"{root}/dst/renamed_folder/inner.txt") == b"hello"

    # ConflictMode.ASK with rename_to prompts on the renamed target path, not source name
    mem.pipe(f"{root}/src/a.txt", b"src-a")
    mem.pipe(f"{root}/dst/a.txt", b"keep-a")
    mem.pipe(f"{root}/dst/target.txt", b"old-target")
    w_ask = StreamCopyWorker(
        [f"memory://{root}/src/a.txt"],
        f"memory://{root}/dst",
        options=CopyOptions(conflict_file=ConflictMode.ASK),
        rename_to="target.txt",
    )
    _, conflicts, _ = _run_stream(w_ask)
    assert len(conflicts) == 1
    assert conflicts[0][1].endswith("/target.txt")
    assert mem.cat(f"{root}/dst/a.txt") == b"keep-a"
    assert mem.cat(f"{root}/dst/target.txt") == b"old-target"
