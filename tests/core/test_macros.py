import pytest
from atbcmder.core.macros import expand_macros

def test_expand_macros() -> None:
    template = 'echo "%p" "%t" "%f" "%d"'
    res = expand_macros(template, "/source", "/target", "file.txt")
    assert res == 'echo "/source" "/target" "file.txt" "/source/file.txt"'
