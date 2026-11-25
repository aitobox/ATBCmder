import os
import pytest
from PySide6.QtCore import Qt
from atbcmder.ui.search_dlg import SearchDialog
from atbcmder.core.i18n import tr


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module
    from atbcmder.core.config import Config

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    Config._instance = None
    yield
    Config._instance = None


def test_search_dlg_regex_checkbox_default_and_toggle(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    # By default, regex checkbox is unchecked
    assert hasattr(dlg, "regex_cb")
    assert not dlg.regex_cb.isChecked()
    assert dlg.pattern_input.placeholderText() == tr("e.g. txt, test, *.py (wildcards & substrings)")

    # Toggle regex checkbox
    dlg.regex_cb.setChecked(True)
    assert dlg.regex_cb.isChecked()
    assert dlg.pattern_input.placeholderText() == tr("e.g. ^test_.*\\.py$, \\d+ (regular expression)")

    # Toggle back
    dlg.regex_cb.setChecked(False)
    assert dlg.pattern_input.placeholderText() == tr("e.g. txt, test, *.py (wildcards & substrings)")


def test_search_dlg_retranslate_ui(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    dlg.retranslate_ui()
    assert dlg.regex_cb.text() == tr("Regular Expression")


def test_search_dlg_chinese_translation(qtbot, tmp_path):
    from atbcmder.core.i18n import change_language, _current_language
    old_lang = _current_language
    try:
        change_language("zh_CN")
        dlg = SearchDialog(str(tmp_path))
        qtbot.addWidget(dlg)

        dlg.retranslate_ui()
        assert dlg.windowTitle() == "查找文件"
        assert dlg.search_btn.text() == "开始搜索 (&S)"
        assert dlg.deep_scan_btn.text() == "深度扫描 (&D)"
        assert dlg.feed_to_listbox_btn.text() == "发送到列表框 (&L)"
        assert dlg.go_to_btn.text() == "转到文件 (&G)"
        assert dlg.regex_cb.text() == "正则表达式"
        assert "天" in dlg.days_spin.suffix()
    finally:
        change_language(old_lang)


def test_search_dlg_invalid_regex_status_message(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    dlg.regex_cb.setChecked(True)
    dlg.pattern_input.setText("[unclosed_bracket")

    from atbcmder.core.search_backends import DeepScanWorker
    dlg._start_search(DeepScanWorker)

    assert "Invalid regular expression" in dlg.status_label.text()
    assert dlg.worker is None or not dlg.worker.isRunning()


def test_search_dlg_buttons_and_signals(qtbot, tmp_path):
    f1 = str(tmp_path / "result1.txt")
    f2 = str(tmp_path / "result2.py")

    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    # Initial states
    assert not dlg.go_to_btn.isEnabled()
    assert not dlg.view_btn.isEnabled()
    assert not dlg.edit_btn.isEnabled()
    assert not dlg.feed_to_listbox_btn.isEnabled()

    # Simulate files found
    dlg._on_file_found(f1)
    dlg._on_file_found(f2)
    assert dlg.feed_to_listbox_btn.isEnabled()
    assert not dlg.go_to_btn.isEnabled()  # nothing selected yet

    # Select first item
    dlg.results_list.setCurrentRow(0)
    assert dlg.go_to_btn.isEnabled()
    assert dlg.view_btn.isEnabled()
    assert dlg.edit_btn.isEnabled()

    # Test view_file_requested signal
    with qtbot.waitSignal(dlg.view_file_requested) as blocker:
        dlg.view_btn.click()
    assert blocker.args == [f1]

    # Test edit_file_requested signal
    with qtbot.waitSignal(dlg.edit_file_requested) as blocker:
        dlg.edit_btn.click()
    assert blocker.args == [f1]

    # Test F3 shortcut
    with qtbot.waitSignal(dlg.view_file_requested) as blocker:
        dlg.f3_shortcut.activated.emit()
    assert blocker.args == [f1]

    # Test F4 shortcut
    with qtbot.waitSignal(dlg.edit_file_requested) as blocker:
        dlg.f4_shortcut.activated.emit()
    assert blocker.args == [f1]

    # Test feed_to_listbox_requested signal
    with qtbot.waitSignal(dlg.feed_to_listbox_requested) as blocker:
        dlg.feed_to_listbox_btn.click()
    assert blocker.args == [[f1, f2]]

    # Test go_to_file_requested signal via item activation
    with qtbot.waitSignal(dlg.go_to_file_requested) as blocker:
        dlg._on_item_activated(dlg.results_list.item(1))
    assert blocker.args == [f2]


def test_search_dlg_session_state_memory(qtbot, tmp_path):
    dlg1 = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg1)

    dlg1.pattern_input.setText("*.custom")
    dlg1.regex_cb.setChecked(True)
    dlg1.done(1)

    dlg2 = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg2)

    assert dlg2.pattern_input.text() == "*.custom"
    assert dlg2.regex_cb.isChecked() is True

    # Reset static session state for other tests
    SearchDialog._last_pattern = "*"
    SearchDialog._last_is_regex = False


def test_search_dlg_enter_triggers_search(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    searches_started = []
    dlg._start_search = lambda backend: searches_started.append(backend)

    dlg._trigger_enter_search()
    assert len(searches_started) == 1


def test_search_dlg_star_hotkeys_regex_no_error(qtbot, tmp_path):
    f = tmp_path / "page_hotkeys.py"
    f.write_text("content")

    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    dlg.pattern_input.setText("*hotkeys*")
    dlg.regex_cb.setChecked(True)

    from atbcmder.core.search_backends import DeepScanWorker
    dlg._start_search(DeepScanWorker)

    assert "Invalid regular expression" not in dlg.status_label.text()
    assert dlg.worker is not None
    qtbot.waitUntil(lambda: dlg.results_list.count() == 1, timeout=3000)
    dlg.worker.wait()


def test_search_dlg_no_instant_search_on_typing(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    # Typing should NOT start search automatically
    dlg.pattern_input.setText("keyword")
    dlg.content_input.setText("search_text")
    dlg.regex_cb.setChecked(True)
    dlg.min_size_spin.setValue(10)

    qtbot.wait(100)
    assert dlg.worker is None
    assert not dlg._is_searching


def test_search_dlg_start_stop_button_toggle(qtbot, tmp_path):
    (tmp_path / "test_file.txt").write_text("hello")

    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    # Initial state
    assert dlg.search_btn.text() == tr("&Start Search")
    assert dlg.deep_scan_btn.isEnabled()
    assert not dlg._is_searching

    # Mock long-running search
    searches = []
    dlg._start_default_search = lambda: dlg._start_search(DeepScanWorker)
    from atbcmder.core.search_backends import DeepScanWorker

    dlg.search_btn.click()
    assert dlg._is_searching
    assert dlg.search_btn.text() == tr("&Stop Search")
    assert not dlg.deep_scan_btn.isEnabled()

    # Click stop
    dlg.search_btn.click()
    assert not dlg._is_searching
    assert dlg.search_btn.text() == tr("&Start Search")
    assert dlg.deep_scan_btn.isEnabled()


def test_search_dlg_escape_stops_search(qtbot, tmp_path):
    from PySide6.QtGui import QKeyEvent

    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    from atbcmder.core.search_backends import DeepScanWorker
    dlg._start_search(DeepScanWorker)
    assert dlg._is_searching

    # Press Escape
    key_event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(key_event)

    assert not dlg._is_searching
    assert dlg.search_btn.text() == tr("&Start Search")


def test_search_dlg_large_batch_handling(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    items_1 = [str(tmp_path / f"batch1_file_{i}.txt") for i in range(500)]
    items_2 = [str(tmp_path / f"batch2_file_{i}.txt") for i in range(500)]

    dlg._on_batch_found(items_1)
    assert dlg.results_list.count() == 500
    assert len(dlg._found_filepaths) == 500
    assert dlg.feed_to_listbox_btn.isEnabled()

    dlg._on_batch_found(items_2)
    assert dlg.results_list.count() == 1000
    assert len(dlg._found_filepaths) == 1000

    # Feed to listbox should return all 1000 items directly from _found_filepaths
    with qtbot.waitSignal(dlg.feed_to_listbox_requested) as blocker:
        dlg._feed_to_listbox()
    assert len(blocker.args[0]) == 1000
    assert blocker.args[0][0] == items_1[0]
    assert blocker.args[0][-1] == items_2[-1]


def test_search_dlg_stop_search_idempotent_and_ui_state(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    from atbcmder.core.search_backends import BaseSearchWorker

    class SlowWorker(BaseSearchWorker):
        def run(self):
            while not self._cancelled:
                self.msleep(10)

    dlg._start_search(SlowWorker)
    assert dlg._is_searching
    assert dlg.search_btn.text() == tr("&Stop Search")

    items = [str(tmp_path / f"file_{i}.txt") for i in range(50)]
    dlg._on_batch_found(items)

    dlg._stop_search()
    assert not dlg._is_searching
    assert dlg.search_btn.text() == tr("&Start Search")
    assert dlg.deep_scan_btn.isEnabled()
    assert (
        "Search stopped" in dlg.status_label.text()
        or tr("Search stopped") in dlg.status_label.text()
        or "已停止" in dlg.status_label.text()
    )
    assert "50" in dlg.status_label.text()
    assert dlg.feed_to_listbox_btn.isEnabled()

    # Second stop should be a no-op and not raise or change status
    current_status = dlg.status_label.text()
    dlg._stop_search()
    assert dlg.status_label.text() == current_status


def test_search_dlg_feed_to_listbox_integration(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    f1 = tmp_path / "found_1.txt"
    f2 = tmp_path / "found_2.py"
    f1.write_text("a")
    f2.write_text("b")

    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)

    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)
    dlg.feed_to_listbox_requested.connect(panel.add_search_results_tab)

    dlg._on_file_found(str(f1))
    dlg._on_file_found(str(f2))

    dlg.feed_to_listbox_btn.click()

    assert len(panel.tabs) == 2
    curr_tab = panel.current_tab()
    assert curr_tab.model.current_path == "search://Search Results"
    assert curr_tab.model.rowCount() == 2

    # Verify event loop stability
    qtbot.wait(300)
    assert curr_tab.model.current_path == "search://Search Results"
    assert curr_tab.model.rowCount() == 2


def test_search_dlg_invalid_start_directory(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path / "non_existent_folder"))
    qtbot.addWidget(dlg)

    from atbcmder.core.search_backends import DeepScanWorker
    dlg._start_search(DeepScanWorker)

    assert "Directory not found" in dlg.status_label.text()
    assert dlg.worker is None or not dlg.worker.isRunning()


def test_search_results_navigate_parent_to_item_directory(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    sub = tmp_path / "subfolder"
    sub.mkdir()
    f1 = sub / "item.txt"
    f1.write_text("test")

    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)

    panel.add_search_results_tab([str(f1)], title="Search Results")
    curr_tab = panel.current_tab()
    assert curr_tab.model.is_search_results

    # With active row on f1, navigate_parent should jump to subfolder, NOT "search:"
    curr_tab.model.navigate_parent()
    expected_path = os.path.normpath(str(sub))
    qtbot.waitUntil(lambda: os.path.normpath(curr_tab.model.current_path) == expected_path, timeout=3000)
    assert not curr_tab.model.current_path.startswith("search:")


def test_search_dlg_width_and_size_constraints(qtbot, tmp_path):
    long_path = str(tmp_path) + "/" + ("very_long_nested_directory_level_" * 30)
    dlg = SearchDialog(long_path)
    qtbot.addWidget(dlg)

    assert dlg.maximumWidth() <= 1000
    assert dlg.minimumWidth() <= dlg.maximumWidth()
    assert dlg.minimumHeight() == 480
    assert dlg.width() <= dlg.maximumWidth()

    # Attempt to resize beyond maximum width
    dlg.resize(3000, 600)
    assert dlg.width() <= dlg.maximumWidth()
    assert dlg.width() <= 1000


def test_search_dlg_path_tooltip(qtbot, tmp_path):
    initial = str(tmp_path / "initial_folder")
    dlg = SearchDialog(initial)
    qtbot.addWidget(dlg)

    assert dlg.path_input.toolTip() == initial

    updated = str(tmp_path / "another_folder")
    dlg.path_input.setText(updated)
    assert dlg.path_input.toolTip() == updated


# ---------------------------------------------------------------------------
# Regression tests for Issue #95: Enter key double-trigger aborting search
# ---------------------------------------------------------------------------

def test_enter_key_on_pattern_input_starts_search_not_stops(qtbot, tmp_path, monkeypatch):
    """Pressing Enter in pattern_input should trigger _start_default_search exactly once
    and must NOT trigger _stop_search (regression for #95)."""
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    calls = []

    def fake_start():
        calls.append("start")
        dlg._is_searching = True  # simulate the flag being set

    def fake_stop():
        calls.append("stop")

    monkeypatch.setattr(dlg, "_start_default_search", fake_start)
    monkeypatch.setattr(dlg, "_stop_search", fake_stop)

    # Emit returnPressed on the pattern input (simulates Enter key press)
    dlg.pattern_input.returnPressed.emit()

    assert calls == ["start"], (
        f"Expected only ['start'] but got {calls}. "
        "Enter key is triggering _stop_search (double-trigger bug #95)."
    )


def test_enter_key_on_path_input_starts_search(qtbot, tmp_path, monkeypatch):
    """Pressing Enter in path_input should start search, not stop it (regression for #95)."""
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    calls = []

    def fake_start():
        calls.append("start")
        dlg._is_searching = True

    def fake_stop():
        calls.append("stop")

    monkeypatch.setattr(dlg, "_start_default_search", fake_start)
    monkeypatch.setattr(dlg, "_stop_search", fake_stop)

    dlg.path_input.returnPressed.emit()

    assert calls == ["start"], (
        f"path_input Enter key regression: expected ['start'], got {calls}"
    )


def test_enter_key_on_content_input_starts_search(qtbot, tmp_path, monkeypatch):
    """Pressing Enter in content_input should start search, not stop it (regression for #95)."""
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    calls = []

    def fake_start():
        calls.append("start")
        dlg._is_searching = True

    def fake_stop():
        calls.append("stop")

    monkeypatch.setattr(dlg, "_start_default_search", fake_start)
    monkeypatch.setattr(dlg, "_stop_search", fake_stop)

    dlg.content_input.returnPressed.emit()

    assert calls == ["start"], (
        f"content_input Enter key regression: expected ['start'], got {calls}"
    )


def test_search_btn_click_during_search_stops_it(qtbot, tmp_path, monkeypatch):
    """Mouse-clicking the search button during an active search should still stop the search.
    This verifies the fix does not break the stop-search user path."""
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    calls = []

    def fake_start():
        calls.append("start")
        dlg._is_searching = True

    def fake_stop():
        calls.append("stop")
        dlg._is_searching = False

    monkeypatch.setattr(dlg, "_start_default_search", fake_start)
    monkeypatch.setattr(dlg, "_stop_search", fake_stop)

    # Simulate an active search
    dlg._is_searching = True

    # Mouse click on the button while searching -> should stop
    dlg.search_btn.click()

    assert "stop" in calls, (
        "Clicking search button while searching should call _stop_search"
    )
    assert "start" not in calls, (
        "Clicking search button while searching must NOT call _start_default_search"
    )


def test_search_btn_is_not_default_button(qtbot, tmp_path):
    """search_btn must not be the QDialog default button to prevent Enter double-trigger (#95)."""
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    assert not dlg.search_btn.isDefault(), (
        "search_btn.isDefault() must be False to prevent Enter key double-trigger bug (#95)"
    )
    assert not dlg.search_btn.autoDefault(), (
        "search_btn.autoDefault() must be False to prevent Enter key double-trigger bug (#95)"
    )


def test_search_dlg_default_focus_on_pattern_input(qtbot, tmp_path):
    """Opening SearchDialog must default focus to pattern_input (#94)."""
    SearchDialog._last_pattern = ""
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitExposed(dlg)
    dlg.activateWindow()

    assert dlg.focusWidget() == dlg.pattern_input, (
        f"Expected pattern_input to have focus, but got {dlg.focusWidget()}"
    )


def test_search_dlg_selects_all_pattern_text_on_show(qtbot, tmp_path):
    """Opening SearchDialog with pre-filled pattern must select all pattern text (#94)."""
    old_pattern = SearchDialog._last_pattern
    try:
        SearchDialog._last_pattern = "*.py"
        dlg = SearchDialog(str(tmp_path))
        qtbot.addWidget(dlg)
        dlg.show()
        qtbot.waitExposed(dlg)
        dlg.activateWindow()

        assert dlg.focusWidget() == dlg.pattern_input
        assert dlg.pattern_input.selectedText() == "*.py", (
            f"Expected selected text '*.py', got '{dlg.pattern_input.selectedText()}'"
        )
    finally:
        SearchDialog._last_pattern = old_pattern


def test_search_dlg_tab_order(qtbot, tmp_path):
    """Tab order must start with pattern_input -> regex_cb -> path_input (#94)."""
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    assert dlg.pattern_input.nextInFocusChain() == dlg.regex_cb
    assert dlg.regex_cb.nextInFocusChain() == dlg.path_input





