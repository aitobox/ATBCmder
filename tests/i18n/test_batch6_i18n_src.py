"""Tests for Batch 6 i18n source fixes (P1-20, P1-54, P1-89)."""
from __future__ import annotations

import gettext
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QRectF, QThreadPool
from PySide6.QtGui import QColor, QImage

from atbcmder.core import i18n
from atbcmder.core.semantic_filter import (
    AIProviderSettings,
    MDFindRunner,
    SemanticAIClient,
    SemanticFilterError,
    fallback_text_query,
)
from atbcmder.ui import image_editor as image_editor_mod
from atbcmder.ui.image_editor import ImageEditorDialog, WatermarkGraphicsItem
from atbcmder.ui.options import page_hotkeys as page_hotkeys_mod
from atbcmder.ui.options.page_hotkeys import HotkeysPage, _cmd_desc

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


class _MappingTranslations(gettext.NullTranslations):
    """Test translation table injected into ``atbcmder.core.i18n``."""

    def __init__(self, mapping: dict[str, str]) -> None:
        super().__init__()
        self._mapping = mapping

    def gettext(self, message: str) -> str:
        return self._mapping.get(message, message)


def test_p1_20_semantic_filter_errors_route_through_i18n(monkeypatch, tmp_path) -> None:
    translations = {
        "No API key configured for %s": "[TR] No key: %s",
        "Gemini returned an unexpected response": "[TR] Bad Gemini JSON",
        "Search scope is not a directory: %s": "[TR] Missing dir: %s",
        "mdfind is not available on this Mac": "[TR] Missing mdfind",
        "Search cancelled": "[TR] Cancelled",
        "mdfind timed out": "[TR] Timed out",
        "mdfind exited with code %d": "[TR] Exit %d",
        "Enter a file-search description": "[TR] Empty query",
    }
    monkeypatch.setattr(i18n, "_translation", _MappingTranslations(translations))

    # 1. No API key configured
    no_key_client = SemanticAIClient(
        AIProviderSettings(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="",
            base_url="https://example.invalid/v1",
        )
    )
    with pytest.raises(SemanticFilterError, match=r"^\[TR\] No key: Openai$"):
        no_key_client.translate("pdf files")

    # 2. Gemini unexpected response structure
    gemini_client = SemanticAIClient(
        AIProviderSettings(
            provider="gemini",
            model="gemini-3.1-flash-lite",
            api_key="secret",
            base_url="https://example.invalid/v1beta",
        )
    )
    gemini_client._post_json = MagicMock(return_value={"candidates": []})
    with pytest.raises(SemanticFilterError, match=r"^\[TR\] Bad Gemini JSON$"):
        gemini_client.translate("pdf files")

    runner = MDFindRunner(platform_name="darwin")

    # 3. Search scope is not a directory
    missing_dir = tmp_path / "does_not_exist"
    with pytest.raises(SemanticFilterError) as scope_exc:
        runner.search('kMDItemFSName == "*"', str(missing_dir))
    assert str(scope_exc.value) == f"[TR] Missing dir: {missing_dir}"

    # 4. mdfind executable missing
    with patch("atbcmder.core.semantic_filter.subprocess.Popen", side_effect=FileNotFoundError):
        with pytest.raises(SemanticFilterError, match=r"^\[TR\] Missing mdfind$"):
            runner.search('kMDItemFSName == "*"', None)

    # 5. Search cancelled
    cancelled_proc = MagicMock()
    with patch("atbcmder.core.semantic_filter.subprocess.Popen", return_value=cancelled_proc):
        with pytest.raises(SemanticFilterError, match=r"^\[TR\] Cancelled$"):
            runner.search('kMDItemFSName == "*"', None, cancelled=lambda: True)
    cancelled_proc.kill.assert_called_once()
    cancelled_proc.communicate.assert_called_once()

    # 6. mdfind timed out
    timeout_proc = MagicMock()
    with patch("atbcmder.core.semantic_filter.subprocess.Popen", return_value=timeout_proc):
        with pytest.raises(SemanticFilterError, match=r"^\[TR\] Timed out$"):
            runner.search('kMDItemFSName == "*"', None, timeout_seconds=-1)
    timeout_proc.kill.assert_called_once()
    timeout_proc.communicate.assert_called_once()

    # 7. mdfind exited with non-zero code (empty stderr falls back to translated message)
    failed_proc = MagicMock()
    failed_proc.returncode = 2
    failed_proc.communicate.return_value = ("", "   ")
    with patch("atbcmder.core.semantic_filter.subprocess.Popen", return_value=failed_proc):
        with pytest.raises(SemanticFilterError, match=r"^\[TR\] Exit 2$"):
            runner.search('kMDItemFSName == "*"', None)

    stderr_proc = MagicMock()
    stderr_proc.returncode = 1
    stderr_proc.communicate.return_value = ("", "  syntax error in query  \n")
    with patch("atbcmder.core.semantic_filter.subprocess.Popen", return_value=stderr_proc):
        with pytest.raises(SemanticFilterError, match=r"^syntax error in query$"):
            runner.search('kMDItemFSName == "*"', None)

    # 8. Empty fallback text query
    with pytest.raises(SemanticFilterError, match=r"^\[TR\] Empty query$"):
        fallback_text_query("   ")


