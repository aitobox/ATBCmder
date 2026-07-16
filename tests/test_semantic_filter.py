"""Tests for rule parsing, provider payloads, mdfind, and virtual results."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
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
    fallback_text_query,
    looks_like_semantic_filter,
)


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


def test_ai_client_extracts_and_rejects_commands() -> None:
    query = SemanticAIClient._extract_query(
        json.dumps({"query": 'kMDItemFSName == "*.py"cd'})
    )
    assert query == 'kMDItemFSName == "*.py"cd'

    with pytest.raises(SemanticFilterError, match="command"):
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
            lambda: page._test_result_label.text() == "Model API test succeeded.",
            timeout=3000,
        )

    page._provider_combo.setCurrentIndex(groq_index)
    page._provider_combo.setCurrentIndex(custom_index)
    assert page._model_combo.currentText() == "my-model"
    assert page._base_url_edit.text() == "https://example.invalid/v1"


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
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)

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
        def value(section, option=None, default=None):
            if option and "path" in option:
                return str(tmp_path)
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
    QTest.keyClick(view, Qt.Key.Key_F, Qt.KeyboardModifier.MetaModifier)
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
