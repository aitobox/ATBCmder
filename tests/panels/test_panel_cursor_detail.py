"""Tests for the Stylish footer cursor detail widget and its controller."""
from __future__ import annotations

import threading
from collections.abc import Callable, Iterator

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QFontMetrics, QImage, QRegion
from PySide6.QtWidgets import QSizePolicy, QWidget

from atbcmder.core import i18n
from atbcmder.core.cursor_detail_probe import NO_DETAIL, CursorDetailData, DetailKind
from atbcmder.core.fs_model import COL_IDX, FileEntry
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui import cursor_detail_widget as mod
from atbcmder.ui.cursor_detail_widget import CursorDetailController, PanelCursorDetailWidget
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.file_panel_tab import FilePanelTab
from atbcmder.ui.panel_footer import _caption_tabular_font

_IMAGE = CursorDetailData(kind=DetailKind.IMAGE, width=1920, height=1080, f_number=2.8, iso=100)
_BROKEN = CursorDetailData(kind=DetailKind.SYMLINK, link_target="gone.txt", link_broken=True)


# ---------------------------------------------------------------------------
# Widget
# ---------------------------------------------------------------------------

@pytest.fixture
def widget(qtbot) -> PanelCursorDetailWidget:
    w = PanelCursorDetailWidget()
    qtbot.addWidget(w)
    w.resize(500, 20)
    return w


def _render(widget: PanelCursorDetailWidget) -> QImage:
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag(0))
    return image


def _has_color(image: QImage, name: str) -> bool:
    """True when text of that color was painted, whatever the font's antialiasing."""
    want = QColor(name)
    for y in range(image.height()):
        for x in range(image.width()):
            got = image.pixelColor(x, y)
            if got.alpha() > 100 and max(
                abs(got.red() - want.red()), abs(got.green() - want.green()), abs(got.blue() - want.blue())
            ) <= 6:
                return True
    return False


def test_widget_never_forces_the_panel_wider(widget) -> None:
    widget.set_detail("a" * 500, _IMAGE)
    assert widget.minimumWidth() == 0
    assert widget.sizeHint().width() == widget.minimumSizeHint().width() == 0
    policy = widget.sizePolicy()
    assert policy.horizontalPolicy() is QSizePolicy.Policy.Expanding
    assert policy.verticalPolicy() is QSizePolicy.Policy.Fixed


@pytest.mark.parametrize(("width", "parts"), [
    (640, ("name", "1920×1080", "f/2.8 · ISO 100")),
    (639, ("name", "1920×1080", "")),
    (480, ("name", "1920×1080", "")),
    (479, ("", "", "")),
])
def test_breakpoints(widget, width, parts) -> None:
    widget.set_detail("name", _IMAGE)
    widget.set_panel_width(width)
    assert widget.visible_parts() == parts
    assert bool(widget.toolTip()) is (width >= 480)
    assert widget.accessibleName() == widget.toolTip()


def test_tooltip_is_complete_and_literal(widget) -> None:
    widget.set_detail("<b>x</b>.txt", _IMAGE)
    assert widget.toolTip() == "<qt>&lt;b&gt;x&lt;/b&gt;.txt · 1920×1080 · f/2.8 · ISO 100</qt>"
    assert widget.accessibleName().startswith("<b>x</b>.txt")


def test_layout_drops_secondary_then_shortens_prefix(widget) -> None:
    widget.set_detail("a_rather_long_file_name.jpeg", _IMAGE)
    fm = QFontMetrics(_caption_tabular_font())
    full = widget._layout_parts(fm, 2000)
    assert [role for role, _ in full] == ["instant", "primary", "secondary"]
    tight = fm.horizontalAdvance("1920×1080 · ") + 70
    parts = widget._layout_parts(fm, tight)
    assert [role for role, _ in parts][:2] == ["instant", "primary"]
    assert "…" in parts[0][1] and parts[1][1] == "1920×1080"
    for available in range(0, 400, 7):
        used = " · ".join(text for _, text in widget._layout_parts(fm, available))
        assert fm.horizontalAdvance(used) <= available + 2


