"""Tests for rule parsing, provider payloads, mdfind, and virtual results."""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from atbcmder.core.fs_model import FileEntry, FileSystemModel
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
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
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