def test_p1_54_watermark_presets_use_pure_english_source_and_respect_user_edits(
    qtbot, tmp_path, monkeypatch
) -> None:
    source_text = Path(image_editor_mod.__file__).read_text(encoding="utf-8")
    for legacy_fragment in (
        "DO NOT COPY /",
        "CONFIDENTIAL /",
        "FOR AUDIT ONLY /",
        "SAMPLE /",
    ):
        assert legacy_fragment not in source_text
    assert not _CJK_RE.search(source_text)

    item = WatermarkGraphicsItem(QRectF(0, 0, 200, 200))
    assert item.text == "DO NOT COPY"
    assert not _CJK_RE.search(item.text)

    img_path = tmp_path / "wm_source.png"
    img = QImage(64, 64, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    QThreadPool.globalInstance().waitForDone(1000)

    assert dialog._txt_wm_input.text() == "DO NOT COPY"
    assert dialog.canvas.watermark_item.text == "DO NOT COPY"
    assert dialog.canvas.watermark_item.isVisible() is False

    # Live retranslation before watermark activation keeps watermark hidden & unmodified
    monkeypatch.setattr(
        i18n,
        "_translation",
        _MappingTranslations(
            {
                "DO NOT COPY": "[TR] DO NOT COPY",
                "CONFIDENTIAL": "[TR] CONFIDENTIAL",
                "FOR AUDIT ONLY": "[TR] FOR AUDIT ONLY",
                "SAMPLE": "[TR] SAMPLE",
            }
        ),
    )
    dialog.retranslate_ui()
    assert dialog._txt_wm_input.text() == "[TR] DO NOT COPY"
    assert dialog.canvas.watermark_item.text == "[TR] DO NOT COPY"
    assert dialog.canvas.watermark_item.isVisible() is False

    # Restore English and click all 4 preset buttons
    monkeypatch.setattr(i18n, "_translation", _MappingTranslations({}))
    dialog.retranslate_ui()
    assert dialog._txt_wm_input.text() == "DO NOT COPY"

    expected_presets = [
        (dialog._btn_pre_tiled, "DO NOT COPY"),
        (dialog._btn_pre_stamp, "CONFIDENTIAL"),
        (dialog._btn_pre_banner, "FOR AUDIT ONLY"),
        (dialog._btn_pre_single, "SAMPLE"),
    ]
    for button, expected_text in expected_presets:
        button.click()
        assert dialog._txt_wm_input.text() == expected_text
        assert dialog.canvas.watermark_item.text == expected_text
        assert not _CJK_RE.search(expected_text)

    # Preset text updates on retranslate_ui() while unedited
    monkeypatch.setattr(
        i18n,
        "_translation",
        _MappingTranslations({"SAMPLE": "[TR] SAMPLE"}),
    )
    dialog.retranslate_ui()
    assert dialog._txt_wm_input.text() == "[TR] SAMPLE"
    assert dialog.canvas.watermark_item.text == "[TR] SAMPLE"

    # User-edited watermark text must not be overwritten by live retranslation
    dialog._txt_wm_input.setText("My Custom Watermark")
    monkeypatch.setattr(
        i18n,
        "_translation",
        _MappingTranslations(
            {
                "DO NOT COPY": "[TR2] DO NOT COPY",
                "SAMPLE": "[TR2] SAMPLE",
            }
        ),
    )
    dialog.retranslate_ui()
    assert dialog._txt_wm_input.text() == "My Custom Watermark"
    assert dialog.canvas.watermark_item.text == "My Custom Watermark"


def test_p1_89_activate_tab_by_index_desc_translates_and_extracts(
    qtbot, tmp_path, monkeypatch
) -> None:
    from atbcmder.core import cmd_registry
    from atbcmder.core import config as cfg_mod
    from atbcmder.core import hotkeys as hk_mod
    from atbcmder.core.config import Config
    from scripts.extract_strings import extract

    assert _cmd_desc("cm_ActivateTabByIndex") == "Activate Tab By Index"

    monkeypatch.setattr(
        i18n,
        "_translation",
        _MappingTranslations({"Activate Tab By Index": "[GETTEXT] Activate Tab By Index"}),
    )
    assert _cmd_desc("cm_ActivateTabByIndex") == "[GETTEXT] Activate Tab By Index"

    monkeypatch.setattr(
        page_hotkeys_mod,
        "tr",
        lambda msg: "[TR] " + msg if msg == "Activate Tab By Index" else msg,
    )
    assert _cmd_desc("cm_ActivateTabByIndex") == "[TR] Activate Tab By Index"

    # Verify AST extraction captures all new Batch 6 source strings cleanly
    src_pkg_dir = Path(image_editor_mod.__file__).resolve().parents[1]
    extracted = extract(src_pkg_dir, skip_dirs=("locale", "scripts", "tests"))
    for msgid in (
        "No API key configured for %s",
        "Gemini returned an unexpected response",
        "Search scope is not a directory: %s",
        "mdfind is not available on this Mac",
        "Search cancelled",
        "mdfind timed out",
        "mdfind exited with code %d",
        "Enter a file-search description",
        "DO NOT COPY",
        "CONFIDENTIAL",
        "FOR AUDIT ONLY",
        "SAMPLE",
        "Activate Tab By Index",
    ):
        assert msgid in extracted, f"Missing from AST extraction: {msgid}"

    # Verify HotkeysPage picks up translated description on live retranslation
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    monkeypatch.setenv("ATMCMDER_CONFIG_PATH", str(tmp_path))
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    monkeypatch.setattr(hk_mod, "hotkey_config_path", lambda: tmp_path / "atbcmder_hotkeys.xml")
    Config._instance = None
    hk_mod.HotkeyManager._reset_instance()

    reg = cmd_registry.get_registry()
    had_cmd = reg.is_registered("cm_ActivateTabByIndex")
    if not had_cmd:
        reg.register("cm_ActivateTabByIndex", lambda *_a, **_kw: None)
    try:
        page = HotkeysPage()
        qtbot.addWidget(page)
        rows = [
            row
            for row in range(page.table.rowCount())
            if page.table.item(row, 0).text() == "cm_ActivateTabByIndex"
        ]
        assert len(rows) == 1
        assert page.table.item(rows[0], 1).text() == "[TR] Activate Tab By Index"
    finally:
        if not had_cmd:
            reg._commands.pop("cm_ActivateTabByIndex", None)
        Config._instance = None
        hk_mod.HotkeyManager._reset_instance()