@pytest.mark.parametrize("rtl", [False, True])
def test_divider_sits_on_the_leading_edge(widget, rtl) -> None:
    widget.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
    assert _render(widget).pixelColor(0, 10).alpha() == 0
    widget.set_detail("name")
    image = _render(widget)
    hairline = QColor(ThemeManager.instance().tokens().hairline)
    lead, trail = (499, 0) if rtl else (0, 499)
    assert image.pixelColor(lead, 10) == hairline
    assert image.pixelColor(trail, 10).alpha() == 0


def test_warning_uses_danger_color(widget) -> None:
    danger = ThemeManager.instance().tokens().danger
    widget.set_detail("", _IMAGE)
    assert not _has_color(_render(widget), danger)
    widget.set_detail("", _BROKEN)
    assert _has_color(_render(widget), danger)


def test_active_state_changes_text_color(widget) -> None:
    widget.set_detail("WWWWWW")
    text = ThemeManager.instance().tokens().text
    assert not _has_color(_render(widget), text)
    widget.set_active(True)
    assert _has_color(_render(widget), text)


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------

def _entry(name: str, *, path: str = "", is_dir: bool = False, rel_dir: str = "", mtime: float = 1.0) -> FileEntry:
    entry = FileEntry.virtual(name, is_dir=is_dir, size=-1 if is_dir else 10, mtime=mtime, path=path or f"/w/{name}")
    entry.rel_dir = rel_dir
    return entry


def _load(tab: FilePanelTab, entries: list[FileEntry], path: str = "/w") -> None:
    model = tab.model
    model._loader_token += 1
    model._path = path
    model._pending_nav_token = None
    model._nav_token += 1
    model._on_loaded(entries, path, model._loader_token)


@pytest.fixture
def probes(monkeypatch) -> list[str]:
    calls: list[str] = []

    def fake(path: str, **_kwargs: object) -> CursorDetailData:
        calls.append(path)
        return _IMAGE

    monkeypatch.setattr(mod, "probe_cursor_detail", fake)
    monkeypatch.setattr(CursorDetailController, "DEBOUNCE_MS", 5)
    return calls


@pytest.fixture
def tab(qtbot, tmp_path) -> Iterator[FilePanelTab]:
    t = FilePanelTab(str(tmp_path))
    qtbot.addWidget(t)
    t.resize(900, 400)
    qtbot.waitUntil(lambda: not t.model.is_loading, timeout=5000)
    t.table_view.setColumnWidth(COL_IDX["name"], 400)
    yield t
    t.model.shutdown()


@pytest.fixture
def controller(widget, tab, probes) -> Iterator[CursorDetailController]:
    c = CursorDetailController(widget)
    c.bind(tab)
    yield c
    c.shutdown()


def _name_width(tab: FilePanelTab, width: int) -> None:
    tab.table_view.setColumnWidth(COL_IDX["name"], width)


def test_probe_result_is_shown_after_debounce(qtbot, controller, widget, tab, probes) -> None:
    _load(tab, [_entry("a.png")])
    assert widget.detail() == NO_DETAIL
    qtbot.waitUntil(lambda: widget.detail() == _IMAGE)
    assert probes == ["/w/a.png"]


def test_fast_cursor_movement_probes_only_the_last_entry(qtbot, controller, widget, tab, probes) -> None:
    controller._debounce.setInterval(60)
    _load(tab, [_entry(f"{i}.png") for i in range(8)])
    for row in range(8):
        tab.model.set_active_row(row)
    qtbot.waitUntil(lambda: widget.detail() == _IMAGE)
    assert probes == ["/w/7.png"]


def test_cache_is_reused_until_the_file_changes(qtbot, controller, widget, tab, probes) -> None:
    _load(tab, [_entry("a.png"), _entry("b.png")])
    qtbot.waitUntil(lambda: probes == ["/w/a.png"] and widget.detail() == _IMAGE)
    tab.model.set_active_row(1)
    qtbot.waitUntil(lambda: len(probes) == 2 and widget.detail() == _IMAGE)
    tab.model.set_active_row(0)
    assert widget.detail() == _IMAGE  # immediately, without a probe
    _load(tab, [_entry("a.png", mtime=2.0), _entry("b.png")])
    qtbot.waitUntil(lambda: len(probes) == 3)


def test_cache_is_bounded(controller) -> None:
    for i in range(controller.CACHE_SIZE + 10):
        controller._on_probed(-1, (f"/f{i}", 0.0, 0), _IMAGE)
    assert len(controller._cache) == controller.CACHE_SIZE
    assert ("/f0", 0.0, 0) not in controller._cache


