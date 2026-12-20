"""Tests for rule parsing, provider payloads, mdfind, and virtual results."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSizePolicy, QStatusBar
from PySide6.QtTest import QTest

from atbcmder.core.fs_model import FileEntry, FileSystemModel, _path_match_key
from atbcmder.core.semantic_filter import (
    AIProviderSettings,
    MDFindRunner,
    RuleBasedSemanticParser,
    SemanticAIClient,
    SemanticFilterError,
    SemanticIntent,
    SemanticSearchResult,
    configured_ai_providers,
    fallback_text_query,
    looks_like_semantic_filter,
)
from atbcmder.core.i18n import tr


import pytest

@pytest.fixture(autouse=True)
def _semantic_filter_session_mock(monkeypatch):
    """Prevent session restore and release notes popup in semantic filter tests."""
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)



def test_rule_parser_combines_time_size_and_pdf() -> None:
    intent = RuleBasedSemanticParser().parse("今天 大于10M的 pdf")

    assert "kMDItemContentModificationDate >= $time.today" in intent.query
    assert "kMDItemFSSize > 10000000" in intent.query
    assert 'kMDItemContentTypeTree == "com.adobe.pdf"' in intent.query
    assert intent.needs_ai is False


def test_rule_parser_handles_content_grouping_and_global_scope() -> None:
    intent = RuleBasedSemanticParser().parse('//包含 "TODO" 的代码 /group by ext')

    assert intent.global_scope is True
    assert intent.group_by == "ext"
    assert 'kMDItemTextContent == "*TODO*"cd' in intent.query
    assert 'kMDItemContentTypeTree == "public.source-code"' in intent.query


def test_rule_parser_force_ai_and_semantic_detection() -> None:
    intent = RuleBasedSemanticParser().parse("?找出上周数据库连接报错的日志")

    assert intent.force_ai is True
    assert intent.needs_ai is True
    assert looks_like_semantic_filter("大于 50M 的视频") is True
    assert looks_like_semantic_filter("git status") is False


def test_rule_parser_detects_panel_selection_operation() -> None:
    intent = RuleBasedSemanticParser().parse("请选择所有大于1MB的文件")

    assert intent.operation == "select"
    assert intent.target_type == "files"
    assert "kMDItemFSSize > 1000000" in intent.query
    assert 'kMDItemContentType != "public.folder"' in intent.query


def test_rule_parser_recognizes_including_subfolders_scope() -> None:
    intent = RuleBasedSemanticParser().parse("选择大于1MB的文件，包括子文件夹")

    assert intent.operation == "select"
    assert intent.recursive_scope is True


def test_ai_client_extracts_and_rejects_commands() -> None:
    query = SemanticAIClient._extract_query(
        json.dumps({"query": 'kMDItemFSName == "*.py"cd'})
    )
    assert query == 'kMDItemFSName == "*.py"cd'

    with pytest.raises(SemanticFilterError, match=r"command|命令"):
        SemanticAIClient._extract_query(json.dumps({"query": "mdfind '*.py'"}))


def test_gemini_uses_header_key_and_structured_response() -> None:
    settings = AIProviderSettings(
        provider="gemini",
        model="gemini-3.1-flash-lite",
        api_key="secret",
        base_url="https://example.invalid/v1beta",
    )
    client = SemanticAIClient(settings)
    client._post_json = MagicMock(return_value={
        "candidates": [{"content": {"parts": [{"text": json.dumps({
            "query": 'kMDItemFSName == "*.md"cd'
        })}]}}]
    })

    assert client.translate("markdown files") == 'kMDItemFSName == "*.md"cd'
    headers = client._post_json.call_args.args[2]
    assert headers == {"x-goog-api-key": "secret"}


def test_openai_compatible_backends_share_chat_completion_client() -> None:
    settings = AIProviderSettings(
        provider="github",
        model="gpt-4.1-mini",
        api_key="secret",
        base_url="https://models.github.ai/inference",
    )
    client = SemanticAIClient(settings)
    client._post_json = MagicMock(return_value={
        "choices": [{"message": {"content": json.dumps({
            "query": 'kMDItemFSName == "*.pdf"cd'
        })}}]
    })

    assert client.translate("PDF files") == 'kMDItemFSName == "*.pdf"cd'
    url, payload, headers = client._post_json.call_args.args
    assert url == "https://models.github.ai/inference/chat/completions"
    assert payload["model"] == "gpt-4.1-mini"
    assert "response_format" not in payload
    assert headers == {"Authorization": "Bearer secret"}


def test_provider_settings_has_defaults_for_openai_compatible_backends() -> None:
    class StubConfig:
        def get(self, _section, option=None, default=None):
            return "groq" if option == "provider" else default

    settings = AIProviderSettings.from_config(StubConfig())

    assert settings.provider == "groq"
    assert settings.model == "llama-3.3-70b-versatile"
    assert settings.base_url == "https://api.groq.com/openai/v1"


def test_configured_ai_providers_requires_complete_provider_configuration() -> None:
    class StubConfig:
        def __init__(self, values):
            self.values = values

        def get(self, section, option=None, default=None):
            return self.values.get((section, option), default)

    settings = StubConfig({
        ("semantic_filter", "openrouter_api_key"): "router-key",
        ("semantic_filter", "custom_api_key"): "custom-key",
        ("semantic_filter", "custom_model"): "my-model",
    })
    assert configured_ai_providers(settings) == ("openrouter",)

    settings.values[("semantic_filter", "ai_enabled")] = False
    assert configured_ai_providers(settings) == ()


def test_provider_options_supports_custom_endpoint_and_background_test(qtbot) -> None:
    from atbcmder.ui.options.page_semantic_filter import SemanticFilterPage

    page = SemanticFilterPage()
    qtbot.addWidget(page)
    github_index = page._provider_combo.findData("github")
    groq_index = page._provider_combo.findData("groq")
    custom_index = page._provider_combo.findData("custom")
    assert github_index >= 0
    assert groq_index >= 0
    assert custom_index >= 0

    page._provider_combo.setCurrentIndex(github_index)
    assert page._base_url_edit.text() == "https://models.github.ai/inference"
    assert page._model_combo.currentText() == "gpt-4.1-mini"

    page._provider_combo.setCurrentIndex(custom_index)
    page._model_combo.setCurrentText("my-model")
    page._base_url_edit.setText("https://example.invalid/v1")
    page._api_key_edit.setText("test-key")
    with patch(
        "atbcmder.ui.options.page_semantic_filter.SemanticAIClient.translate",
        return_value='kMDItemFSName == "*.txt"cd',
    ):
        page._test_provider()
        qtbot.waitUntil(
            lambda: page._test_result_label.text() in ("Model API test succeeded.", tr("Model API test succeeded.")),
            timeout=3000,
        )

    page._provider_combo.setCurrentIndex(groq_index)
    page._provider_combo.setCurrentIndex(custom_index)
    assert page._model_combo.currentText() == "my-model"
    assert page._base_url_edit.text() == "https://example.invalid/v1"


def test_semantic_options_saves_history_limit(qtbot) -> None:
    from atbcmder.ui.options.page_semantic_filter import SemanticFilterPage

    class StubConfig:
        def __init__(self) -> None:
            self.values: dict[tuple[str, str], object] = {
                ("semantic_filter", "history_limit"): 1000,
            }
            self.saved = False

        def get(self, section, option=None, default=None):
            return self.values.get((section, option), default)

        def set(self, section, option, value) -> None:
            self.values[(section, option)] = value

        def save(self) -> None:
            self.saved = True

    page = SemanticFilterPage()
    qtbot.addWidget(page)
    config = StubConfig()
    page._cfg = config
    page.load_settings()

    assert page._history_limit_spin.value() == 1000
    page._history_limit_spin.setValue(250)
    page.save_settings()

    assert config.values[("semantic_filter", "history_limit")] == 250
    assert config.saved is True


def test_semantic_input_prompts_for_provider_configuration(qtbot, tmp_path) -> None:
    from atbcmder.ui.main_window import MainWindow

    with patch("atbcmder.core.config.Config.get") as config_get:
        def value(*keys, default=None):
            if any("path" in k for k in keys):
                return str(tmp_path)
            if "cmdline_visible" in keys:
                return True
            return default

        config_get.side_effect = value
        window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    with patch("atbcmder.ui.main_window.configured_ai_providers", return_value=()):
        window.show_semantic_filter()

    qtbot.waitUntil(
        lambda: window._provider_setup_prompt is not None
        and window._provider_setup_prompt.isVisible(),
        timeout=2000,
    )
    assert window._semantic_input_active is False
    window._provider_setup_prompt.reject()
    qtbot.waitUntil(lambda: window._provider_setup_prompt is None, timeout=2000)

    with patch("atbcmder.ui.main_window.configured_ai_providers", return_value=()), patch(
        "atbcmder.ui.main_window.i18n.current_language", return_value="zh_CN"
    ):
        window.show_semantic_filter()
    qtbot.waitUntil(
        lambda: window._provider_setup_prompt is not None
        and window._provider_setup_prompt.isVisible(),
        timeout=2000,
    )
    assert window._provider_setup_prompt.text()  # just verify message is non-empty
    window._provider_setup_prompt.reject()


def test_command_prompt_sizes_to_active_path(qtbot, tmp_path) -> None:
    from atbcmder.ui.main_window import MainWindow

    with patch("atbcmder.core.config.Config.get") as config_get:
        def value(*keys, default=None):
            if any("path" in k for k in keys):
                return str(tmp_path)
            if "cmdline_visible" in keys:
                return True
            return default

        config_get.side_effect = value
        window = MainWindow()
    qtbot.addWidget(window)
    model = window.active_panel.current_model()
    path = "/tmp"
    model._path = path
    window._update_cmd_prompt()

    assert window.cmd_prompt.text() == "/tmp $"
    assert path in window.cmd_prompt.toolTip()
    assert window.cmd_prompt.width() == window.cmd_prompt.fontMetrics().horizontalAdvance(
        window.cmd_prompt.text()
    )
    assert window.cmd_prompt.width() <= 800
    assert window.cmd_edit.minimumWidth() == 360
    assert window.cmd_prompt.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Fixed
    assert window.cmd_prompt.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Fixed
    assert window.cmd_edit.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Fixed


def test_command_prompt_elides_long_paths_and_keeps_input_adjacent(qtbot, tmp_path) -> None:
    from atbcmder.ui.main_window import MainWindow
    from PySide6.QtWidgets import QApplication

    with patch("atbcmder.core.config.Config.get") as config_get:
        def value(*keys, default=None):
            if any("path" in k for k in keys):
                return str(tmp_path)
            if "cmdline_visible" in keys:
                return True
            return default

        config_get.side_effect = value
        window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    window.activateWindow()
    window.raise_()
    QApplication.processEvents()

    model = window.active_panel.current_model()
    # Wait for initial load to complete before overriding path
    qtbot.waitUntil(
        lambda: model._loader is None or not model._loader.isRunning(),
        timeout=5000,
    )

    # Now safely override path and update prompt without a running loader
    path = "/Volumes/Project/" + ("very-long-directory-name/" * 80)
    model._path = path
    window._update_cmd_prompt()
    qtbot.wait(10)

    expected_width = min(
        window._COMMAND_PROMPT_MAX_WIDTH,
        max(80, window.width() - window.cmd_edit.minimumWidth() - 40),
    )
    assert window.cmd_prompt.width() == expected_width
    assert window.cmd_prompt.text().startswith("…")
    assert path not in window.cmd_prompt.text()
    assert window.cmd_edit.x() == (
        window.cmd_prompt.x()
        + window.cmd_prompt.width()
        + window.cmd_line_layout.spacing()
    )


def test_show_menu_toggles_the_complete_semantic_command_row(qtbot, tmp_path) -> None:
    from atbcmder.ui.main_window import MainWindow

    with patch("atbcmder.core.config.Config.get") as config_get:
        def value(*keys, default=None):
            if any("path" in k for k in keys):
                return str(tmp_path)
            if "cmdline_visible" in keys:
                return True
            return default

        config_get.side_effect = value
        window = MainWindow()
    qtbot.addWidget(window)
    window._cfg.set = MagicMock()
    window._cfg.save = MagicMock()

    action = window._cmd_actions["cm_VisSemanticCommand"][0]
    # Since #452 the item names its action instead of carrying a check mark.
    assert action.property("toggleShown") is True
    assert action.text() == "Hide Semantic Command"
    assert window.cmd_line_widget.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Fixed

    window.cmd_VisSemanticCommand(False)
    assert window.cmd_line_widget.isHidden()
    window._cfg.set.assert_called_with("ui", "cmdline_visible", False)

    window.cmd_VisSemanticCommand(True)
    assert not window.cmd_line_widget.isHidden()
    window._cfg.set.assert_called_with("ui", "cmdline_visible", True)
    assert window._cfg.save.call_count == 2


def test_slash_shortcut_restores_hidden_semantic_command_row(qtbot, tmp_path, monkeypatch) -> None:
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    with patch("atbcmder.core.config.Config.get") as config_get:
        def value(*keys, default=None):
            if any("path" in k for k in keys):
                return str(tmp_path)
            if "cmdline_visible" in keys:
                return True
            return default

        config_get.side_effect = value
        window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window._cfg.set = MagicMock()
    window._cfg.save = MagicMock()
    action = window._cmd_actions["cm_VisSemanticCommand"][0]
    sb = window.findChild(QStatusBar)
    assert sb is None or sb.isHidden()
    window.cmd_VisSemanticCommand(False)

    with patch(
        "atbcmder.ui.main_window.configured_ai_providers", return_value=("gemini",)
    ):
        QTest.keyClick(window.active_panel.current_view(), Qt.Key.Key_Slash)

    qtbot.waitUntil(lambda: not window.cmd_line_widget.isHidden(), timeout=1000)
    assert action.property("toggleShown") is True
    assert window.cmd_edit.text() == "/"
    assert sb is None or sb.isHidden()
    window._cfg.set.assert_called_with("ui", "cmdline_visible", True)


def test_mdfind_runner_uses_onlyin_without_shell(tmp_path) -> None:
    process = MagicMock()
    process.returncode = 0
    process.communicate.return_value = ("/tmp/a.txt\n/tmp/a.txt\n/tmp/b.txt\n", "")

    with patch("atbcmder.core.semantic_filter.subprocess.Popen", return_value=process) as popen:
        paths = MDFindRunner(platform_name="darwin").search(
            'kMDItemFSName == "*.txt"cd', str(tmp_path), max_results=10
        )

    args = popen.call_args.args[0]
    assert args == [
        "mdfind",
        "-onlyin",
        str(tmp_path.resolve()),
        'kMDItemFSName == "*.txt"cd',
    ]
    assert "shell" not in popen.call_args.kwargs
    assert paths == ["/tmp/a.txt", "/tmp/b.txt"]


def test_virtual_results_restore_original_model(qtbot, tmp_path) -> None:
    first = tmp_path / "first.txt"
    second = tmp_path / "second.py"
    first.write_text("first", encoding="utf-8")
    second.write_text("second", encoding="utf-8")
    model = FileSystemModel()
    model.navigate_to(str(tmp_path), push_history=False)
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    original_names = [entry.name for entry in model.entries]

    model.set_semantic_results([FileEntry(filepath=str(second))], "代码", "ext")

    assert model.is_semantic_results is True
    assert [entry.path for entry in model.entries] == [str(second)]
    assert model.exit_semantic_results() is True
    assert model.is_semantic_results is False
    assert [entry.name for entry in model.entries] == original_names
    model.shutdown()


def test_model_selects_only_matching_direct_file_paths(qtbot, tmp_path) -> None:
    direct = tmp_path / "direct.bin"
    ignored = tmp_path / "ignored.txt"
    nested_dir = tmp_path / "nested"
    nested = nested_dir / "nested.bin"
    nested_dir.mkdir()
    direct.write_bytes(b"x")
    ignored.write_bytes(b"x")
    nested.write_bytes(b"x")
    model = FileSystemModel()
    model.navigate_to(str(tmp_path), push_history=False)
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    count = model.set_paths_selected(
        (str(direct), str(nested), str(nested_dir)),
        target_type="files",
    )

    assert count == 1
    assert [entry.path for entry in model.selected_entries()] == [str(direct)]
    model.shutdown()


def test_macos_data_volume_path_matches_spotlight_path() -> None:
    spotlight_path = "/Users/brainzhang/Downloads/travel.zip"
    panel_path = "/System/Volumes/Data/Users/brainzhang/Downloads/travel.zip"

    assert _path_match_key(panel_path) == _path_match_key(spotlight_path)

    model = FileSystemModel()
    entry = FileEntry.virtual("travel.zip", path=panel_path)
    model._all_entries = [entry]
    model._entries = [entry]
    assert model.set_paths_selected((spotlight_path,), target_type="files") == 1
    assert model.selected_entries() == [entry]
    model.shutdown()


def test_fallback_text_query_escapes_literals() -> None:
    query = fallback_text_query('a"b')
    assert '\\"' in query


def test_main_window_applies_result_and_escape_restores(qtbot, tmp_path) -> None:
    from atbcmder.ui.main_window import MainWindow

    match = tmp_path / "match.pdf"
    match.write_text("pdf", encoding="utf-8")
    with patch("atbcmder.core.config.Config.get") as config_get:
        def value(*keys, default=None):
            key = "/".join(keys)
            if "path" in key:
                return str(tmp_path)
            if key.endswith("_api_key"):
                return "test-key"
            return default

        config_get.side_effect = value
        window = MainWindow()
    qtbot.addWidget(window)
    model = window.active_panel.current_model()
    qtbot.waitUntil(
        lambda: any(entry.path == str(match) for entry in model.entries),
        timeout=5000,
    )
    view = window.active_panel.current_view()
    with patch(
        "atbcmder.ui.main_window.configured_ai_providers", return_value=("gemini",)
    ):
        QTest.keyClick(view, Qt.Key.Key_F7, Qt.KeyboardModifier.AltModifier)
    assert window._semantic_input_active is True
    assert window.cmd_edit.text() == ""
    window.exit_semantic_filter()
    worker = MagicMock()
    window._semantic_worker = worker
    result = SemanticSearchResult(
        SemanticIntent("今天的 pdf", "今天的 pdf", "query"),
        "query",
        (str(match),),
        False,
    )

    window._on_semantic_search_completed(
        worker,
        window.active_panel,
        model,
        model.current_path,
        result,
    )

    assert model.is_semantic_results is True
    assert model.entry_at(0).path == str(match)
    window.exit_semantic_filter()
    assert model.is_semantic_results is False

    nested_dir = tmp_path / "nested"
    nested_dir.mkdir()
    nested_match = nested_dir / "nested.pdf"
    nested_match.write_text("pdf", encoding="utf-8")
    select_worker = MagicMock()
    window._semantic_worker = select_worker
    select_result = SemanticSearchResult(
        SemanticIntent(
            "请选择所有大于1MB的文件",
            "请选择所有大于1MB的文件",
            "size-query",
            operation="select",
            target_type="files",
        ),
        "size-query",
        (str(match), str(nested_match)),
        False,
    )

    window._on_semantic_search_completed(
        select_worker,
        window.active_panel,
        model,
        model.current_path,
        select_result,
    )

    assert model.is_semantic_results is False
    assert [entry.path for entry in model.selected_entries()] == [str(match)]


def test_recursive_semantic_command_loads_flat_view_before_starting_worker(qtbot, tmp_path) -> None:
    from atbcmder.ui.main_window import MainWindow

    nested_dir = tmp_path / "nested"
    nested_dir.mkdir()
    (tmp_path / "direct.txt").write_text("direct", encoding="utf-8")
    (nested_dir / "nested.txt").write_text("nested", encoding="utf-8")

    with patch("atbcmder.core.config.Config.get") as config_get:
        def value(*keys, default=None):
            if any("path" in k for k in keys):
                return str(tmp_path)
            if "cmdline_visible" in keys:
                return True
            return default

        config_get.side_effect = value
        window = MainWindow()
    qtbot.addWidget(window)
    model = window.active_panel.current_model()
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    class SignalStub:
        def connect(self, _callback) -> None:
            pass

    class FakeWorker:
        instances: list["FakeWorker"] = []

        def __init__(self, *_args, **_kwargs) -> None:
            self.search_completed = SignalStub()
            self.search_failed = SignalStub()
            self.finished = SignalStub()
            self.started = False
            self.instances.append(self)

        def isRunning(self) -> bool:
            return False

        def requestInterruption(self) -> None:
            pass

        def start(self) -> None:
            self.started = True

        def deleteLater(self) -> None:
            pass

    with patch("atbcmder.ui.main_window.SemanticSearchWorker", FakeWorker):
        window._run_semantic_filter("select files including subfolders")
        assert model.flat_view is True
        assert FakeWorker.instances == []
        qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
        qtbot.waitUntil(lambda: bool(FakeWorker.instances), timeout=2000)

    assert FakeWorker.instances[0].started is True
    assert any(entry.path == str(nested_dir / "nested.txt") for entry in model.entries)
    window._semantic_worker = None
    window._semantic_workers.clear()


def test_recursive_search_results_apply_to_flat_view_entries(qtbot, tmp_path) -> None:
    from atbcmder.ui.main_window import MainWindow

    nested_dir = tmp_path / "nested"
    nested_dir.mkdir()
    direct = tmp_path / "direct.txt"
    nested = nested_dir / "nested.txt"
    direct.write_text("direct", encoding="utf-8")
    nested.write_text("nested", encoding="utf-8")

    with patch("atbcmder.core.config.Config.get") as config_get:
        def value(*keys, default=None):
            if any("path" in k for k in keys):
                return str(tmp_path)
            if "cmdline_visible" in keys:
                return True
            return default

        config_get.side_effect = value
        window = MainWindow()
    qtbot.addWidget(window)
    model = window.active_panel.current_model()
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
    model.set_flat_view(True)
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    selection_worker = MagicMock()
    window._semantic_worker = selection_worker
    selection_result = SemanticSearchResult(
        SemanticIntent(
            "select files including subfolders",
            "select files including subfolders",
            "query",
            operation="select",
            target_type="files",
            recursive_scope=True,
        ),
        "query",
        (str(direct), str(nested)),
        False,
    )
    window._on_semantic_search_completed(
        selection_worker,
        window.active_panel,
        model,
        model.current_path,
        selection_result,
    )

    assert {entry.path for entry in model.selected_entries()} == {str(direct), str(nested)}

    filter_worker = MagicMock()
    window._semantic_worker = filter_worker
    filter_result = SemanticSearchResult(
        SemanticIntent(
            "show files including subfolders",
            "show files including subfolders",
            "query",
            recursive_scope=True,
        ),
        "query",
        (str(nested),),
        False,
    )
    window._on_semantic_search_completed(
        filter_worker,
        window.active_panel,
        model,
        model.current_path,
        filter_result,
    )

    assert model.is_semantic_results is True
    assert [entry.path for entry in model.entries] == [str(nested)]
    model.exit_semantic_results()
    assert model.flat_view is True
    assert any(entry.path == str(direct) for entry in model.entries)
    assert any(entry.path == str(nested) for entry in model.entries)


def test_semantic_filter_page_timeout_label_matches_platform(qapp, monkeypatch) -> None:
    from atbcmder.ui.options.page_semantic_filter import SemanticFilterPage
    from tests._platform import pretend_platform

    pretend_platform(monkeypatch, "linux")
    page_linux = SemanticFilterPage()
    assert page_linux._mdfind_timeout_label.text() == "File search (seconds):"
    assert page_linux._mdfind_timeout_spin.isEnabled()

    pretend_platform(monkeypatch, "darwin")
    page_macos = SemanticFilterPage()
    assert page_macos._mdfind_timeout_label.text() == "Spotlight search (seconds):"
