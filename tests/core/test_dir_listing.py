"""``list_directory`` builds the same entries as ``FileEntry(os.DirEntry)`` did.

The macOS bulk path reads every attribute from ``getattrlistbulk``; the
reference is the per-entry scandir + lstat path it replaces. Hypothesis builds
directories of files, folders, symlinks (to files, folders and nothing) and
FIFOs with arbitrary names, sizes, permission bits and timestamps.
"""
from __future__ import annotations

import ctypes
import errno
import os
import sys
import tempfile
import types

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from atbcmder.core import dir_listing
from atbcmder.core.dir_listing import list_directory
from atbcmder.core.fs_entry import FileEntry, _stat_mtime

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="getattrlistbulk is macOS-only")

FIELDS = ("name", "path", "is_dir", "is_link", "is_hidden", "size", "mtime", "mode", "owner", "rel_dir")


def _rows(entries: list[FileEntry]) -> list[tuple]:
    return sorted(tuple(getattr(e, f) for f in FIELDS) for e in entries)


def _reference(path: str, show_hidden: bool) -> list[tuple]:
    return _rows([FileEntry(e) for e in os.scandir(path) if show_hidden or not e.name.startswith(".")])


def _never() -> bool:
    return False


# Names a file can have (no "/" or NUL), at most 255 UTF-8 bytes; "." and ".." are taken.
_names = st.text(st.characters(blacklist_categories=("Cs",), blacklist_characters="\0/"), min_size=1, max_size=30).filter(
    lambda n: n not in (".", "..") and len(n.encode()) <= 255
)
_kinds = st.sampled_from(["file", "dir", "link_file", "link_dir", "link_missing", "fifo"])
_modes = st.sampled_from([0o644, 0o600, 0o755, 0o4755, 0o2755, 0o1777, 0o444, 0o000])
# Seconds and nanoseconds, before and after 1970.
_times = st.tuples(st.integers(-2_000_000_000, 4_000_000_000), st.integers(0, 999_999_999))
_specs = st.lists(st.tuples(_names, _kinds, st.integers(0, 5000), _modes, _times), max_size=25)


def _populate(root: str, specs) -> None:
    target_file = os.path.join(root, ".target_file")
    target_dir = os.path.join(root, ".target_dir")
    with open(target_file, "wb") as f:
        f.write(b"t" * 7)
    os.mkdir(target_dir)
    for name, kind, size, mode, (sec, nsec) in specs:
        path = os.path.join(root, name)
        # The volume may fold case or normalization: a name may already exist.
        if os.path.lexists(path):
            continue
        try:
            if kind == "file":
                with open(path, "xb") as f:
                    f.write(b"x" * size)
            elif kind == "dir":
                os.mkdir(path)
            elif kind == "fifo":
                os.mkfifo(path)
            else:
                os.symlink({"link_file": target_file, "link_dir": target_dir,
                            "link_missing": os.path.join(root, "missing")}[kind], path)
        except OSError as exc:
            if exc.errno != errno.EILSEQ:
                raise
            continue  # APFS refuses names with unassigned code points
        os.utime(path, ns=(0, sec * 1_000_000_000 + nsec), follow_symlinks=False)
        if kind in ("file", "dir", "fifo"):
            os.chmod(path, mode | (0o700 if kind == "dir" else 0))


@settings(max_examples=120, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(specs=_specs, show_hidden=st.booleans())
def test_bulk_listing_matches_scandir(monkeypatch, specs, show_hidden) -> None:
    # A small buffer makes every example span several getattrlistbulk calls.
    monkeypatch.setattr(dir_listing, "_BUFFER_SIZE", 1024)
    with tempfile.TemporaryDirectory() as root:
        _populate(root, specs)
        assert _rows(list_directory(root, show_hidden, _never)) == _reference(root, show_hidden)


def test_large_directory_matches_scandir(tmp_path) -> None:
    for i in range(5000):
        (tmp_path / f"file_{i:05d}.txt").write_bytes(b"x" * (i % 97))
    assert _rows(list_directory(str(tmp_path), False, _never)) == _reference(str(tmp_path), False)


def test_unsupported_volume_falls_back_to_scandir(monkeypatch, tmp_path) -> None:
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "sub").mkdir()

    def refuse(*_args) -> int:
        ctypes.set_errno(errno.ENOTSUP)
        return -1

    monkeypatch.setattr(dir_listing, "_getattrlistbulk", lambda: refuse)
    assert _rows(list_directory(str(tmp_path), True, _never)) == _reference(str(tmp_path), True)


def test_cancelled_listing_returns_none(tmp_path) -> None:
    (tmp_path / "a.txt").write_text("a")
    assert list_directory(str(tmp_path), True, lambda: True) is None