def test_link_results_are_not_cached(controller) -> None:
    controller._on_probed(-1, ("/l", 0.0, 0), _BROKEN)
    controller._on_probed(-1, ("/d", 0.0, 0), CursorDetailData(kind=DetailKind.DIRECTORY, access_denied=True))
    assert not controller._cache


def test_stale_result_is_ignored(qtbot, controller, widget, tab, monkeypatch) -> None:
    release, started = threading.Event(), threading.Event()

    def slow(path: str, **_kwargs: object) -> CursorDetailData:
        if path.endswith("slow.png"):
            started.set()
            release.wait(5)
            return _BROKEN
        return _IMAGE

    monkeypatch.setattr(mod, "probe_cursor_detail", slow)
    _load(tab, [_entry("fast.png"), _entry("slow.png")])
    tab.model.set_active_row(1)
    qtbot.waitUntil(started.is_set)
    tab.model.set_active_row(0)
    release.set()
    seen: list[CursorDetailData] = []
    qtbot.waitUntil(lambda: seen.append(widget.detail()) or widget.detail() == _IMAGE)
    assert _BROKEN not in seen


def test_virtual_entries_are_not_probed(qtbot, controller, widget, tab, probes) -> None:
    _load(tab, [_entry("..", path="/parent", is_dir=True), _entry("x", path="vfs:///a.zip/x")])
    assert widget.visible_parts()[0] == "/parent"
    assert not controller._debounce.isActive()
    tab.model.set_active_row(1)
    assert not controller._debounce.isActive()
    qtbot.wait(40)
    assert probes == []


def test_name_shown_only_while_truncated(controller, widget, tab) -> None:
    name = "a_long_file_name_that_needs_room.txt"
    _load(tab, [_entry(name)])
    _name_width(tab, 700)
    assert widget.visible_parts()[0] == ""
    _name_width(tab, 80)
    assert widget.visible_parts()[0] == name


def test_search_results_show_folder_only_without_readable_path(qtbot, controller, widget, tab, probes) -> None:
    path_col = COL_IDX["path"]
    _load(tab, [_entry("hit.txt", path="/deep/dir/hit.txt", rel_dir="/deep/dir")], "search://Results")
    _name_width(tab, 400)
    tab.table_view.setColumnHidden(path_col, True)
    assert widget.visible_parts()[0] == "/deep/dir"
    tab.table_view.setColumnHidden(path_col, False)
    tab.table_view.setColumnWidth(path_col, 600)
    assert widget.visible_parts()[0] == ""
    tab.table_view.setColumnWidth(path_col, 50)
    assert widget.visible_parts()[0] == "/deep/dir"
    _name_width(tab, 40)
    assert widget.visible_parts()[0] == "/deep/dir/hit.txt"
    qtbot.waitUntil(lambda: probes == ["/deep/dir/hit.txt"])  # local hits still probe


def test_thumbnail_view_follows_card_width(qtbot, controller, widget, tab) -> None:
    name = "a_long_file_name_that_does_not_fit_on_a_small_card_at_all.txt"
    _load(tab, [_entry(name), _entry("s.txt")])
    _name_width(tab, 900)
    assert widget.visible_parts()[0] == ""
    tab.set_view_mode("thumbnail")
    assert widget.visible_parts()[0] == name
    tab.model.set_active_row(1)
    assert widget.visible_parts()[0] == ""
    tab.model.set_active_row(0)
    tab.thumb_view.set_thumbnail_size(48)
    assert widget.visible_parts()[0] == name


def test_narrow_panel_does_not_probe(qtbot, controller, widget, tab, probes) -> None:
    controller.set_panel_width(400)
    _load(tab, [_entry("a.png")])
    qtbot.wait(40)
    assert probes == []
    controller.set_panel_width(700)
    qtbot.waitUntil(lambda: widget.detail() == _IMAGE)


def test_language_switch_reformats_without_probing(qtbot, controller, widget, tab, probes, monkeypatch) -> None:
    folder = CursorDetailData(kind=DetailKind.DIRECTORY)
    monkeypatch.setattr(mod, "probe_cursor_detail", lambda path, **_k: probes.append(path) or folder)
    _load(tab, [_entry("d", is_dir=True)])
    qtbot.waitUntil(lambda: widget.detail() == folder)
    english = widget.visible_parts()[1]
    monkeypatch.setattr(
        "atbcmder.core.cursor_detail_probe.tr", lambda text: f"<{text}>")
    controller.retranslate_ui()
    assert widget.visible_parts()[1] == f"<{english}>"
    assert len(probes) == 1
    assert i18n.tr(english)


