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
    assert "wildcards & substrings" in dlg.pattern_input.placeholderText()

    # Toggle regex checkbox
    dlg.regex_cb.setChecked(True)
    assert dlg.regex_cb.isChecked()
    assert "regular expression" in dlg.pattern_input.placeholderText()

    # Toggle back
    dlg.regex_cb.setChecked(False)
    assert "wildcards & substrings" in dlg.pattern_input.placeholderText()


def test_search_dlg_retranslate_ui(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    dlg.retranslate_ui()
    assert dlg.regex_cb.text() == tr("Regular Expression")


def test_search_dlg_invalid_regex_status_message(qtbot, tmp_path):
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    dlg.regex_cb.setChecked(True)
    dlg.pattern_input.setText("[unclosed_bracket")

    from atbcmder.core.search_backends import DeepScanWorker
    dlg._start_search(DeepScanWorker)

    assert "Invalid regular expression" in dlg.status_label.text()
    assert dlg.worker is None or not dlg.worker.isRunning()
