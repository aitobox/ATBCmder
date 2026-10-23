"""build_cd_command must neutralise shell metacharacters in directory names."""
from __future__ import annotations

import shlex
import subprocess
import sys

import pytest

from atbcmder.ui.terminal_widget import build_cd_command

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell quoting")


@pytest.mark.parametrize("name", [
    "plain", "with space", "semi;colon", "dollar$(touch PWNED)", "back`touch PWNED`tick",
    "quote'single", 'quote"double', "new\nline",
])
def test_cd_into_awkward_directory_names(tmp_path, name):
    target = tmp_path / name
    target.mkdir()
    line = build_cd_command(str(target))
    assert line.endswith("\n")
    out = subprocess.run(
        ["/bin/sh", "-c", line + "pwd -P"], capture_output=True, text=True, cwd=str(tmp_path)
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == str(target.resolve())
    assert not (tmp_path / "PWNED").exists()
    assert not (target / "PWNED").exists()
