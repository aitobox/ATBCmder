"""Guards the issue #130 split of ``core/fs_model.py``.

``fs_model`` must keep re-exporting the names that moved to ``fs_entry``,
``fs_loaders`` and ``fs_icons`` as the *same objects*, so legacy imports,
monkeypatching of model collaborators and in-place cache clearing still work.
"""
from __future__ import annotations

import pytest

from atbcmder.core import fs_entry, fs_icons, fs_loaders, fs_model


@pytest.mark.parametrize(
    ("module", "names"),
    [
        (fs_entry, ["COLUMNS", "COL_IDX", "NUM_COLS", "FileEntry", "_col_names",
                    "_fold_accents", "_format_size", "_get_owner", "_path_match_key"]),
        (fs_loaders, ["AttrPollWorker", "ColorTagLoader", "DirectoryLoader", "IsDirChecker",
                      "_attr_key", "scan_attr_snapshot", "split_archive_vfs_path"]),
        (fs_icons, ["_icon_cache_clear", "_icon_for_entry", "_thumbnail_for_entry",
                    "_get_thumb_mgr", "_type_icon_cache", "_path_icon_cache", "_category_icon_cache",
                    "_PATH_ICON_CACHE_MAX", "_THUMBNAIL_ICON_SIZE"]),
    ],
)
def test_fs_model_reexports_same_objects(module, names) -> None:
    for name in names:
        assert getattr(fs_model, name) is getattr(module, name), name


def test_icon_cache_clear_via_fs_model_clears_shared_cache() -> None:
    sentinel = object()
    fs_icons._type_icon_cache["__split_test__"] = sentinel  # type: ignore[assignment]
    try:
        fs_model._icon_cache_clear()
        assert "__split_test__" not in fs_model._type_icon_cache
    finally:
        fs_icons._type_icon_cache.pop("__split_test__", None)


def test_model_resolves_loader_classes_through_fs_model_namespace() -> None:
    """Monkeypatching ``fs_model.DirectoryLoader`` (as tests do) must reach the model."""
    import inspect

    src = inspect.getsource(fs_model.FileSystemModel)
    assert "DirectoryLoader(" in src and "IsDirChecker(" in src and "ColorTagLoader(" in src
    assert fs_model.FileSystemModel.__module__ == "atbcmder.core.fs_model"
