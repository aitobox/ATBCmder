"""FileSystemModel header/thumbnail hot paths and DirectoryLoader work reduction (#392)."""

from __future__ import annotations

import os
from unittest.mock import patch

from PySide6.QtCore import Qt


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


def test_header_names_cached_until_language_changes(qtbot):
    from atbcmder.core import fs_model

    model = _model_with([])
    calls: list[int] = []
    real = fs_model._col_names

    def spy():
        calls.append(1)
        return real()

    with patch.object(fs_model, "_col_names", spy), \
         patch.object(fs_model, "i18n_current_language", return_value="en"):
        for section in range(8):
            model.headerData(section, Qt.Orientation.Horizontal)
        assert len(calls) == 1
    with patch.object(fs_model, "_col_names", spy), \
         patch.object(fs_model, "i18n_current_language", return_value="de"):
        model.headerData(0, Qt.Orientation.Horizontal)
    assert len(calls) == 2


def test_thumbnail_repaint_targets_dirty_rows_only(qtbot):
    model = _model_with([f"/pics/{i}.png" for i in range(10)])
    model._thumbnail_mode = True
    emitted: list[tuple[int, int]] = []
    model.dataChanged.connect(lambda tl, br, roles: emitted.append((tl.row(), br.row())))

    model._on_thumbnail_ready("/pics/3.png", None)
    model._on_thumbnail_ready("/pics/5.png", None)
    model._on_thumbnail_ready("/elsewhere/x.png", None)
    model._emit_thumbnail_repaint()
    assert emitted == [(3, 5)]

    model._emit_thumbnail_repaint()  # nothing new arrived
    assert emitted == [(3, 5)]

    model._on_thumbnail_ready("/other-panel/y.png", None)
    model._emit_thumbnail_repaint()
    assert emitted == [(3, 5)]


def test_thumbnail_memory_cache_avoids_sha256(qapp, tmp_path):
    from atbcmder.core.thumbnail_manager import ThumbnailManager, ThumbnailRequest

    mgr = ThumbnailManager(cache_dir=str(tmp_path))
    with patch.object(ThumbnailRequest, "cache_key", side_effect=AssertionError("no sha")):
        assert mgr.cached_icon("/a.png", 64, 1.0) is None
        assert not mgr.is_failed("/a.png", 64, 1.0)
    mgr._mark_failed(("/a.png", 64, 1.0))
    assert mgr.is_failed("/a.png", 64, 1.0)
    mgr.shutdown()


def test_directory_loader_skips_hidden_before_stat(qapp, tmp_path):
    from atbcmder.core import fs_loaders

    (tmp_path / ".hidden").write_text("h")
    (tmp_path / "shown.txt").write_text("s")
    built: list[str] = []
    real = fs_loaders.FileEntry

    def spy(*args, **kwargs):
        e = real(*args, **kwargs)
        built.append(e.name)
        return e

    got: list = []
    loader = fs_loaders.DirectoryLoader(str(tmp_path), show_hidden=False)
    loader.loaded.connect(lambda entries, path: got.extend(e.name for e in entries))
    with patch.object(fs_loaders, "FileEntry", spy):
        loader.run()
    assert ".hidden" not in built
    assert "shown.txt" in got and ".hidden" not in got


def test_model_sort_order_unchanged_without_loader_sort(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel

    for name in ("b.txt", "A.txt", "c_dir", "a_dir", "Z.md"):
        p = tmp_path / name
        if name.endswith("_dir"):
            p.mkdir()
        else:
            p.write_text(name)
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model._entries) >= 5, timeout=5000)
    names = [e.name for e in model._entries if e.name != ".."]
    assert names == ["a_dir", "c_dir", "A.txt", "b.txt", "Z.md"]
    model.shutdown()
