"""Tests for semantic Lucide file-type icons in :mod:`atbcmder.core.fs_icons` (issue #166)."""
from __future__ import annotations

import pytest
from PySide6.QtGui import QIcon

from atbcmder.core import fs_icons
from atbcmder.core.fs_entry import FileEntry


@pytest.fixture(autouse=True)
def _clean_caches(qapp):
    fs_icons._icon_cache_clear()
    yield
    fs_icons._icon_cache_clear()


def _file(name: str) -> FileEntry:
    return FileEntry.virtual(name=name, path=f"vfs:///tmp/archive.zip/{name}")


@pytest.mark.parametrize(
    ("ext", "category"),
    [
        ("zip", "archive"), ("7z", "archive"), ("dmg", "archive"), ("zst", "archive"),
        ("mp3", "audio"), ("flac", "audio"), ("m4a", "audio"),
        ("mp4", "video"), ("mkv", "video"), ("mov", "video"),
        ("png", "image"), ("jpeg", "image"), ("svg", "image"), ("heic", "image"),
        ("py", "code"), ("rs", "code"), ("json", "code"), ("sh", "code"), ("ts", "code"),
        ("txt", "document"), ("md", "document"), ("pdf", "document"), ("docx", "document"),
        ("xlsx", "spreadsheet"), ("csv", "spreadsheet"),
        ("pptx", "presentation"), ("key", "presentation"),
        ("exe", "executable"), ("dylib", "executable"), ("bat", "executable"),
        ("ZIP", "archive"), ("Py", "code"),
        ("weirdext", "default"), ("", "default"),
    ],
)
def test_category_for_ext(ext: str, category: str) -> None:
    assert fs_icons._category_for_ext(ext) == category


def test_every_category_has_an_existing_lucide_asset() -> None:
    from atbcmder.ui.utils import _LUCIDE_DIR

    categories = set(fs_icons._EXT_TO_CATEGORY.values()) | {"default"}
    assert categories <= set(fs_icons._CATEGORY_TO_ICON_NAME)
    for name in fs_icons._CATEGORY_TO_ICON_NAME.values():
        assert (_LUCIDE_DIR / f"{name}.svg").exists(), name


def test_categories_return_distinct_non_null_icons() -> None:
    names = ["a.zip", "a.mp3", "a.mp4", "a.png", "a.py", "a.md",
             "a.xlsx", "a.pptx", "a.exe", "a.unknownext"]
    icons = [fs_icons._icon_for_entry(_file(n)) for n in names]
    for icon in icons:
        assert isinstance(icon, QIcon) and not icon.isNull()
    keys = {icon.cacheKey() for icon in icons}
    assert len(keys) == len(names)


def test_same_category_shares_singleton_instance() -> None:
    a = fs_icons._icon_for_entry(_file("one.zip"))
    b = fs_icons._icon_for_entry(_file("two.7z"))
    c = fs_icons._icon_for_entry(_file("three.TAR"))
    assert a is b is c
    assert fs_icons._category_icon_cache["archive"] is a


def test_known_and_unknown_extensions_never_query_provider(monkeypatch) -> None:
    class _Boom:
        def icon(self, *_args):  # pragma: no cover - must not be called
            raise AssertionError("QFileIconProvider must not be queried")

    monkeypatch.setattr(fs_icons, "_get_icon_provider", lambda: _Boom())
    fs_icons._icon_for_entry(_file("song.flac"))
    fs_icons._icon_for_entry(_file("mystery.qqq"))


def test_unknown_extension_uses_default_category_icon() -> None:
    icon = fs_icons._icon_for_entry(_file("mystery.qqq"))
    assert fs_icons._category_icon_cache["default"] is icon
    assert fs_icons._icon_for_entry(_file("other.zzz")) is icon


def test_directory_keeps_folder_icon() -> None:
    entry = FileEntry.virtual(name="dir.zip", is_dir=True, path="/tmp/dir.zip")
    icon = fs_icons._icon_for_entry(entry)
    assert fs_icons._type_icon_cache["__folder__"] is icon
    assert "archive" not in fs_icons._category_icon_cache


def test_extensionless_real_file_still_uses_path_lookup(tmp_path) -> None:
    makefile = tmp_path / "Makefile"
    makefile.write_text("all:\n")
    icon = fs_icons._icon_for_entry(FileEntry(filepath=str(makefile)))
    assert fs_icons._path_icon_cache.get(str(makefile)) is icon


def test_icon_cache_clear_invalidates_category_cache() -> None:
    fs_icons._icon_for_entry(_file("a.mp4"))
    assert "video" in fs_icons._category_icon_cache
    fs_icons._icon_cache_clear()
    assert not fs_icons._category_icon_cache
    fs_icons._icon_for_entry(_file("a.mp4"))
    assert "video" in fs_icons._category_icon_cache


def test_theme_invalidation_clears_category_cache() -> None:
    from atbcmder.ui.utils import invalidate_icon_cache

    fs_icons._icon_for_entry(_file("a.png"))
    assert fs_icons._category_icon_cache
    invalidate_icon_cache()
    assert not fs_icons._category_icon_cache


def test_missing_svg_falls_back_to_system_file_icon(monkeypatch) -> None:
    monkeypatch.setitem(fs_icons._CATEGORY_TO_ICON_NAME, "audio", "definitely-not-an-icon")
    icon = fs_icons._icon_for_entry(_file("a.mp3"))
    assert isinstance(icon, QIcon) and not icon.isNull()


def test_large_category_icon_renders_at_thumbnail_resolution() -> None:
    small = fs_icons._icon_for_entry(_file("a.zip"))
    large = fs_icons._icon_for_entry(_file("a.zip"), large=True)
    icon_t, kind = fs_icons.thumbnail_icon_and_kind(_file("a.zip"))

    assert kind == "category"
    assert large is icon_t
    assert fs_icons._category_icon_cache["archive"] is small
    assert fs_icons._thumbnail_category_icon_cache["archive"] is large
    assert small.pixmap(64, 64).width() == 16
    assert large.pixmap(64, 64).width() >= 64


def test_thumbnail_category_cache_cleared_on_invalidation() -> None:
    from atbcmder.ui.utils import invalidate_icon_cache

    fs_icons._icon_for_entry(_file("a.zip"), large=True)
    assert "archive" in fs_icons._thumbnail_category_icon_cache
    fs_icons._icon_cache_clear()
    assert not fs_icons._thumbnail_category_icon_cache

    fs_icons._icon_for_entry(_file("a.mp4"), large=True)
    assert "video" in fs_icons._thumbnail_category_icon_cache
    invalidate_icon_cache()
    assert not fs_icons._thumbnail_category_icon_cache
