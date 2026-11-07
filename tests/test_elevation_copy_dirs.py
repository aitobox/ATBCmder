"""ElevatorBase.copy must handle directories (copy2 raises IsADirectoryError)."""
from __future__ import annotations

import subprocess

from atbcmder.core.elevation import ElevatedResult, ElevatorBase


class _PassthroughElevator(ElevatorBase):
    """Runs the command unprivileged so the generated script can be exercised."""

    def is_available(self) -> bool:
        return True

    def run_elevated(self, command, description=""):
        p = subprocess.run(command, capture_output=True, text=True)
        return ElevatedResult(success=p.returncode == 0, message=p.stderr.strip(),
                              return_code=p.returncode)


def test_copy_file(tmp_path):
    (tmp_path / "f.txt").write_text("x")
    res = _PassthroughElevator().copy(str(tmp_path / "f.txt"), str(tmp_path / "g.txt"))
    assert res.success, res.message
    assert (tmp_path / "g.txt").read_text() == "x"


def test_copy_directory_into_existing_dir(tmp_path):
    src = tmp_path / "srcdir"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "a.txt").write_text("a")
    dest = tmp_path / "dest"
    dest.mkdir()
    res = _PassthroughElevator().copy(str(src), str(dest / "srcdir"))
    assert res.success, res.message
    assert (dest / "srcdir" / "sub" / "a.txt").read_text() == "a"
    # dst is the exact target: an existing directory there is a conflict.
    res = _PassthroughElevator().copy(str(src), str(dest / "srcdir"))
    assert res.conflict


def test_copy_directory_to_new_path(tmp_path):
    src = tmp_path / "srcdir"
    src.mkdir()
    (src / "a.txt").write_text("a")
    res = _PassthroughElevator().copy(str(src), str(tmp_path / "newname"))
    assert res.success, res.message
    assert (tmp_path / "newname" / "a.txt").read_text() == "a"
