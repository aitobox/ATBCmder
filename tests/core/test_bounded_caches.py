"""Bounded tree-icon, pinyin and color-tag caches (#389)."""

from __future__ import annotations

import os

from PySide6.QtGui import QIcon


def test_dir_tree_icon_cache_is_lru_bounded(qtbot, tmp_path, monkeypatch):
    from atbcmder.core import tree_model
    from atbcmder.core.fs_entry import FileEntry

    monkeypatch.setattr(tree_model, "_ICON_CACHE_MAX", 3)
    model = tree_model.DirTreeModel(str(tmp_path))
    model._icon_cache.clear()
    monkeypatch.setattr(model.icon_provider, "icon", lambda *_a: QIcon())

    entries = [FileEntry.virtual(name=f"f{i}", path=f"/x/f{i}") for i in range(4)]
    for e in entries[:3]:
        model._icon_for(e)
    model._icon_for(entries[0])  # touch -> most recently used
    model._icon_for(entries[3])  # evicts f1, the least recently used

    assert list(model._icon_cache) == ["/x/f2", "/x/f0", "/x/f3"]


def test_scan_entries_skips_file_stat_when_files_hidden(tmp_path, monkeypatch):
    from atbcmder.core import tree_model

    (tmp_path / "sub").mkdir()
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.txt").write_text("b")

    built: list[str] = []
    real = tree_model.FileEntry

    def spy(*args, **kwargs):
        e = real(*args, **kwargs)
        built.append(e.name)
        return e

    monkeypatch.setattr(tree_model, "FileEntry", spy)
    names = [e.name for e in tree_model._scan_entries(str(tmp_path), show_files=False)]
    assert names == ["sub"]
    assert built == ["sub"]

    built.clear()
    names = sorted(e.name for e in tree_model._scan_entries(str(tmp_path), show_files=True))
    assert names == ["a.txt", "b.txt", "sub"]


def test_scan_entries_keeps_symlinked_dirs(tmp_path):
    from atbcmder.core.tree_model import _scan_entries

    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    assert sorted(e.name for e in _scan_entries(str(tmp_path), show_files=False)) == ["link", "real"]


def test_pinyin_ascii_bypasses_cache():
    from atbcmder.core import quick_search

    quick_search._pinyin_candidates_cached.cache_clear()
    assert quick_search.pinyin_candidates("report.txt") == ()
    assert quick_search.pinyin_candidates("") == ()
    assert quick_search._pinyin_candidates_cached.cache_info().currsize == 0


def test_pinyin_cache_is_bounded_and_still_matches():
    from atbcmder.core import quick_search

    assert quick_search._pinyin_candidates_cached.cache_info().maxsize == 4096
    candidates = quick_search.pinyin_candidates("工作总结")
    if candidates:  # pypinyin installed
        assert "gzzj" in candidates


def _model_with(paths):
    from atbcmder.core.fs_entry import FileEntry
    from atbcmder.core.fs_model import FileSystemModel

    model = FileSystemModel()
    entries = [FileEntry.virtual(name=os.path.basename(p), path=p) for p in paths]
    model.beginResetModel()
    model._all_entries = list(entries)
    model._entries = list(entries)
    model.endResetModel()
    return model


def test_color_tag_cache_omits_empty_lists(qtbot):
    model = _model_with(["/fake/a.txt", "/fake/b.txt"])
    model._on_tags_ready({"/fake/a.txt": ["Red"], "/fake/b.txt": []})
    assert model._color_tag_cache == {"/fake/a.txt": ["Red"]}


def test_poll_removes_cleared_tags_and_targets_polled_row(qtbot):
    model = _model_with(["/fake/a.txt", "/fake/b.txt", "/fake/c.txt"])
    model._color_tag_cache = {"/fake/b.txt": ["Blue"]}
    model._poll_tag_generation = 5
    model._poll_tag_rows = {"/fake/b.txt": 1, "/fake/c.txt": 2}

    changed: list[int] = []
    model.dataChanged.connect(lambda tl, br, roles: changed.append(tl.row()))
    model._on_poll_tags_ready(5, {"/fake/b.txt": [], "/fake/c.txt": []})

    assert model._color_tag_cache == {}
    assert changed == [1]  # c.txt was untagged before and after: no repaint


def test_poll_row_lookup_survives_reordered_listing(qtbot):
    model = _model_with(["/fake/a.txt", "/fake/b.txt"])
    model._poll_tag_generation = 1
    model._poll_tag_rows = {"/fake/a.txt": 1}  # stale snapshot
    changed: list[int] = []
    model.dataChanged.connect(lambda tl, br, roles: changed.append(tl.row()))
    model._on_poll_tags_ready(1, {"/fake/a.txt": ["Green"]})
    assert changed == [0]


def test_shutdown_clears_color_tag_cache(qtbot):
    model = _model_with(["/fake/a.txt"])
    model._color_tag_cache["/fake/a.txt"] = ["Red"]
    model.shutdown()
    assert model._color_tag_cache == {}
