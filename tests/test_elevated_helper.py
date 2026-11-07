"""Target resolution, overwrite and identity guards of :mod:`elevated_helper` (#160)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from atbcmder.core import elevated_helper as h


def _case_insensitive(path: Path) -> bool:
    probe = path / "CaseProbe"
    probe.mkdir()
    try:
        return (path / "caseprobe").exists()
    finally:
        probe.rmdir()


# --- 1. dst is the exact target path --------------------------------------

@pytest.mark.parametrize("op", ["copy", "move"])
def test_existing_target_dir_is_conflict_not_nested(tmp_path: Path, op: str) -> None:
    src = tmp_path / "src" / "foo"
    src.mkdir(parents=True)
    (src / "a.txt").write_text("new")
    dst = tmp_path / "dst" / "foo"
    dst.mkdir(parents=True)

    assert h.main([op, str(src), str(dst)]) == h.EXIT_CONFLICT
    assert not (dst / "foo").exists()
    assert not (dst / "a.txt").exists()
    assert (src / "a.txt").read_text() == "new"


@pytest.mark.parametrize("op", ["copy", "move"])
def test_overwrite_merges_into_exact_target(tmp_path: Path, op: str) -> None:
    src = tmp_path / "src" / "foo"
    src.mkdir(parents=True)
    (src / "a.txt").write_text("new")
    dst = tmp_path / "dst" / "foo"
    dst.mkdir(parents=True)
    (dst / "keep.txt").write_text("keep")

    assert h.main([op, "--overwrite", str(src), str(dst)]) == h.EXIT_OK
    assert (dst / "a.txt").read_text() == "new"
    assert (dst / "keep.txt").read_text() == "keep"
    assert not (dst / "foo").exists()
    assert src.exists() == (op == "copy")


def test_copy_to_new_path_inside_existing_parent(tmp_path: Path) -> None:
    (tmp_path / "f.txt").write_text("x")
    dest = tmp_path / "dest"
    dest.mkdir()
    assert h.main(["copy", str(tmp_path / "f.txt"), str(dest / "f.txt")]) == h.EXIT_OK
    assert (dest / "f.txt").read_text() == "x"


# --- 2. symlink overwriting a regular file ---------------------------------

@pytest.mark.parametrize("op", ["copy", "move"])
def test_overwrite_regular_file_with_symlink(tmp_path: Path, op: str) -> None:
    (tmp_path / "real.txt").write_text("real")
    link = tmp_path / "link"
    link.symlink_to("real.txt")
    target = tmp_path / "out" / "link"
    target.parent.mkdir()
    target.write_text("old")

    assert h.main([op, str(link), str(target)]) == h.EXIT_CONFLICT
    assert target.read_text() == "old"

    assert h.main([op, "--overwrite", str(link), str(target)]) == h.EXIT_OK
    assert target.is_symlink()
    assert os.readlink(target) == "real.txt"
    assert link.is_symlink() == (op == "copy")
    assert (tmp_path / "real.txt").read_text() == "real"


# --- 3. identity / overlap guards ------------------------------------------

@pytest.mark.parametrize("op", ["copy", "move"])
@pytest.mark.parametrize("overwrite", [False, True])
def test_dir_into_own_subdir_is_rejected(tmp_path: Path, op: str, overwrite: bool) -> None:
    src = tmp_path / "d"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("a")
    flags = ["--overwrite"] if overwrite else []

    assert h.main([op, *flags, str(src), str(src / "sub" / "d")]) == h.EXIT_ERROR
    assert (src / "a.txt").read_text() == "a"
    assert not (src / "sub" / "d").exists()


@pytest.mark.parametrize("op", ["copy", "move"])
def test_dir_into_own_subdir_via_symlinked_path_is_rejected(tmp_path: Path, op: str) -> None:
    src = tmp_path / "d"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("a")
    alias = tmp_path / "alias"
    alias.symlink_to(src)

    assert h.main([op, "--overwrite", str(src), str(alias / "sub" / "d")]) == h.EXIT_ERROR
    assert (src / "a.txt").read_text() == "a"


@pytest.mark.parametrize("op", ["copy", "move"])
def test_overwrite_ancestor_of_source_is_rejected(tmp_path: Path, op: str) -> None:
    parent = tmp_path / "p"
    (parent / "inner").mkdir(parents=True)
    src = parent / "inner" / "f.txt"
    src.write_text("data")

    # Replacing p with a file (type mismatch) would rmtree p and the source.
    assert h.main([op, "--overwrite", str(src), str(parent)]) == h.EXIT_ERROR
    assert src.read_text() == "data"


def test_move_dir_merge_into_ancestor_is_rejected(tmp_path: Path) -> None:
    top = tmp_path / "top"
    src = top / "top"
    (src / "top").mkdir(parents=True)
    (src / "top" / "deep.txt").write_text("deep")

    assert h.main(["move", "--overwrite", str(src), str(top)]) == h.EXIT_ERROR
    assert (src / "top" / "deep.txt").read_text() == "deep"


def test_copy_onto_itself_is_error(tmp_path: Path) -> None:
    (tmp_path / "f.txt").write_text("x")
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path)
    p = str(tmp_path / "f.txt")
    assert h.main(["copy", "--overwrite", p, p]) == h.EXIT_ERROR
    assert h.main(["copy", "--overwrite", p, str(alias / "f.txt")]) == h.EXIT_ERROR
    assert (tmp_path / "f.txt").read_text() == "x"


def test_copy_symlink_onto_itself_does_not_unlink_it(tmp_path: Path) -> None:
    link = tmp_path / "link"
    link.symlink_to("nowhere")
    assert h.main(["copy", "--overwrite", str(link), str(link)]) == h.EXIT_ERROR
    assert link.is_symlink()


@pytest.mark.parametrize("overwrite", [False, True])
def test_move_onto_itself_via_symlinked_parent_keeps_source(tmp_path: Path, overwrite: bool) -> None:
    src = tmp_path / "d"
    src.mkdir()
    (src / "a.txt").write_text("a")
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path)
    flags = ["--overwrite"] if overwrite else []

    assert h.main(["move", *flags, str(src), str(alias / "d")]) == h.EXIT_OK
    assert (src / "a.txt").read_text() == "a"


def test_move_case_only_rename(tmp_path: Path) -> None:
    if not _case_insensitive(tmp_path):
        pytest.skip("needs a case-insensitive filesystem")
    src = tmp_path / "Dir"
    src.mkdir()
    (src / "a.txt").write_text("a")

    assert h.main(["move", str(src), str(tmp_path / "dir")]) == h.EXIT_OK
    assert os.listdir(tmp_path) == ["dir"]
    assert (tmp_path / "dir" / "a.txt").read_text() == "a"
