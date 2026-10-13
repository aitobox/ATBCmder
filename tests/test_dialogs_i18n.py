"""
Tests for dialog standard button translations (Yes/No/OK/Cancel/etc.) and dialog UI i18n completeness.
"""
from __future__ import annotations

import pytest
from PySide6.QtCore import QLibraryInfo
from PySide6.QtWidgets import QDialogButtonBox, QMessageBox

from atbcmder.core import i18n
from atbcmder.core.i18n import (
    change_language,
    list_available_languages,
    set_language,
    setup,
    tr,
)
from atbcmder.core.retranslate import retranslate_all


@pytest.fixture(autouse=True)
def restore_language():
    yield
    set_language("en")


def _strip_accel(text: str) -> str:
    """Remove Qt '&' accelerator markers and parenthesized CJK accelerators like '(&Y)'."""
    import re
    s = re.sub(r"\s*\(&[A-Za-z]\)", "", text)
    return s.replace("&", "").strip()


def test_qmessagebox_yes_no_translated_without_qm_files(qapp, monkeypatch):
    """QMessageBox Yes/No buttons must be translated even when Qt .qm files are stripped (Nuitka builds)."""
    monkeypatch.setattr(QLibraryInfo, "path", staticmethod(lambda *a, **kw: "/nonexistent/qt/translations"))

    set_language("zh_CN")
    box = QMessageBox()
    box.setWindowTitle(tr("Clean System Junk"))
    box.setText(tr("Move 3 items to Trash?"))
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)

    yes_btn = box.button(QMessageBox.StandardButton.Yes)
    no_btn = box.button(QMessageBox.StandardButton.No)
    assert yes_btn is not None and no_btn is not None
    assert _strip_accel(yes_btn.text()) == "是", f"Expected '是', got '{yes_btn.text()}'"
    assert _strip_accel(no_btn.text()) == "否", f"Expected '否', got '{no_btn.text()}'"


def test_qmessagebox_stays_translated_when_setup_ran_before_qapp(qapp, monkeypatch):
    """If setup('zh_CN') ran before QApplication existed, change_language('zh_CN') or creating a QMessageBox must still install the Qt translator."""
    monkeypatch.setattr(QLibraryInfo, "path", staticmethod(lambda *a, **kw: "/nonexistent/qt/translations"))

    # Simulate pre-QApp state where _current_language == 'zh_CN' but _qt_translator was never installed
    set_language("zh_CN")
    if i18n._qt_translator is not None:
        qapp.removeTranslator(i18n._qt_translator)
        i18n._qt_translator = None

    # Calling change_language("zh_CN") when _current_language is already "zh_CN"
    change_language("zh_CN")

    box = QMessageBox()
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    assert _strip_accel(box.button(QMessageBox.StandardButton.Yes).text()) == "是"
    assert _strip_accel(box.button(QMessageBox.StandardButton.No).text()) == "否"


def test_qdialogbuttonbox_standard_buttons_translated_without_qm_files(qapp, monkeypatch):
    """QDialogButtonBox standard buttons (OK, Cancel, Apply, Save, Discard, Close, Reset, Yes, No) must be translated without .qm files."""
    monkeypatch.setattr(QLibraryInfo, "path", staticmethod(lambda *a, **kw: "/nonexistent/qt/translations"))

    set_language("zh_CN")
    bbox = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok
        | QDialogButtonBox.StandardButton.Cancel
        | QDialogButtonBox.StandardButton.Apply
        | QDialogButtonBox.StandardButton.Save
        | QDialogButtonBox.StandardButton.Close
        | QDialogButtonBox.StandardButton.Reset
        | QDialogButtonBox.StandardButton.Yes
        | QDialogButtonBox.StandardButton.No
    )
    assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.Ok).text()) == "确定"
    assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.Cancel).text()) == "取消"
    assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.Apply).text()) == "应用"
    assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.Save).text()) == "保存"
    assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.Close).text()) == "关闭"
    assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.Reset).text()) == "重置"
    assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.Yes).text()) == "是"
    assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.No).text()) == "否"


def test_retranslate_all_updates_standard_buttons_and_preserves_custom_button_text(qapp, monkeypatch):
    """retranslate_all() should update standard QDialogButtonBox buttons on live language switch while preserving custom button labels."""
    monkeypatch.setattr(QLibraryInfo, "path", staticmethod(lambda *a, **kw: "/nonexistent/qt/translations"))

    set_language("en")
    bbox = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    ok_btn = bbox.button(QDialogButtonBox.StandardButton.Ok)
    ok_btn.setText("Custom Action Label")

    try:
        change_language("zh_CN")
        assert ok_btn.text() == "Custom Action Label"
        assert _strip_accel(bbox.button(QDialogButtonBox.StandardButton.Cancel).text()) == "取消"
    finally:
        bbox.deleteLater()


def test_yes_no_ok_cancel_translated_across_all_non_english_languages(qapp, monkeypatch):
    """All 30 non-English locales must translate Yes, No, OK, Cancel without relying on external .qm files."""
    monkeypatch.setattr(QLibraryInfo, "path", staticmethod(lambda *a, **kw: "/nonexistent/qt/translations"))

    for lang in list_available_languages():
        if lang == "en":
            continue
        set_language(lang)
        assert tr("Yes") != "Yes" or lang in ("nl",), f"[{lang}] 'Yes' not translated in catalog"
        assert tr("Cancel") != "Cancel", f"[{lang}] 'Cancel' not translated in catalog"

        box = QMessageBox()
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        yes_text = _strip_accel(box.button(QMessageBox.StandardButton.Yes).text())
        assert yes_text != "Yes", f"[{lang}] QMessageBox Yes button remained 'Yes'"


def test_dialog_and_options_strings_in_zh_cn_and_zh_tw():
    """Verify previously untranslated or mixed-English dialog strings in zh_CN and zh_TW."""
    set_language("zh_CN")
    assert tr("Start") == "开始"
    assert tr("Reload") == "重新加载"
    assert tr("Main") == "主窗口"
    assert tr("Differ") == "文件比较器"
    assert tr("Edit Hotkey") == "编辑快捷键"
    assert tr("Hotkey Context:") == "快捷键上下文:"
    assert tr("Filter commands...") == "筛选命令..."
    assert tr("--- Separator ---") == "--- 分隔符 ---"
    assert tr("Type:") == "类型:"
    assert "\\n" not in tr(
        "The authenticity of host '{host}' cannot be established.\n"
        "{key_type} key fingerprint is {fingerprint}.\n\n"
        "Are you sure you want to continue connecting and trust this host?\n"
        "The key will be saved to {known_hosts}."
    )

    set_language("zh_TW")
    assert tr("Start") == "開始"
    assert tr("Reload") == "重新載入"
    assert tr("Main") == "主視窗"
    assert tr("Differ") == "檔案比較器"
    assert tr("Edit Hotkey") == "編輯快速鍵"
    assert tr("Hotkey Context:") == "快速鍵上下文:"
    assert tr("Filter commands...") == "篩選命令..."
    assert tr("--- Separator ---") == "--- 分隔符號 ---"
    assert tr("Type:") == "類型:"


def test_hotkeys_page_cmd_desc_falls_back_to_command_registry():
    """HotkeysPage._cmd_desc must use CommandRegistry description so commands like cm_CleanSystem are translated."""
    from atbcmder.ui.options.page_hotkeys import _cmd_desc

    set_language("zh_CN")
    desc = _cmd_desc("cm_CleanSystem")
    assert desc != "Clean System", f"Expected translated description for cm_CleanSystem, got '{desc}'"