def test_shutdown_stops_work_and_bind_restarts_it(qtbot, controller, widget, tab, probes) -> None:
    _load(tab, [_entry("a.png")])
    controller.shutdown()
    assert controller._pool.activeThreadCount() == 0
    tab.model.set_active_row(-1)
    tab.model.set_active_row(0)
    qtbot.wait(40)
    assert probes == [] and widget.visible_parts() == ("", "", "")
    controller.bind(tab)
    qtbot.waitUntil(lambda: widget.detail() == _IMAGE)


# ---------------------------------------------------------------------------
# FilePanel integration
# ---------------------------------------------------------------------------

@pytest.fixture
def make_panel(qtbot, tmp_path, probes) -> Iterator[Callable[..., FilePanel]]:
    manager = ThemeManager.instance()
    before = manager.get_theme()
    manager.apply("stylish")
    (tmp_path / "a.png").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.png").write_text("x")
    panels: list[FilePanel] = []

    def make(width: int = 900, path: str = "") -> FilePanel:
        panel = FilePanel(path or str(tmp_path))
        qtbot.addWidget(panel)
        panel.resize(width, 420)
        panel.show()
        qtbot.waitUntil(lambda: not panel.current_model().is_loading, timeout=5000)
        panels.append(panel)
        return panel

    yield make
    for panel in panels:
        panel.shutdown_cursor_detail()
        for model in panel.all_models():
            model.shutdown()
    manager.apply(before)


def _focus(panel: FilePanel, name: str) -> None:
    model = panel.current_model()
    model.set_active_row(next(i for i, e in enumerate(model.entries) if e.name == name))


def _shows_image(panel: FilePanel) -> bool:
    return panel.cursor_detail.detail() == _IMAGE


def test_panels_are_independent(qtbot, make_panel) -> None:
    left, right = make_panel(), make_panel()
    _focus(left, "a.png")
    _focus(right, "..")
    qtbot.waitUntil(lambda: _shows_image(left))
    assert right.cursor_detail.visible_parts()[0] and not right.cursor_detail.visible_parts()[1]
    left.set_active_appearance(True)
    assert left.cursor_detail._active and not right.cursor_detail._active


def test_parent_entry_shows_its_path(make_panel, tmp_path) -> None:
    panel = make_panel()
    _focus(panel, "..")
    assert panel.cursor_detail.visible_parts() == (str(tmp_path.parent), "", "")


def test_live_column_resize_updates_name(make_panel) -> None:
    panel = make_panel()
    _focus(panel, "a.png")
    view = panel.current_tab().table_view
    view.setColumnWidth(COL_IDX["name"], 400)
    assert panel.cursor_detail.visible_parts()[0] == ""
    view.setColumnWidth(COL_IDX["name"], 30)
    assert panel.cursor_detail.visible_parts()[0] == "a.png"


@pytest.mark.parametrize("label", ["status_notify_label", "quick_status_label", "mask_status_label"])
def test_yields_to_transient_labels_and_restores(qtbot, make_panel, label) -> None:
    panel = make_panel()
    _focus(panel, "a.png")
    qtbot.waitUntil(lambda: _shows_image(panel))
    getattr(panel, label).show()
    assert panel.cursor_detail.visible_parts() == ("", "", "")
    getattr(panel, label).hide()
    assert _shows_image(panel)  # from the cache


def test_yields_to_notification_until_it_expires(qtbot, make_panel) -> None:
    panel = make_panel()
    _focus(panel, "a.png")
    qtbot.waitUntil(lambda: _shows_image(panel))
    panel.show_status_message("Copied", timeout_ms=50)
    assert not _shows_image(panel)
    qtbot.waitUntil(lambda: _shows_image(panel))