def test_errors_match_scandir(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        list_directory(str(tmp_path / "missing"), True, _never)
    (tmp_path / "file.txt").write_text("x")
    with pytest.raises(NotADirectoryError):
        list_directory(str(tmp_path / "file.txt"), True, _never)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any directory")
def test_unreadable_directory_raises_permission_error(tmp_path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        with pytest.raises(PermissionError):
            list_directory(str(locked), True, _never)
    finally:
        locked.chmod(0o755)


def test_stat_mtime_recovers_wrapped_pre_epoch_timestamp() -> None:
    uint64_mod = 1 << 64
    # (-1, 1) -> -999_999_999 ns, wrapped as tv_sec=0, tv_nsec=2**64 - 999_999_999
    wrapped_m1_1 = types.SimpleNamespace(
        st_mtime=18446744072.709553,
        st_mtime_ns=uint64_mod - 999_999_999,
    )
    assert _stat_mtime(wrapped_m1_1) == -0.999999999  # type: ignore[arg-type]

    # (-1, 999_999_999) -> -1 ns, wrapped as tv_sec=0, tv_nsec=2**64 - 1
    wrapped_m1_max = types.SimpleNamespace(
        st_mtime=(uint64_mod - 1) * 1e-9,
        st_mtime_ns=uint64_mod - 1,
    )
    assert _stat_mtime(wrapped_m1_max) == -1 + 999_999_999 * 1e-9  # type: ignore[arg-type]

    # (-2_000_000_000, 1) -> -1_999_999_999_999_999_999 ns
    wrapped_2b = types.SimpleNamespace(
        st_mtime=-1_999_999_999 + (uint64_mod - 999_999_999) * 1e-9,
        st_mtime_ns=uint64_mod - 1_999_999_999_999_999_999,
    )
    assert _stat_mtime(wrapped_2b) == -2_000_000_000 + 1 * 1e-9  # type: ignore[arg-type]

    # Max valid signed 64-bit APFS timestamp (2**63 - 1 ns) must stay untouched.
    max_valid = types.SimpleNamespace(
        st_mtime=9223372036.854776,
        st_mtime_ns=(1 << 63) - 1,
    )
    assert _stat_mtime(max_valid) == 9223372036.854776  # type: ignore[arg-type]

    # Normal positive and already-normalized negative timestamps pass through unchanged.
    normal_pos = types.SimpleNamespace(st_mtime=1700000000.5, st_mtime_ns=1700000000_500_000_000)
    assert _stat_mtime(normal_pos) == 1700000000.5  # type: ignore[arg-type]
    normal_neg = types.SimpleNamespace(st_mtime=-0.999999999, st_mtime_ns=-999_999_999)
    assert _stat_mtime(normal_neg) == -0.999999999  # type: ignore[arg-type]

    # Mock stat objects without st_mtime_ns pass through unchanged.
    no_ns = types.SimpleNamespace(st_mtime=1e20)
    assert _stat_mtime(no_ns) == 1e20  # type: ignore[arg-type]


def test_bulk_listing_normalizes_negative_tv_nsec(monkeypatch, tmp_path) -> None:
    uint64_mod = 1 << 64
    head_size = dir_listing._HEAD.size
    data_size = dir_listing._DATA_LENGTH.size
    name_offset = (head_size + data_size) - dir_listing._NAME_REF_AT
    uid = os.getuid()

    def pack_entry(name: bytes, sec: int, nsec: int) -> bytes:
        raw_name = name + b"\0"
        total_len = head_size + data_size + len(raw_name)
        head = dir_listing._HEAD.pack(
            total_len,
            dir_listing._COMMON,
            0,
            0,
            dir_listing._ATTR_FILE_DATALENGTH,
            0,
            name_offset,
            len(raw_name),
            dir_listing._VREG,
            sec,
            nsec,
            uid,
            0o644,
        )
        return head + dir_listing._DATA_LENGTH.pack(0) + raw_name

    payload = pack_entry(b"a", 0, -999_999_999) + pack_entry(b"b", 0, -1)
    calls = 0

    def fake_bulk(_fd, _attrs, buf, _buf_size, _opts) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            ctypes.memmove(buf, payload, len(payload))
            return 2
        return 0

    monkeypatch.setattr(dir_listing, "_getattrlistbulk", lambda: fake_bulk)
    entries = list_directory(str(tmp_path), True, _never)
    assert entries is not None
    by_name = {e.name: e.mtime for e in entries}

    expected_a = _stat_mtime(types.SimpleNamespace(  # type: ignore[arg-type]
        st_mtime=18446744072.709553,
        st_mtime_ns=uint64_mod - 999_999_999,
    ))
    expected_b = _stat_mtime(types.SimpleNamespace(  # type: ignore[arg-type]
        st_mtime=(uint64_mod - 1) * 1e-9,
        st_mtime_ns=uint64_mod - 1,
    ))
    assert by_name == {"a": expected_a, "b": expected_b}
    assert by_name["a"] == -0.999999999
    assert by_name["b"] == -1 + 999_999_999 * 1e-9
