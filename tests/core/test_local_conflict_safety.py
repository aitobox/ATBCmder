"""Issue #110: CopyMoveWorker conflict handling must never wipe sources."""
import os

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker


def _run(sources, dest, move=False, **opts):
    opts.setdefault("conflict_file", ConflictMode.OVERWRITE)
    opts.setdefault("conflict_dir", ConflictMode.OVERWRITE)
    w = CopyMoveWorker([str(s) for s in sources], str(dest), move=move, options=CopyOptions(**opts))
    w.run()
    return w


def test_overwrite_refuses_dest_containing_source(tmp_path):
    outer = tmp_path / "a" / "x"
    inner = outer / "x"
    inner.mkdir(parents=True)
    (inner / "keep.txt").write_text("data")
    w = CopyMoveWorker([str(inner)], str(tmp_path / "a"), move=True,
                       options=CopyOptions(conflict_dir=ConflictMode.OVERWRITE))
    w._always_merge_dir = False  # exercise the real OVERWRITE branch
    proceed, _ = w._handle_dir_conflict(str(inner), str(outer))
    assert proceed is False
    assert (inner / "keep.txt").read_text() == "data"
    assert w._errors


def test_overwrite_same_directory_keeps_it(tmp_path):
    d = tmp_path / "foo"
    d.mkdir()
    (d / "f.txt").write_text("1")
    _run([d], tmp_path, move=True)
    assert (d / "f.txt").read_text() == "1"


def test_symlink_copy_does_not_delete_real_dir_at_dest(tmp_path):
    target = tmp_path / "t.txt"
    target.write_text("t")
    src = tmp_path / "s" / "name"
    src.parent.mkdir()
    os.symlink(target, src)
    dest_dir = tmp_path / "d"
    (dest_dir / "name").mkdir(parents=True)
    (dest_dir / "name" / "precious.txt").write_text("p")
    _run([src], dest_dir, follow_links=False)
    assert (dest_dir / "name" / "precious.txt").read_text() == "p"


def test_symlink_copy_respects_skip_conflict(tmp_path):
    src = tmp_path / "s" / "name"
    src.parent.mkdir()
    os.symlink(tmp_path, src)
    dest_dir = tmp_path / "d"
    dest_dir.mkdir()
    (dest_dir / "name").write_text("existing")
    _run([src], dest_dir, follow_links=False, conflict_file=ConflictMode.SKIP)
    assert (dest_dir / "name").read_text() == "existing"


def test_follow_link_file_respects_skip_conflict(tmp_path):
    real = tmp_path / "real.txt"
    real.write_text("new")
    src = tmp_path / "s" / "name"
    src.parent.mkdir()
    os.symlink(real, src)
    dest_dir = tmp_path / "d"
    dest_dir.mkdir()
    (dest_dir / "name").write_text("existing")
    _run([src], dest_dir, follow_links=True, conflict_file=ConflictMode.SKIP)
    assert (dest_dir / "name").read_text() == "existing"


def test_move_dir_symlink_keeps_link_target_contents(tmp_path):
    real = tmp_path / "realdir"
    real.mkdir()
    (real / "f.txt").write_text("x")
    src = tmp_path / "s" / "lnk"
    src.parent.mkdir()
    os.symlink(real, src)
    dest_dir = tmp_path / "d"
    dest_dir.mkdir()
    _run([src], dest_dir, move=True, follow_links=True)
    assert (real / "f.txt").read_text() == "x"
    assert not os.path.lexists(src)
    assert (dest_dir / "lnk" / "f.txt").read_text() == "x"


def test_failed_auto_rename_skips_file(tmp_path, monkeypatch):
    src = tmp_path / "s" / "a.txt"
    src.parent.mkdir()
    src.write_text("new")
    dest_dir = tmp_path / "d"
    dest_dir.mkdir()
    (dest_dir / "a.txt").write_text("old")
    real_rename = os.rename

    def bad_rename(a, b, *args, **kw):
        if os.path.basename(str(a)) == "a.txt" and os.path.dirname(str(a)) == str(dest_dir):
            raise OSError(13, "denied")
        return real_rename(a, b, *args, **kw)

    monkeypatch.setattr(os, "rename", bad_rename)
    w = _run([src], dest_dir, conflict_file=ConflictMode.AUTO_RENAME_TARGET)
    assert (dest_dir / "a.txt").read_text() == "old"
    assert w._errors


def test_symlink_cycle_terminates(tmp_path):
    src = tmp_path / "s"
    src.mkdir()
    (src / "f.txt").write_text("x")
    os.symlink(src, src / "loop")
    dest_dir = tmp_path / "d"
    dest_dir.mkdir()
    w = _run([src], dest_dir, follow_links=True)
    assert (dest_dir / "s" / "f.txt").read_text() == "x"
