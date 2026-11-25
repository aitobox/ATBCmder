"""DCApi must accept Lua-table-like sequences (iteration yields values, not keys)."""
from __future__ import annotations

from atbcmder.scripting.dc_api import DCApi, _as_list


class FakeLuaTable:
    """Mimics lupa tables: direct iteration yields keys; .values() yields values."""

    def __init__(self, items):
        self._items = list(items)

    def __iter__(self):
        return iter(range(1, len(self._items) + 1))

    def values(self):
        return iter(self._items)


def test_as_list_variants():
    assert _as_list(None) == []
    assert _as_list(["a"]) == ["a"]
    assert _as_list("a") == ["a"]
    assert _as_list(FakeLuaTable(["a", "b"])) == ["a", "b"]


def test_copy_move_delete_with_lua_table(tmp_path):
    api = DCApi()
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("a")
    b.write_text("b")
    dest = tmp_path / "dest"
    dest.mkdir()
    assert api.copy_files(FakeLuaTable([str(a), str(b)]), str(dest)) is True
    assert (dest / "a.txt").exists() and (dest / "b.txt").exists()
    assert api.delete_files(FakeLuaTable([str(a)])) is True
    assert not a.exists()
    moved = tmp_path / "moved"
    moved.mkdir()
    assert api.move_files(FakeLuaTable([str(b)]), str(moved)) is True
    assert (moved / "b.txt").exists()
