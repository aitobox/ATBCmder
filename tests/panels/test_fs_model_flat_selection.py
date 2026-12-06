"""Regression tests for flat-view / quick-filter selection state (issue #162)."""

import os

from atbcmder.core.fs_model import FileSystemModel


def _tree(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "dup.txt").write_text("a")
    (tmp_path / "b" / "dup.txt").write_text("b")
    (tmp_path / "top.txt").write_text("t")
    (tmp_path / "other.log").write_text("o")


def _load(qtbot, model):
    qtbot.waitUntil(lambda: not model.is_loading, timeout=10000)
    qtbot.wait(50)


def _row_of(model, path):
    for i, e in enumerate(model.entries):
        if e.path == path:
            return i
    raise AssertionError(f"{path} not listed")


def _selected_paths(model):
    return {e.path for e in model.selected_entries()}


def _open(qtbot, tmp_path):
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    _load(qtbot, model)
    return model


def test_soft_cap_warning_is_final_status(qtbot, tmp_path, monkeypatch):
    for i in range(80):
        (tmp_path / f"f{i:03}.txt").write_text("x")
    model = _open(qtbot, tmp_path)
    try:
        real_get = model._cfg.get

        def fake_get(section, key, default=None):
            if (section, key) == ("flat_view", "soft_cap"):
                return 20
            if (section, key) == ("flat_view", "batch_size"):
                return 10
            return real_get(section, key, default=default)

        monkeypatch.setattr(model._cfg, "get", fake_get)
        statuses: list[str] = []
        model.status_changed.connect(statuses.append)
        model.set_flat_view(True)
        _load(qtbot, model)
        qtbot.wait(300)
        assert model._flat_capped
        assert len(model.entries) <= 21  # cap + ".."
        assert "truncated" in statuses[-1]

        # A progress signal the loader queued before the cap took effect
        # (stale token) must not overwrite the terminal status.
        model._on_progress(0, 80, str(tmp_path), model._loader_token - 1)
        model._on_progress(0, 80, str(tmp_path), model._loader_token)
        assert "truncated" in statuses[-1]
    finally:
        model.shutdown()


def test_pending_watcher_timer_does_not_reload_flat_view(qtbot, tmp_path, monkeypatch):
    for i in range(40):
        (tmp_path / f"f{i:03}.txt").write_text("x")
    model = _open(qtbot, tmp_path)
    try:
        real_get = model._cfg.get

        def fake_get(section, key, default=None):
            if (section, key) == ("flat_view", "soft_cap"):
                return 20
            if (section, key) == ("flat_view", "batch_size"):
                return 10
            return real_get(section, key, default=default)

        monkeypatch.setattr(model._cfg, "get", fake_get)

        # Simulate a watcher report arriving just before switching to flat view.
        model._on_dir_changed(str(tmp_path), frozenset({"f000.txt"}))
        assert model._refresh_timer.isActive()

        model.set_flat_view(True)
        assert not model._refresh_timer.isActive()
        _load(qtbot, model)
        assert model._flat_capped

        reloads = 0
        orig_load = model._load_directory

        def spy_load() -> None:
            nonlocal reloads
            reloads += 1
            orig_load()

        monkeypatch.setattr(model, "_load_directory", spy_load)
        qtbot.wait(500)
        model._on_refresh_timer()
        assert reloads == 0
        assert model._flat_capped
    finally:
        model.shutdown()


def test_flat_refresh_keeps_selection_by_full_path(qtbot, tmp_path):
    _tree(tmp_path)
    model = _open(qtbot, tmp_path)
    try:
        model.set_flat_view(True)
        _load(qtbot, model)
        target = str(tmp_path / "b" / "dup.txt")
        model.select_indices({_row_of(model, target)})
        model.refresh()
        _load(qtbot, model)
        assert _selected_paths(model) == {target}
    finally:
        model.shutdown()


def test_flat_toggle_preserves_selection_and_drops_stale_rows(qtbot, tmp_path):
    _tree(tmp_path)
    model = _open(qtbot, tmp_path)
    try:
        top = str(tmp_path / "top.txt")
        model.select_indices({_row_of(model, top)})
        model.set_flat_view(True)
        # Streamed rows must not inherit row indices from the normal listing.
        assert model._selected == set()
        _load(qtbot, model)
        assert _selected_paths(model) == {top}
        model.set_flat_view(False)
        _load(qtbot, model)
        assert _selected_paths(model) == {top}
    finally:
        model.shutdown()


def test_failed_flat_toggle_rolls_back_with_selection(qtbot, tmp_path):
    _tree(tmp_path)
    model = _open(qtbot, tmp_path)
    try:
        top = str(tmp_path / "top.txt")
        model.select_indices({_row_of(model, top)})
        model.set_flat_view(True)
        assert model._nav_rollback is not None
        model._on_load_error("boom", model.current_path, model._loader_token)
        assert model.flat_view is False
        _load(qtbot, model)
        assert _selected_paths(model) == {top}
    finally:
        model.shutdown()


def test_failed_unflatten_rollback_stops_attr_poll_and_restores(qtbot, tmp_path):
    _tree(tmp_path)
    model = _open(qtbot, tmp_path)
    try:
        model.set_flat_view(True)
        _load(qtbot, model)
        target = str(tmp_path / "a" / "dup.txt")
        model.select_indices({_row_of(model, target)})
        model.set_flat_view(False)
        model._attr_poll_timer.start(100000)
        model._on_load_error("boom", model.current_path, model._loader_token)
        assert model.flat_view is True
        assert not model._attr_poll_timer.isActive()
        _load(qtbot, model)
        assert _selected_paths(model) == {target}
    finally:
        model.shutdown()


def test_set_filter_emits_selection_changed(qtbot, tmp_path):
    _tree(tmp_path)
    model = _open(qtbot, tmp_path)
    try:
        model.select_indices({_row_of(model, str(tmp_path / "other.log"))})
        with qtbot.waitSignal(model.selection_changed, timeout=1000) as blocker:
            model.set_filter("top")
        assert blocker.args[0] == 0
    finally:
        model.shutdown()


def test_select_indices_replace_clears_hidden_selection(qtbot, tmp_path):
    _tree(tmp_path)
    model = _open(qtbot, tmp_path)
    try:
        model.select_indices({_row_of(model, str(tmp_path / "other.log"))})
        model.set_filter("top")
        assert model._hidden_selected
        model.select_indices(set())
        model.set_filter("")
        assert _selected_paths(model) == set()
    finally:
        model.shutdown()


def test_refresh_preserves_hidden_selection_under_filter(qtbot, tmp_path):
    _tree(tmp_path)
    model = _open(qtbot, tmp_path)
    try:
        other = str(tmp_path / "other.log")
        top = str(tmp_path / "top.txt")
        model.select_indices({_row_of(model, other), _row_of(model, top)})
        model.set_filter("top")
        (tmp_path / "top2.txt").write_text("new")
        model.refresh()
        _load(qtbot, model)
        assert _selected_paths(model) == {top}
        model.set_filter("")
        assert _selected_paths(model) == {top, other}
    finally:
        model.shutdown()


def test_hidden_selection_dropped_when_file_removed(qtbot, tmp_path):
    _tree(tmp_path)
    model = _open(qtbot, tmp_path)
    try:
        other = str(tmp_path / "other.log")
        model.select_indices({_row_of(model, other)})
        model.set_filter("top")
        os.remove(other)
        model.refresh()
        _load(qtbot, model)
        model.set_filter("")
        assert _selected_paths(model) == set()
    finally:
        model.shutdown()
