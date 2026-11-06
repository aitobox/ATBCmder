"""Issue #115: file names must not inject shell commands via association tokens."""
import subprocess
import sys

import pytest

from atbcmder.core.file_associations import substitute_tokens

HOSTILE = ["x`touch PWNED`.txt", "x$(touch PWNED).txt", 'x";touch PWNED;".txt',
           "x&touch PWNED.txt", "x';touch PWNED;'.txt", "x;touch PWNED.txt"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
@pytest.mark.parametrize("template", ["echo %f", 'echo "%f"', "echo '%f'", "echo %n.%e"])
@pytest.mark.parametrize("name", HOSTILE)
def test_no_injection(tmp_path, template, name):
    cmd = substitute_tokens(template, str(tmp_path / name))
    out = subprocess.run(cmd, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert not (tmp_path / "PWNED").exists(), cmd
    if "%f" in template:
        assert str(tmp_path / name) in out.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_empty_ext_token_is_valid_word(tmp_path):
    cmd = substitute_tokens("echo a%e", str(tmp_path / "noext"))
    assert subprocess.run(cmd, shell=True, capture_output=True).returncode == 0


def test_windows_ext_validation(monkeypatch):
    from atbcmder.core import external_app_finder as f
    called = []
    monkeypatch.setattr(f.subprocess, "run", lambda *a, **k: called.append(a))
    assert f._find_app_windows("C:/a.x&calc") is None
    assert not called
