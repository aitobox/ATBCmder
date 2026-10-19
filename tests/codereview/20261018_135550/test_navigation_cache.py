"""Regression coverage for bounded per-directory navigation state."""

import pytest

from atbcmder.core.navigation_history import NavigationHistory


@pytest.mark.parametrize("same_path", [False, True])
def test_push_bounds_both_directory_caches(same_path: bool) -> None:
    history = NavigationHistory()
    for index in range(history.MAX_CACHE_ENTRIES + 50):
        path = f"/directory/{index}"
        if same_path:
            history.set_current(path)
            history.push(path, {f"file-{index}"}, f"file-{index}")
        else:
            if index == 0:
                history.set_current(path)
            history.push(f"/directory/{index + 1}", {f"file-{index}"}, f"file-{index}")

    assert len(history._selection_cache) == history.MAX_CACHE_ENTRIES
    assert len(history._cursor_cache) == history.MAX_CACHE_ENTRIES
    assert history.get_selection("/directory/0") == set()
    assert history.get_cursor("/directory/0") is None
    assert history.get_selection("/directory/249") == {"file-249"}
    assert history.get_cursor("/directory/249") == "file-249"
    assert len(history.get_recent_list(1000)) == 100
    assert len(history.get_back_list(1000)) <= 100


def test_push_preserves_navigation_and_selection_semantics() -> None:
    history = NavigationHistory()
    changes: list[str | None] = []
    history.history_changed.connect(lambda: changes.append(history.current))
    history.set_current("/a")
    selection = {"one.txt"}
    history.push("/b", selection, "one.txt")
    assert history.get_selection("/a") is selection
    assert history.back() == "/a"
    before = len(changes)
    history.push("/a", None, "")
    assert len(changes) == before
    assert history.can_go_forward()
    assert history.get_selection("/a") == {"one.txt"}
    assert history.get_cursor("/a") == "one.txt"
    history.push("/a", set())
    assert history.get_selection("/a") == set()
    assert history.forward() == "/b"
    assert history.back() == "/a"
    history.push("/c")
    assert not history.can_go_forward()
    assert history.get_recent_list() == ["/c", "/a", "/b"]
    history.clear()
    assert history.current is None
    assert not history._selection_cache
    assert not history._cursor_cache
