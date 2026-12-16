"""Linux update dialog: notify-only installs versus signed self-update (AppImage, tarball)."""

from __future__ import annotations

import sys
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.upgrade_manager import VersionInfo
from atbcmder.ui import upgrade_dialog

APPIMAGE = "ATBCmder-99.0.0-x86_64.AppImage"
CHECK_URL = "https://storage.example.com/@s/abc/ATBCmder"


def _info(sig: bool = True) -> VersionInfo:
    return VersionInfo(
        version="99.0.0",
        download_url="https://cdn.example.com/" + APPIMAGE,
        filename=APPIMAGE,
        sha256_url="https://cdn.example.com/" + APPIMAGE + ".sha256",
        sig_url="https://cdn.example.com/" + APPIMAGE + ".sig" if sig else None,
    )


@pytest.fixture
def linux(monkeypatch):
    """Run the dialogs in Linux mode with a chosen install source and self-update verdict."""
    state = {"source": "appimage", "auto": True}
    monkeypatch.setattr(upgrade_dialog, "IS_LINUX", True)
    monkeypatch.setattr(upgrade_dialog, "detect_linux_install_source", lambda: state["source"])
    monkeypatch.setattr(upgrade_dialog, "can_auto_install_linux",
                        lambda info, source: state["auto"] and bool(info.sig_url))
    monkeypatch.setattr(upgrade_dialog, "get_current_version", lambda: "1.0.0")
    monkeypatch.setattr(upgrade_dialog.Config, "get", lambda self, *a, **kw: CHECK_URL)
    return state


def _check_dialog(qapp, info: VersionInfo):
    with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
        dlg = upgrade_dialog.CheckUpdateDialog()
    dlg.on_result(info)
    return dlg


@pytest.mark.parametrize(("source", "auto", "sig", "hint"), [
    ("deb", False, True, "package manager"),
    ("rpm", False, True, "package manager"),
    ("aur", False, True, "yay -Syu atbcmder-bin"),
    ("unknown", False, True, "not available"),
    ("appimage", False, True, "not available"),  # read-only location
    ("tarball", True, False, "not available"),  # release without a signature
])
def test_notify_only_offers_download_page(qapp, linux, source, auto, sig, hint):
    linux.update(source=source, auto=auto)
    dlg = _check_dialog(qapp, _info(sig=sig))
    assert dlg.action_btn.isHidden()
    assert not dlg.download_page_btn.isHidden()
    assert dlg.download_page_btn.text() == "Open Download Page"
    text = dlg.status_label.text()
    assert "99.0.0" in text and hint in text
    if source == "aur":
        assert "paru -Syu atbcmder-bin" in text
    with patch("atbcmder.ui.upgrade_dialog.QDesktopServices.openUrl") as open_url:
        dlg.download_page_btn.click()
    open_url.assert_called_once()
    assert open_url.call_args.args[0].toString() == CHECK_URL
    dlg.close()


@pytest.mark.parametrize("source", ["appimage", "tarball"])
def test_self_update_offers_download_and_update(qapp, linux, source):
    linux.update(source=source, auto=True)
    dlg = _check_dialog(qapp, _info())
    assert not dlg.action_btn.isHidden()
    assert dlg.action_btn.text() == "Download and Update"
    assert dlg.download_page_btn.isHidden()
    dlg.close()


def test_fetch_uses_detected_install_source(qapp, linux):
    linux.update(source="rpm")
    with patch("atbcmder.ui.upgrade_dialog.FetchWorker") as fetch:
        dlg = upgrade_dialog.CheckUpdateDialog()
        dlg.start_check()
    fetch.assert_called_once_with(CHECK_URL, install_source="rpm")
    dlg.close()


def test_download_passes_signature_and_install_verifies(qapp, linux, tmp_path, monkeypatch):
    monkeypatch.setattr(upgrade_dialog.Config, "get", lambda self, *a, **kw: str(tmp_path))
    with patch("atbcmder.ui.upgrade_dialog.DownloadWorker") as download, \
            patch("atbcmder.ui.upgrade_dialog.InstallWorker") as install:
        dlg = upgrade_dialog.DownloadProgressDialog(_info(), install_source="appimage")
        dlg._start_download_worker()
        dest = str(tmp_path / APPIMAGE)
        download.assert_called_once_with(
            _info().download_url, dest, _info().sha256_url, _info().sig_url, install_source="appimage"
        )
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes)
        dlg.on_finished(dest)
        install.assert_called_once_with(dest, install_source="appimage", expected_filename=APPIMAGE)
        install.return_value.verification_failed.connect.assert_called_once_with(dlg.on_verification_failed)
        install.return_value.start.assert_called_once()
        with patch.object(QMessageBox, "information") as info_box:
            dlg.on_installed(True)
        assert "restart" in info_box.call_args.args[2].lower()
        dlg.close()


