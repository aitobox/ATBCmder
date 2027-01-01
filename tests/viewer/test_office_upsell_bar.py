"""The bar that points from the Office viewer and editor to the full ATBOffice."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from atbcmder.core import office_bridge
from atbcmder.ui.universal_viewer.office_upsell_bar import OfficeUpsellBar

PREVIEW = "Basic Office preview — Get full ATBOffice at office.aitobox.com"
EDIT = "Basic Office editing — Get full ATBOffice at office.aitobox.com"


@pytest.fixture(autouse=True)
def clean_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(OfficeUpsellBar, "_dismissed", set())


@pytest.fixture
def make_bar(qtbot):
    def create(mode="preview", installed: str | None = None, **kwargs) -> OfficeUpsellBar:
        with patch.object(office_bridge, "detect_local_atboffice", return_value=installed):
            bar = OfficeUpsellBar(mode, lambda: "/docs/a.docx", **kwargs)
        qtbot.addWidget(bar)
        return bar
    return create


@pytest.mark.parametrize("mode,text", [("preview", PREVIEW), ("edit", EDIT)])
def test_message_and_link(make_bar, mode: str, text: str) -> None:
    bar = make_bar(mode)
    assert bar.message_label.accessibleName() == text
    with patch.object(QDesktopServices, "openUrl") as open_url:
        bar.website_button.click()
    assert open_url.call_args.args[0].toString() == "https://office.aitobox.com"


def test_open_button_needs_an_installed_atboffice(make_bar) -> None:
    assert make_bar().open_button.isHidden()
    bar = make_bar(installed="/Applications/ATBOffice.app")
    assert not bar.open_button.isHidden()
    with patch.object(office_bridge, "open_in_local_atboffice", return_value=True) as launch:
        bar.open_button.click()
    launch.assert_called_once_with("/docs/a.docx")


def test_failed_launch_is_reported(make_bar) -> None:
    bar = make_bar(installed="/x")
    with patch.object(office_bridge, "open_in_local_atboffice", return_value=False), \
            patch.object(QMessageBox, "warning") as warning:
        bar.open_button.click()
    warning.assert_called_once()


def test_host_can_cancel_the_hand_over(make_bar) -> None:
    bar = make_bar("edit", installed="/x", before_open_external=lambda: False)
    with patch.object(office_bridge, "open_in_local_atboffice") as launch:
        bar.open_button.click()
    launch.assert_not_called()


def test_dismissed_for_the_session_per_mode(make_bar) -> None:
    bar = make_bar()
    bar.close_button.click()
    assert bar.isHidden() and make_bar().isHidden()
    assert not make_bar("edit").isHidden()


def test_narrow_bar_elides_only_the_message(make_bar) -> None:
    bar = make_bar(installed="/x")
    bar.resize(bar.minimumSizeHint().width() + 60, bar.sizeHint().height())
    bar.show()
    assert bar.message_label.text().endswith("…")
    assert bar.close_button.geometry().right() <= bar.width()


def test_retranslate(make_bar) -> None:
    bar = make_bar()
    with patch("atbcmder.ui.universal_viewer.office_upsell_bar.tr", side_effect=lambda s: f"<{s}>"):
        bar.retranslate_ui()
    assert bar.open_button.text() == "<Open in ATBOffice>" and bar.website_button.text() == "<Get ATBOffice>"
    assert bar.message_label.accessibleName() == f"<{PREVIEW}>"


def test_editor_offers_to_save_first(qtbot, tmp_path: Path) -> None:
    pytest.importorskip("atboffice.embed")
    import docx

    from atbcmder.ui.office_editor import OfficeEditorDialog
    path = str(tmp_path / "a.docx")
    docx.Document().save(path)
    with patch.object(office_bridge, "detect_local_atboffice", return_value="/x"):
        editor = OfficeEditorDialog(path)
    qtbot.addWidget(editor)
    buttons = QMessageBox.StandardButton
    with patch.object(editor, "is_dirty", return_value=True), \
            patch.object(office_bridge, "open_in_local_atboffice", return_value=True) as launch:
        with patch.object(QMessageBox, "warning", return_value=buttons.Cancel):
            editor.upsell_bar.open_button.click()
        launch.assert_not_called()
        with patch.object(QMessageBox, "warning", return_value=buttons.Save), \
                patch.object(editor, "save", return_value=True) as save:
            editor.upsell_bar.open_button.click()
        save.assert_called_once()
        launch.assert_called_once_with(path)
    editor.close()
