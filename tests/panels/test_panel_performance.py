"""Regression tests for issue #126: file panel performance.

* The attribute poll compares like-for-like (directories never compare their
  ``-1``/calculated size against ``st_size``) and scans off the GUI thread.
* ``data(DecorationRole)`` never decodes a thumbnail synchronously; failed
  decodes are negatively cached.
* Per-path icon lookups no longer evict the extension icon cache.
* Quick-filter resets do not re-run column auto-fit.
* Changing the sort column sorts the model exactly once.
"""
from __future__ import annotations

import os
import threading
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from atbcmder.core import fs_model as fs_model_mod
from atbcmder.core.config import Config
from atbcmder.core.fs_model import FileEntry, FileSystemModel


def _loaded_model(qtbot, path) -> FileSystemModel:
    model = FileSystemModel()
    model.navigate_to(str(path))
    qtbot.waitUntil(lambda: not model.is_loading and len(model._entries) > 0, timeout=5000)
    return model


def _run_poll(qtbot, model: FileSystemModel) -> None:
    model._poll_attributes()
    qtbot.waitUntil(lambda: model._attr_poll_worker is None, timeout=5000)


# ---------------------------------------------------------------------------
# Item 49 — attribute poll
# ---------------------------------------------------------------------------

def test_poll_does_not_reload_unchanged_dir_with_subdirs_and_symlinks(qtbot, tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "inner.txt").write_text("x" * 50)
    (tmp_path / "file.txt").write_text("hello")
    os.symlink(tmp_path / "file.txt", tmp_path / "link_to_file")
    os.symlink(tmp_path / "sub", tmp_path / "link_to_dir")
    os.symlink(tmp_path / "missing", tmp_path / "broken_link")

    model = _loaded_model(qtbot, tmp_path)
    # A calculated directory size must not count as a change either.
    for e in model._all_entries:
        if e.name == "sub":
            e.size = 4096
    try:
        with patch.object(model, "_do_refresh") as refresh:
            _run_poll(qtbot, model)
            refresh.assert_not_called()
    finally:
        model.shutdown()


def test_poll_detects_real_changes(qtbot, tmp_path):
    f = tmp_path / "file.txt"
    f.write_text("hello")
    model = _loaded_model(qtbot, tmp_path)
    try:
        f.write_text("hello world, now longer")
        os.utime(f, (1_000_000, 1_000_000))
        with patch.object(model, "_do_refresh") as refresh:
            _run_poll(qtbot, model)
            refresh.assert_called_once()

        model._update_attr_snapshot()
        (tmp_path / "new.txt").write_text("n")
        with patch.object(model, "_do_refresh") as refresh:
            _run_poll(qtbot, model)
            refresh.assert_called_once()
    finally:
        model.shutdown()


def test_poll_scans_off_the_gui_thread(qtbot, tmp_path):
    (tmp_path / "a.txt").write_text("a")
    model = _loaded_model(qtbot, tmp_path)
    gui = threading.get_ident()
    scan_threads: list[int] = []
    real_scandir = os.scandir

    def spy(path):
        scan_threads.append(threading.get_ident())
        return real_scandir(path)

    try:
        with patch.object(fs_model_mod.os, "scandir", side_effect=spy):
            _run_poll(qtbot, model)
        assert scan_threads, "poll never scanned the directory"
        assert gui not in scan_threads
    finally:
        model.shutdown()


def test_poll_result_discarded_after_navigation(qtbot, tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "one.txt").write_text("1")
    (b / "two.txt").write_text("2")
    model = _loaded_model(qtbot, a)
    try:
        with patch.object(model, "_do_refresh") as refresh:
            model._on_attr_poll_result(model._attr_poll_generation - 1, str(a), {"zzz": (1, 1.0)})
            model._on_attr_poll_result(model._attr_poll_generation, str(b), {"zzz": (1, 1.0)})
            refresh.assert_not_called()
    finally:
        model.shutdown()


# ---------------------------------------------------------------------------
# Item 50 — thumbnails
# ---------------------------------------------------------------------------

def _make_png(path) -> None:
    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(0xFF34C759)
    img.save(str(path))


def test_decoration_role_does_not_decode_synchronously(qtbot, tmp_path):
    from atbcmder.core.thumbnail_manager import ThumbnailManager

    _make_png(tmp_path / "photo.png")
    model = _loaded_model(qtbot, tmp_path)
    model.set_thumbnail_mode(True)
    mgr = fs_model_mod._get_thumb_mgr()
    mgr.clear_memory_cache()
    gui = threading.get_ident()
    decode_threads: list[int] = []
    real = ThumbnailManager._generate_image

    def spy(filepath, size):
        decode_threads.append(threading.get_ident())
        return real(filepath, size)

    row = next(i for i, e in enumerate(model._entries) if e.name == "photo.png")
    idx = model.index(row, 0)
    try:
        with patch.object(ThumbnailManager, "_generate_image", staticmethod(spy)), \
             patch.object(fs_model_mod.os.path, "getmtime", side_effect=AssertionError("stat in data()")):
            with qtbot.waitSignal(model.dataChanged, timeout=5000):
                icon = model.data(idx, Qt.ItemDataRole.DecorationRole)
                assert icon is not None and not icon.isNull()  # system icon fallback
        assert gui not in decode_threads
        entry = model._entries[row]
        assert mgr.cached_icon(entry.path, fs_model_mod._THUMBNAIL_ICON_SIZE, entry.mtime) is not None
    finally:
        model.shutdown()