def test_github_manifest_passes_inline_sha256_and_fallback_and_release_url(qapp, linux, tmp_path, monkeypatch):
    expected_sha = "a" * 64
    rel_url = "https://github.com/aitobox/ATBCmder/releases/tag/99.0.0"
    gh_info = VersionInfo(
        version="99.0.0",
        download_url="https://github.com/aitobox/ATBCmder/releases/download/99.0.0/" + APPIMAGE,
        filename=APPIMAGE,
        sha256_url=None,
        sig_url=None,
        expected_sha256=expected_sha,
        release_url=rel_url,
        source="github",
    )
    cfg_values = {
        ("upgrade", "download_dir"): str(tmp_path),
        ("upgrade", "fallback_url"): "https://storage.aitobox.com/@s/bNAshV6G/ATBCmder",
    }
    monkeypatch.setattr(
        upgrade_dialog.Config,
        "get",
        lambda self, *a, **kw: cfg_values.get(a[:2], kw.get("default", "")),
    )
    with patch("atbcmder.ui.upgrade_dialog.DownloadWorker") as download, \
            patch("atbcmder.ui.upgrade_dialog.InstallWorker") as install:
        dlg = upgrade_dialog.DownloadProgressDialog(gh_info, install_source="appimage")
        dlg._start_download_worker()
        dest = str(tmp_path / APPIMAGE)
        download.assert_called_once_with(
            gh_info.download_url,
            dest,
            None,
            None,
            expected_sha256=expected_sha,
            fallback_check_url="https://storage.aitobox.com/@s/bNAshV6G/ATBCmder",
            version="99.0.0",
            install_source="appimage",
        )
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes)
        dlg.on_finished(dest)
        install.assert_called_once_with(
            dest, install_source="appimage", expected_filename=APPIMAGE, expected_sha256=expected_sha
        )
        dlg.close()

    linux.update(source="deb", auto=False)
    check_dlg = _check_dialog(qapp, gh_info)
    with patch("atbcmder.ui.upgrade_dialog.QDesktopServices.openUrl") as open_url:
        check_dlg.download_page_btn.click()
    open_url.assert_called_once()
    assert open_url.call_args.args[0].toString() == rel_url
    check_dlg.close()


def test_download_rejects_non_linux_artifact_name(qapp, linux, monkeypatch):
    info = VersionInfo("99.0.0", "https://cdn.example.com/x", "../ATBCmder-99.0.0.sh")
    errors = []
    with patch("atbcmder.ui.upgrade_dialog.DownloadWorker") as download:
        dlg = upgrade_dialog.DownloadProgressDialog(info, install_source="tarball")
        monkeypatch.setattr(dlg, "on_error", errors.append)
        dlg._start_download_worker()
    download.assert_not_called()
    assert errors
    dlg.close()


@pytest.mark.parametrize("open_page", [True, False])
def test_verification_failure_warns_and_offers_download_page(qapp, linux, tmp_path, open_page):
    download = tmp_path / APPIMAGE
    download.write_bytes(b"tampered")
    (tmp_path / (APPIMAGE + ".sig")).write_bytes(b"sig")
    with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
        dlg = upgrade_dialog.DownloadProgressDialog(_info(), install_source="appimage")
    dlg.dest_path = str(download)
    dlg._installing = True
    shown = {}

    def fake_exec(box):
        shown["title"] = box.windowTitle()
        shown["text"] = box.text()
        page = next(b for b in box.buttons() if b.text() == "Open Download Page")
        shown["clicked"] = page if open_page else box.button(QMessageBox.StandardButton.Close)
        return 0

    with patch.object(QMessageBox, "exec", fake_exec), \
            patch.object(QMessageBox, "clickedButton", lambda box: shown["clicked"]), \
            patch("atbcmder.ui.upgrade_dialog.QDesktopServices.openUrl") as open_url:
        dlg.on_verification_failed("The update's signature could not be verified.")
    # Qt ignores a message box's window title on macOS, where these tests also run.
    assert shown["title"] == ("" if sys.platform == "darwin" else "Update Not Verified")
    assert "tampered" in shown["text"]
    assert open_url.called is open_page
    assert not download.exists() and not (tmp_path / (APPIMAGE + ".sig")).exists()
    assert not dlg._installing
    dlg.close()
