"""Regression tests for #199: macOS send_to_trash fallback safety.

send2trash is forced to be unavailable and subprocess / rename are mocked, so
nothing is ever moved to the real Trash.
"""
from __future__ import annotations

import builtins
import errno
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.platform import macos

_real_import = builtins.__import__


def _no_send2trash(name, *args, **kwargs):
    if name == "send2trash":
        raise ImportError("send2trash disabled for test")
    return _real_import(name, *args, **kwargs)


@pytest.fixture
def no_send2trash():
    with patch("builtins.__import__", side_effect=_no_send2trash):
        yield


def _run_ok(*_a, **_k):
    return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")


def _run_fail(*_a, **_k):
    return SimpleNamespace(returncode=1, stdout=b"", stderr=b"denied")


def _osascript_target(run_mock: MagicMock) -> str:
    argv = run_mock.call_args.args[0]
    assert argv[0].endswith("osascript")
    return argv[-1]


def _script_text(run_mock: MagicMock) -> str:
    argv = run_mock.call_args.args[0]
    return " ".join(argv[i + 1] for i, a in enumerate(argv) if a == "-e")


class TestExistence:
    def test_dangling_symlink_is_accepted(self, tmp_path, no_send2trash):
        link = tmp_path / "dangling"
        link.symlink_to(tmp_path / "missing-target")
        run = MagicMock(side_effect=_run_ok)
        with patch.object(macos.sys, "platform", "darwin"), \
             patch.object(macos.subprocess, "run", run):
            macos.send_to_trash(str(link))
        assert _osascript_target(run) == os.path.join(
            os.path.realpath(tmp_path), "dangling"
        )

    def test_missing_path_still_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            macos.send_to_trash(str(tmp_path / "nope"))


class TestOsascriptFallback:
    def test_symlink_to_file_targets_link_not_target(self, tmp_path, no_send2trash):
        target = tmp_path / "real.txt"
        target.write_text("keep me")
        link = tmp_path / "link.txt"
        link.symlink_to(target)
        run = MagicMock(side_effect=_run_ok)
        with patch.object(macos.sys, "platform", "darwin"), \
             patch.object(macos.subprocess, "run", run):
            macos.send_to_trash(str(link))
        passed = _osascript_target(run)
        assert passed.endswith(os.sep + "link.txt")
        assert passed != os.path.realpath(target)
        assert target.read_text() == "keep me"

    @pytest.mark.parametrize("name", ['quo"te.txt', "back\\slash.txt", 'x" & do shell script "id'])
    def test_special_names_are_passed_as_argv(self, tmp_path, no_send2trash, name):
        f = tmp_path / name
        f.write_text("data")
        run = MagicMock(side_effect=_run_ok)
        with patch.object(macos.sys, "platform", "darwin"), \
             patch.object(macos.subprocess, "run", run):
            macos.send_to_trash(str(f))
        assert _osascript_target(run).endswith(os.sep + name)
        script = _script_text(run)
        assert "on run argv" in script
        assert name not in script
        assert str(tmp_path.name) not in script


class TestRenameFallback:
    def test_non_macos_raises_instead_of_renaming(self, tmp_path, no_send2trash):
        f = tmp_path / "f.txt"
        f.write_text("data")
        with patch.object(macos.sys, "platform", "linux"), \
             patch("pathlib.Path.rename") as ren:
            with pytest.raises(OSError) as exc:
                macos.send_to_trash(str(f))
        assert exc.value.errno == errno.ENOTSUP
        ren.assert_not_called()
        assert f.exists()

    def test_cross_volume_raises_exdev(self, tmp_path, no_send2trash):
        f = tmp_path / "f.txt"
        f.write_text("data")
        home = tmp_path / "home"
        home.mkdir()
        real_lstat = os.lstat
        f_dev = real_lstat(f).st_dev

        def fake_stat(p, *a, **k):
            st = real_lstat(p)
            if Path(p) == home / ".Trash":
                return SimpleNamespace(st_dev=f_dev + 1, st_mode=st.st_mode)
            return st

        with patch.object(macos.sys, "platform", "darwin"), \
             patch.object(macos.subprocess, "run", MagicMock(side_effect=_run_fail)), \
             patch("atbcmder.utils.path_utils.real_home", return_value=str(home)), \
             patch.object(macos.os, "stat", side_effect=fake_stat), \
             patch("pathlib.Path.rename") as ren:
            with pytest.raises(OSError) as exc:
                macos.send_to_trash(str(f))
        assert exc.value.errno == errno.EXDEV
        ren.assert_not_called()

    def test_same_volume_renames_link_itself(self, tmp_path, no_send2trash):
        target = tmp_path / "real.txt"
        target.write_text("keep me")
        link = tmp_path / "link.txt"
        link.symlink_to(target)
        home = tmp_path / "home"
        home.mkdir()
        with patch.object(macos.sys, "platform", "darwin"), \
             patch.object(macos.subprocess, "run", MagicMock(side_effect=_run_fail)), \
             patch("atbcmder.utils.path_utils.real_home", return_value=str(home)):
            macos.send_to_trash(str(link))
        moved = home / ".Trash" / "link.txt"
        assert moved.is_symlink()
        assert not os.path.lexists(link)
        assert target.read_text() == "keep me"

    def test_same_volume_name_collision_gets_suffix(self, tmp_path, no_send2trash):
        f = tmp_path / "dup.txt"
        f.write_text("new")
        home = tmp_path / "home"
        (home / ".Trash").mkdir(parents=True)
        (home / ".Trash" / "dup.txt").write_text("old")
        with patch.object(macos.sys, "platform", "darwin"), \
             patch.object(macos.subprocess, "run", MagicMock(side_effect=_run_fail)), \
             patch("atbcmder.utils.path_utils.real_home", return_value=str(home)):
            macos.send_to_trash(str(f))
        assert (home / ".Trash" / "dup.txt").read_text() == "old"
        assert (home / ".Trash" / "dup_1.txt").read_text() == "new"


def test_trailing_slash_on_symlink_does_not_follow(tmp_path, no_send2trash):
    target = tmp_path / "dir"
    target.mkdir()
    link = tmp_path / "dirlink"
    link.symlink_to(target)
    run = MagicMock(side_effect=_run_ok)
    with patch.object(macos.sys, "platform", "darwin"), \
         patch.object(macos.subprocess, "run", run):
        macos.send_to_trash(str(link) + "/")
    assert _osascript_target(run).endswith(os.sep + "dirlink")


@pytest.mark.parametrize(
    "exc", [macos.subprocess.TimeoutExpired("osascript", 30), FileNotFoundError("osascript")]
)
def test_osascript_hang_or_missing_falls_back_to_rename(tmp_path, no_send2trash, exc):
    f = tmp_path / "f.txt"
    f.write_text("data")
    home = tmp_path / "home"
    home.mkdir()
    run = MagicMock(side_effect=exc)
    with patch.object(macos.sys, "platform", "darwin"), \
         patch.object(macos.subprocess, "run", run), \
         patch("atbcmder.utils.path_utils.real_home", return_value=str(home)):
        macos.send_to_trash(str(f))
    assert run.call_args.kwargs["timeout"] > 0
    assert (home / ".Trash" / "f.txt").read_text() == "data"
