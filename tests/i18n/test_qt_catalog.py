"""Qt's own texts follow the catalog, without running Python code in Qt's threads."""
from __future__ import annotations

import gettext
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QLibraryInfo, QTranslator

from atbcmder.core import i18n
from atbcmder.core.qt_catalog import build_message_data, qt_messages
from tests._paths import REPO_ROOT


@pytest.fixture
def no_qm_files(qapp, monkeypatch):
    monkeypatch.setattr(QLibraryInfo, "path", staticmethod(lambda *_args: "/nonexistent"))
    previous = i18n.current_language()
    yield
    i18n.set_language(previous)


def test_message_data_answers_in_every_context(qapp) -> None:
    data = build_message_data([("Undo", "Rückgängig"), ("&Yes", "&Ja"), ("Emoji", "😀"), ("Äh", "x")])
    translator = QTranslator()
    assert translator.load(data)
    assert translator.translate("QLineEdit", "Undo") == "Rückgängig"
    assert translator.translate("Other", "&Yes", "a comment") == "&Ja"
    assert translator.translate("", "Emoji") == "😀"
    assert not translator.translate("", "Redo")


def test_only_short_translated_entries_are_passed_on() -> None:
    translation = gettext.NullTranslations()
    translation._catalog = {  # type: ignore[attr-defined]
        "": "header", "Undo": "U2", "Same": "Same", "ctx\x04Undo": "no", "x" * 41: "long", ("a", 1): "plural"}
    data = qt_messages(translation, right_to_left=True)
    translator = QTranslator()
    assert translator.load(data)
    assert translator.translate("", "&Undo") == "U2"
    assert translator.translate("", "QT_LAYOUT_DIRECTION") == "RTL"
    assert b"Same" not in data and b"x" * 41 not in data and b"header" not in data


def test_switching_languages_and_back(no_qm_files) -> None:
    i18n.set_language("de")
    assert QCoreApplication.translate("QPlatformTheme", "&Cancel") == "Abbrechen"
    i18n.set_language("fr")
    assert QCoreApplication.translate("QPlatformTheme", "Cancel") == "Annuler"
    i18n.set_language("en")
    assert QCoreApplication.translate("QPlatformTheme", "Cancel") == "Cancel"


def test_all_mnemonic_texts_stay_translated(no_qm_files) -> None:
    i18n.set_language("zh_CN")
    for _name, source, variants in i18n._STANDARD_BUTTON_MAP:
        for variant in variants:
            expected = i18n.tr(variant.replace("&", ""))
            shown = QCoreApplication.translate("QDialogButtonBox", variant)
            assert i18n._strip_accel_text(shown) == expected, (source, variant)


def test_building_the_data_is_quick(no_qm_files) -> None:
    i18n.set_language("de")
    start = time.perf_counter()
    qt_messages(i18n._translation, right_to_left=False)
    assert time.perf_counter() - start < 0.5


_CONCURRENT_READERS = """
import os, sys, threading
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import QApplication
from atbcmder.core import i18n
app = QApplication([])
i18n.set_language("de")
QImageReader(sys.argv[1]).imageCount()
sys.setswitchinterval(1e-5)
def read():
    for _ in range(400):
        QImageReader(sys.argv[1]).imageCount()
threads = [threading.Thread(target=read) for _ in range(4)]
for thread in threads: thread.start()
for thread in threads: thread.join()
print("finished", flush=True)
os._exit(0)
"""


def test_image_readers_in_several_threads_do_not_block_each_other(tmp_path: Path) -> None:
    """Qt's TGA plugin translates an error text while it holds the lock of all image plugins."""
    picture = tmp_path / "noise.zzz"
    picture.write_bytes(os.urandom(5000))
    result = subprocess.run(
        [sys.executable, "-c", _CONCURRENT_READERS, str(picture)], capture_output=True, text=True, timeout=60,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(REPO_ROOT / "src")}, check=False)
    assert "finished" in result.stdout, result.stderr
