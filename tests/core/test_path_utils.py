"""Tests for atbcmder.utils.path_utils.expand_path."""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from atbcmder.utils.path_utils import expand_path, _commander_path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

HOME = str(Path.home())


# ---------------------------------------------------------------------------
# ~ expansion
# ---------------------------------------------------------------------------

def test_tilde_expands_to_home():
    assert expand_path("~") == HOME


def test_tilde_slash_subdir():
    result = expand_path("~/Desktop")
    assert result == os.path.join(HOME, "Desktop")


def test_tilde_only_at_start():
    """A literal ~ that is not at the start is left as-is by expanduser."""
    result = expand_path("/some/path~notexpanded")
    assert "~" in result  # not replaced mid-string


# ---------------------------------------------------------------------------
# $VAR expansion (Unix-style)
# ---------------------------------------------------------------------------

def test_dollar_var_expands_from_env():
    with patch.dict(os.environ, {"MY_TEST_DIR": "/tmp/mytestdir"}):
        result = expand_path("$MY_TEST_DIR/sub")
    assert result == "/tmp/mytestdir/sub"


def test_dollar_brace_var_expands_from_env():
    with patch.dict(os.environ, {"MY_TEST_DIR": "/tmp/braced"}):
        result = expand_path("${MY_TEST_DIR}/sub")
    assert result == "/tmp/braced/sub"


# ---------------------------------------------------------------------------
# %VAR% expansion — built-ins
# ---------------------------------------------------------------------------

def test_percent_home_expands():
    result = expand_path("%HOME%")
    assert result == HOME


def test_percent_userprofile_expands():
    result = expand_path("%USERPROFILE%")
    assert result == HOME


def test_percent_temp_expands():
    import tempfile
    result = expand_path("%TEMP%")
    assert result == tempfile.gettempdir()


def test_percent_tmp_expands():
    import tempfile
    result = expand_path("%TMP%")
    assert result == tempfile.gettempdir()


def test_percent_commander_path_expands():
    result = expand_path("%COMMANDER_PATH%")
    assert result == _commander_path()
    assert os.path.isabs(result)


def test_percent_program_path_is_alias_for_commander_path():
    assert expand_path("%PROGRAM_PATH%") == expand_path("%COMMANDER_PATH%")


def test_percent_currentuser_expands():
    import getpass
    result = expand_path("%CURRENTUSER%")
    assert result == getpass.getuser()


# ---------------------------------------------------------------------------
# %VAR% expansion — case-insensitive
# ---------------------------------------------------------------------------

def test_percent_builtin_case_insensitive():
    assert expand_path("%home%") == HOME
    assert expand_path("%Home%") == HOME
    assert expand_path("%HOME%") == HOME


# ---------------------------------------------------------------------------
# %VAR% expansion — env fallback for unknown tokens
# ---------------------------------------------------------------------------

def test_percent_unknown_var_falls_back_to_env():
    with patch.dict(os.environ, {"MY_CUSTOM_VAR": "/custom/path"}):
        result = expand_path("%MY_CUSTOM_VAR%/file")
    assert result == "/custom/path/file"


def test_percent_truly_unknown_token_left_unchanged():
    result = expand_path("%DEFINITELY_NOT_SET_XYZ%")
    assert result == "%DEFINITELY_NOT_SET_XYZ%"


# ---------------------------------------------------------------------------
# Combined / edge cases
# ---------------------------------------------------------------------------

def test_empty_string_returns_empty():
    assert expand_path("") == ""


def test_plain_absolute_path_unchanged():
    result = expand_path("/usr/local/bin")
    assert result == "/usr/local/bin"


def test_mixed_tilde_and_dollar():
    """Tilde and $VAR in the same expression both expand correctly."""
    with patch.dict(os.environ, {"SUBDIR": "Projects"}):
        result = expand_path("~/$SUBDIR")
    assert result == os.path.join(HOME, "Projects")


def test_percent_home_in_subpath():
    result = expand_path("%HOME%/Downloads")
    assert result == os.path.join(HOME, "Downloads")


# ---------------------------------------------------------------------------
# macOS Sandbox simulated expansion
# ---------------------------------------------------------------------------

def test_sandbox_tilde_expands_to_real_user_home():
    """In macOS App Sandbox, ~ and %HOME% and $HOME must expand to real user home."""
    from collections import namedtuple
    from unittest.mock import MagicMock
    from atbcmder.utils.path_utils import real_home, expand_user

    fake_pw = namedtuple("struct_passwd", ["pw_dir"])("/Users/fakeuser")
    container_home = "/Users/fakeuser/Library/Containers/com.aitobox.atbcmder/Data"

    with patch.dict(os.environ, {
        "APP_SANDBOX_CONTAINER_ID": "com.aitobox.atbcmder",
        "HOME": container_home,
    }):
        with patch("sys.platform", "darwin"):
            with patch("pwd.getpwuid", return_value=fake_pw):
                with patch("os.path.isdir", side_effect=lambda p: p == "/Users/fakeuser" or os.path.isdir(p)):
                    assert real_home() == "/Users/fakeuser"
                    assert expand_user("~") == "/Users/fakeuser"
                    assert expand_user("~/") == "/Users/fakeuser"
                    assert expand_user("~/Downloads") == "/Users/fakeuser/Downloads"
                    assert expand_path("~") == "/Users/fakeuser"
                    assert expand_path("~/") == "/Users/fakeuser"
                    assert expand_path("~/Documents") == "/Users/fakeuser/Documents"
                    assert expand_path("%HOME%/Desktop") == "/Users/fakeuser/Desktop"
                    assert expand_path("$HOME/Pictures") == "/Users/fakeuser/Pictures"
                    assert expand_path("${HOME}/Pictures") == "/Users/fakeuser/Pictures"