def test_yields_while_loading_and_in_semantic_results(qtbot, make_panel) -> None:
    panel = make_panel()
    model = panel.current_model()
    _focus(panel, "a.png")
    qtbot.waitUntil(lambda: _shows_image(panel))
    model._is_navigation = True
    model._is_loading_flag = True
    assert not _shows_image(panel)
    model._is_loading_flag = False
    assert _shows_image(panel)
    model._is_navigation = False  # a watcher refresh keeps the details
    model._is_loading_flag = True
    assert _shows_image(panel)
    model._is_loading_flag = False
    model.set_semantic_results(list(model.entries), "query")
    assert panel.cursor_detail.visible_parts() == ("", "", "")
    model.exit_semantic_results()
    qtbot.waitUntil(lambda: _shows_image(panel))


def test_yields_to_quick_view(qtbot, make_panel) -> None:
    panel = make_panel()
    _focus(panel, "a.png")
    qtbot.waitUntil(lambda: _shows_image(panel))
    panel.set_quick_view_mode(True)
    assert not _shows_image(panel)
    panel.set_quick_view_mode(False)
    assert _shows_image(panel)


def test_shares_the_row_with_search_status(qtbot, make_panel, tmp_path) -> None:
    panel = make_panel()
    hit = str(tmp_path / "sub" / "b.png")
    panel.add_search_results_tab([hit])
    qtbot.waitUntil(lambda: _shows_image(panel))
    assert not panel.status_label.isHidden()


def test_shares_the_row_with_capped_flat_view(qtbot, make_panel, probes) -> None:
    panel = make_panel(2000)  # room for a readable Path column with any system font
    model = panel.current_model()
    model.set_flat_view(True)
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
    model._flat_capped = True
    model._emit_loaded_status()
    _focus(panel, "b.png")
    qtbot.waitUntil(lambda: _shows_image(panel))
    assert not panel.status_label.isHidden()
    panel.current_tab().table_view.setColumnWidth(COL_IDX["path"], 500)
    qtbot.waitUntil(lambda: panel.cursor_detail.visible_parts()[0] == "")
    panel.current_tab().table_view.setColumnHidden(COL_IDX["path"], True)
    # With a stretched column Qt resizes the sections on the next event loop pass.
    qtbot.waitUntil(lambda: panel.cursor_detail.visible_parts()[0] == "sub")


def test_tab_switch_rebinds_and_ignores_the_hidden_tab(qtbot, make_panel, tmp_path) -> None:
    panel = make_panel()
    first = panel.current_tab()
    panel.add_tab(str(tmp_path / "sub"))
    qtbot.waitUntil(lambda: not panel.current_model().is_loading, timeout=5000)
    _focus(panel, "..")
    assert panel.cursor_detail.visible_parts()[0] == str(tmp_path)
    first.model.set_active_row(1)
    assert panel.cursor_detail.visible_parts()[0] == str(tmp_path)
    panel.close_tab(1)
    first.model.set_active_row(0)
    assert panel.cursor_detail.visible_parts()[0] == str(tmp_path.parent)


@pytest.mark.parametrize(("width", "level"), [(900, 2), (560, 1), (400, 0)])
def test_panel_width_selects_the_breakpoint(qtbot, make_panel, width, level) -> None:
    panel = make_panel(width)
    _focus(panel, "a.png")
    if level:
        qtbot.waitUntil(lambda: _shows_image(panel))
    _, primary, secondary = panel.cursor_detail.visible_parts()
    assert (bool(primary), bool(secondary)) == (level > 0, level > 1)
    assert panel.width() == width


def test_classic_footer_is_unchanged(qtbot, make_panel, probes) -> None:
    panel = make_panel()
    ThemeManager.instance().apply("classic")
    layout = panel.status_container.layout()
    widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
    assert widgets == [
        panel.status_label, panel.mask_status_label, panel.quick_status_label, panel.status_notify_label]
    assert layout.stretch(0) == 1
    assert panel.cursor_detail.isHidden()
    probes.clear()
    _focus(panel, "a.png")
    qtbot.wait(40)
    assert probes == []
    ThemeManager.instance().apply("stylish")
    qtbot.waitUntil(lambda: _shows_image(panel))
    assert not panel.cursor_detail.isHidden()


def test_close_stops_the_probe_thread(qtbot, make_panel, probes) -> None:
    panel = make_panel()
    _focus(panel, "a.png")
    panel.close()
    controller = panel._cursor_detail_controller
    assert controller._pool.activeThreadCount() == 0
    assert not controller._debounce.isActive()
    probes.clear()
    _focus(panel, "..")
    _focus(panel, "a.png")
    qtbot.wait(40)
    assert probes == []