def test_failed_thumbnail_is_negatively_cached(qtbot, tmp_path):
    from atbcmder.core.thumbnail_manager import ThumbnailManager

    bad = tmp_path / "broken.png"
    bad.write_bytes(b"not an image")
    mtime = os.path.getmtime(bad)
    mgr = ThumbnailManager(cache_dir=str(tmp_path / "cache"))
    calls: list[str] = []
    real = ThumbnailManager._generate_image

    def spy(filepath, size):
        calls.append(filepath)
        return real(filepath, size)

    with patch.object(ThumbnailManager, "_generate_image", staticmethod(spy)):
        with qtbot.waitSignal(mgr.thumbnail_ready, timeout=5000):
            mgr.request_async(str(bad), 64, mtime)
        assert mgr.is_failed(str(bad), 64, mtime)
        mgr.request_async(str(bad), 64, mtime)
        qtbot.wait(100)
    assert calls == [str(bad)]
    mgr.shutdown()


def test_thumbnail_for_entry_is_cached_icon(qtbot, tmp_path):
    img_path = tmp_path / "photo.png"
    _make_png(img_path)
    entry = FileEntry(filepath=str(img_path))
    mgr = fs_model_mod._get_thumb_mgr()
    with qtbot.waitSignal(mgr.thumbnail_ready, timeout=5000):
        assert fs_model_mod._thumbnail_for_entry(entry) is None  # queued, not decoded
    icon1 = fs_model_mod._thumbnail_for_entry(entry)
    icon2 = fs_model_mod._thumbnail_for_entry(entry)
    assert icon1 is not None and icon1 is icon2


# ---------------------------------------------------------------------------
# Item 53 — icon caches
# ---------------------------------------------------------------------------

def test_path_icons_do_not_evict_extension_icons(qapp, tmp_path):
    fs_model_mod._icon_cache_clear()
    txt = FileEntry.virtual(name="a.txt", path=str(tmp_path / "a.txt"))
    icon = fs_model_mod._icon_for_entry(txt)
    for i in range(fs_model_mod._PATH_ICON_CACHE_MAX + 50):
        p = tmp_path / f"noext_{i}"
        p.touch()
        fs_model_mod._icon_for_entry(FileEntry(filepath=str(p)))
    assert fs_model_mod._category_icon_cache.get("document") is icon
    assert len(fs_model_mod._path_icon_cache) <= fs_model_mod._PATH_ICON_CACHE_MAX


# ---------------------------------------------------------------------------
# Item 54 — auto-fit
# ---------------------------------------------------------------------------

def test_filter_reset_skips_auto_fit(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FileTableView

    for n in ("alpha.txt", "beta.txt", "gamma.txt"):
        (tmp_path / n).touch()
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "delta.txt").touch()
    model = _loaded_model(qtbot, tmp_path)
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "average")
    try:
        with patch.object(view, "_auto_fit_columns") as fit:
            model.set_filter("al")
            model.set_filter("")
            fit.assert_not_called()
            # A real directory load still re-fits.
            model.navigate_to(str(tmp_path / "other"))
            qtbot.waitUntil(lambda: fit.called, timeout=5000)
    finally:
        model.shutdown()


# ---------------------------------------------------------------------------
# Item 55 — single sort
# ---------------------------------------------------------------------------

def test_apply_panel_sort_sorts_once(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.ui.main_window import MainWindow

    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.txt").write_text("bb")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    model = panel.current_model()
    qtbot.waitUntil(lambda: not model.is_loading and model.rowCount() > 0, timeout=5000)
    real_sort = model.sort
    calls: list[tuple] = []

    def counting(col, order=Qt.SortOrder.AscendingOrder):
        calls.append((col, order))
        real_sort(col, order)

    try:
        with patch.object(model, "sort", side_effect=counting):
            MainWindow._apply_panel_sort(None, panel, 2)  # size column, changes indicator
            assert len(calls) == 1
            calls.clear()
            MainWindow._apply_panel_sort(None, panel, 2, model._sort_order)  # unchanged indicator
            assert len(calls) == 1
    finally:
        for tab in panel.tabs:
            tab.model.shutdown()
