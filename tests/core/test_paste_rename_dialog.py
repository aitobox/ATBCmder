"""Validate clipboard rename choices before accepting the dialog."""
from pathlib import Path
import gettext

from PySide6.QtWidgets import QDialog
from tests._paths import REPO_ROOT


def test_suggestion_selects_stem(qtbot, tmp_path: Path) -> None:
    from atbcmder.ui.paste_rename_dialog import PasteRenameDialog
    dialog = PasteRenameDialog(str(tmp_path / "note.txt"), str(tmp_path), "note (1).txt", set(), multiple=False)
    qtbot.addWidget(dialog)
    assert dialog.name_edit.selectedText() == "note (1)"
    assert dialog.auto_rename.isHidden()


def test_emoji_stem_fully_selected(qtbot, tmp_path: Path) -> None:
    from atbcmder.ui.paste_rename_dialog import PasteRenameDialog
    dialog = PasteRenameDialog(str(tmp_path / "😀report.txt"), str(tmp_path), "😀report (1).txt", set(), multiple=False)
    qtbot.addWidget(dialog)
    assert dialog.name_edit.selectedText() == "😀report (1)"


def test_validation_and_auto_rename(qtbot, tmp_path: Path) -> None:
    from atbcmder.ui.paste_rename_dialog import PasteRenameDialog
    (tmp_path / "exists.txt").touch()
    dialog = PasteRenameDialog(str(tmp_path / "note.txt"), str(tmp_path), "note (1).txt", set(), multiple=True)
    qtbot.addWidget(dialog)
    dialog.name_edit.setText("../escape")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.name_edit.setText("exists.txt")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.auto_rename.setChecked(True)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_retranslate_preserves_user_input(qtbot, tmp_path: Path, monkeypatch) -> None:
    import atbcmder.ui.paste_rename_dialog as module
    dialog = module.PasteRenameDialog(str(tmp_path / "note.txt"), str(tmp_path), "note (1).txt", set(), multiple=True)
    qtbot.addWidget(dialog)
    dialog.name_edit.setText("my-choice.txt")
    monkeypatch.setattr(module, "tr", lambda text: "translated: " + text)
    dialog.retranslate_ui()
    assert dialog.name_edit.text() == "my-choice.txt"
    assert dialog.auto_rename.text().startswith("translated: ")


def test_clipboard_messages_available_in_all_compiled_locales() -> None:
    from scripts.translations_clipboard import MESSAGES, TRANSLATIONS
    from scripts.mine_translations import parse_po
    locale_dir = REPO_ROOT / "src/atbcmder/locale"
    locales = {path.parent.parent.name for path in locale_dir.glob("*/LC_MESSAGES/atbcmder.po")}
    assert set(TRANSLATIONS) == locales
    for locale in locales:
        po = locale_dir / locale / "LC_MESSAGES/atbcmder.po"
        entries = parse_po(po)
        with po.with_suffix(".mo").open("rb") as handle:
            catalog = gettext.GNUTranslations(handle)
        for message in (*MESSAGES, "New name:", "Copy", "Cancel"):
            translated = catalog.gettext(message)
            assert translated and translated != message, (locale, message)
            assert translated == entries[message].msgstr
            if "%s" in message:
                assert "example.txt" in translated % "example.txt"
