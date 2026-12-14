"""Regression tests for issue #234: smaller robustness items from the audit."""
from __future__ import annotations

import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QThreadPool
from PySide6.QtGui import QColor, QImage


# --- SMB temp-dir cleanup -------------------------------------------------

def _mounter(tmp_path: Path, mount_dir: Path):
    from atbcmder.vfs.base_network import VFSURL
    from atbcmder.vfs.samba_mounter import SambaMounter

    m = SambaMounter(VFSURL("smb", "u", "p", "server", 0, "/share"), base_mount_dir=str(tmp_path))
    m.local_mount_path = str(mount_dir)
    m._is_external_mount = False
    return m


def test_smb_cleanup_never_deletes_contents(tmp_path, monkeypatch):
    """An unreachable share looks unmounted; its files must survive cleanup."""
    mount_dir = tmp_path / "smb_x"
    mount_dir.mkdir()
    (mount_dir / "remote_file.txt").write_text("precious")
    monkeypatch.setattr("os.path.ismount", lambda p: False)
    m = _mounter(tmp_path, mount_dir)
    m._cleanup_temp_dir()
    assert (mount_dir / "remote_file.txt").read_text() == "precious"
    assert m.local_mount_path is None


def test_smb_cleanup_removes_empty_mount_dir(tmp_path, monkeypatch):
    mount_dir = tmp_path / "smb_y"
    mount_dir.mkdir()
    monkeypatch.setattr("os.path.ismount", lambda p: False)
    m = _mounter(tmp_path, mount_dir)
    m._cleanup_temp_dir()
    assert not mount_dir.exists()


# --- Plaintext API keys ---------------------------------------------------

@pytest.fixture
def llm_dir(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", cfg_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_dir / "atbcmder.xml")
    return cfg_dir


def test_llm_save_reports_plaintext_when_keyring_fails(llm_dir, monkeypatch):
    from atbcmder.core import llm_config

    monkeypatch.setattr(llm_config, "_store_secrets", lambda secrets: False)
    llm_config.LlmConfig._reset_instance()
    cfg = llm_config.LlmConfig()
    key = llm_config.SECRET_KEYS[0]
    cfg.set(key, "sk-secret")
    cfg.save()
    assert cfg.keys_stored_in_plaintext is True
    assert "sk-secret" in (llm_dir / "atbllm.xml").read_text()


def test_llm_save_with_keyring_is_not_plaintext(llm_dir):
    from atbcmder.core import llm_config

    cfg = llm_config.LlmConfig()
    cfg.set(llm_config.SECRET_KEYS[0], "sk-secret")
    cfg.save()
    assert cfg.keys_stored_in_plaintext is False
    assert "sk-secret" not in (llm_dir / "atbllm.xml").read_text()


def _write_plaintext_llm(llm_dir: Path) -> str:
    from atbcmder.core.llm_config import SECRET_KEYS

    key = SECRET_KEYS[0]
    (llm_dir / "atbllm.xml").write_text(
        f"<CONFIG><provider>gemini</provider><{key}>sk-secret</{key}></CONFIG>", encoding="utf-8"
    )
    return key


def test_export_redacts_plaintext_api_keys(llm_dir, tmp_path):
    from atbcmder.core.config import Config

    _write_plaintext_llm(llm_dir)
    zip_path = tmp_path / "backup.zip"
    Config().export_all_to_zip(zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        content = zf.read("atbllm.xml").decode("utf-8")
    assert "sk-secret" not in content
    assert "gemini" in content  # the rest of the LLM settings are kept


def test_export_keeps_api_keys_when_credentials_included(llm_dir, tmp_path, monkeypatch):
    from atbcmder.core import credential_backup
    from atbcmder.core.config import Config

    monkeypatch.setattr(credential_backup, "export_credentials", lambda *a, **k: {"encrypted": False})
    _write_plaintext_llm(llm_dir)
    zip_path = tmp_path / "backup.zip"
    Config().export_all_to_zip(zip_path, include_credentials=True, allow_plaintext_credentials=True)
    with zipfile.ZipFile(zip_path) as zf:
        assert "sk-secret" in zf.read("atbllm.xml").decode("utf-8")


def test_export_skips_unparseable_llm_xml(llm_dir, tmp_path):
    from atbcmder.core.config import Config

    (llm_dir / "atbllm.xml").write_text("<CONFIG><gemini_api_key>sk-secret", encoding="utf-8")
    zip_path = tmp_path / "backup.zip"
    Config().export_all_to_zip(zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        assert "atbllm.xml" not in zf.namelist()


def test_semantic_filter_page_warns_once_about_plaintext(qtbot, monkeypatch):
    from atbcmder.ui.options import page_semantic_filter as page_mod

    shown: list[str] = []
    monkeypatch.setattr(page_mod.QMessageBox, "warning", lambda *a, **k: shown.append(a[1]))

    class _Cfg:
        keys_stored_in_plaintext = True

    page = page_mod.SemanticFilterPage()
    qtbot.addWidget(page)
    page._warn_if_keys_unencrypted(_Cfg())  # type: ignore[arg-type]
    page._warn_if_keys_unencrypted(_Cfg())  # type: ignore[arg-type]
    assert len(shown) == 1


# --- Licence fallback -----------------------------------------------------

def test_frozen_build_without_dylib_is_not_an_active_trial(monkeypatch):
    from atbcmder.core.license_service import LicenseService, LicenseState

    monkeypatch.setattr(sys, "platform", "darwin")  # Linux is always the free edition

    monkeypatch.delenv("ATB_LICENSE_MOCK", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    assert service.check() == LicenseState.UNKNOWN
    assert service.days_remaining() == 0


def test_dev_run_without_dylib_keeps_trial(monkeypatch):
    from atbcmder.core.license_service import LicenseService, LicenseState

    monkeypatch.setattr(sys, "platform", "darwin")  # Linux is always the free edition

    monkeypatch.delenv("ATB_LICENSE_MOCK", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    service = LicenseService(dylib_path="/non/existent/path.dylib")
    assert service.check() == LicenseState.TRIAL_ACTIVE


# --- CSV encoding sniff ---------------------------------------------------

_UTF8 = ("utf-8", "utf-8-sig")


def test_sniff_tolerates_truncated_utf8_sequence():
    from atbcmder.ui.universal_viewer.spreadsheet_panel import sniff_encoding

    sample = ("名称,值\n" * 10).encode("utf-8") + "中".encode("utf-8")[:2]
    assert sniff_encoding(sample, truncated=True) in _UTF8


def test_sniff_rejects_truncated_sequence_at_real_end_of_file():
    from atbcmder.ui.universal_viewer.spreadsheet_panel import sniff_encoding

    sample = "a,b\n".encode("utf-8") + "中".encode("utf-8")[:2]
    assert sniff_encoding(sample, truncated=False) not in _UTF8


def test_csv_load_cut_mid_character_is_utf8(qtbot, tmp_path, monkeypatch):
    from atbcmder.ui.universal_viewer import spreadsheet_panel as sp

    row = "名称,数值,备注\n"
    data = row.encode("utf-8")
    # Make the 16 KB boundary split a 3-byte character.
    repeat = sp._SNIFF_BYTES // len(data) + 2
    blob = data * repeat
    offset = sp._SNIFF_BYTES
    while (blob[offset] & 0xC0) != 0x80:
        blob = b"x" + blob
    path = tmp_path / "cut.csv"
    path.write_bytes(blob)
    seen: list[str] = []
    real_open = open

    def spy_open(file, mode="r", *args, **kwargs):
        if "b" not in mode and str(file) == str(path):
            seen.append(kwargs.get("encoding") or (args[1] if len(args) > 1 else ""))
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", spy_open)
    panel = sp.SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel._load_csv(str(path))
    assert seen and seen[0] in _UTF8


# --- JPEG metadata --------------------------------------------------------

def _jpeg_bytes(color: str = "red", quality: int = 90) -> bytes:
    img = QImage(16, 16, QImage.Format.Format_RGB32)
    img.fill(QColor(color))
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, "JPG", quality)
    buf.close()
    return bytes(data)


def _exif_segment(orientation: int) -> bytes:
    # Little-endian TIFF, IFD0 with one Orientation (SHORT) entry.
    tiff = b"II" + struct.pack("<HI", 42, 8) + struct.pack("<H", 1)
    tiff += struct.pack("<HHIHH", 0x0112, 3, 1, orientation, 0) + struct.pack("<I", 0)
    payload = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


def _icc_segment() -> bytes:
    payload = b"ICC_PROFILE\x00\x01\x01" + b"fake-profile"
    return b"\xff\xe2" + struct.pack(">H", len(payload) + 2) + payload


def _with_metadata(jpeg: bytes, orientation: int = 6) -> bytes:
    return jpeg[:2] + _exif_segment(orientation) + _icc_segment() + jpeg[2:]


def test_transplant_copies_exif_and_icc_and_resets_orientation():
    from atbcmder.core.jpeg_metadata import transplant_metadata

    original = _with_metadata(_jpeg_bytes("red"))
    out = transplant_metadata(original, _jpeg_bytes("blue"))
    assert _exif_segment(1) in out
    assert _icc_segment() in out
    assert QImage.fromData(out).isNull() is False


def test_transplant_is_noop_without_metadata_or_on_garbage():
    from atbcmder.core.jpeg_metadata import transplant_metadata

    encoded = _jpeg_bytes("blue")
    assert transplant_metadata(_jpeg_bytes("red"), encoded) == encoded
    assert transplant_metadata(b"not a jpeg", encoded) == encoded
    assert transplant_metadata(_with_metadata(_jpeg_bytes()), b"garbage") == b"garbage"


def test_image_editor_overwrite_keeps_exif_and_high_quality(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog

    path = tmp_path / "photo.jpg"
    path.write_bytes(_with_metadata(_jpeg_bytes("red")))
    dialog = ImageEditorDialog(str(path))
    qtbot.addWidget(dialog)
    QThreadPool.globalInstance().waitForDone(2000)
    img = QImage(64, 64, QImage.Format.Format_RGB32)
    img.fill(QColor("green"))
    assert dialog._write_image(img, str(path)) is True
    saved = path.read_bytes()
    assert _exif_segment(1) in saved
    # Quality 95 output is larger than Qt's default quality 75 for the same image.
    default_q = QByteArray()
    buf = QBuffer(default_q)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG")
    buf.close()
    assert len(saved) - len(_exif_segment(1)) - len(_icc_segment()) > len(bytes(default_q))


# --- textutil off the GUI thread ------------------------------------------

def test_run_textutil_times_out(monkeypatch):
    from atbcmder.ui.universal_viewer import document_panel as dp

    calls: list[dict] = []

    def fake_run(cmd, **kwargs):
        calls.append(kwargs)
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))

    monkeypatch.setattr(dp.subprocess, "run", fake_run)
    assert dp._run_textutil("/tmp/x.doc") is None
    assert calls[0]["timeout"] == dp.TEXTUTIL_TIMEOUT_SECONDS


def test_textutil_result_for_stale_load_is_ignored(qtbot, tmp_path):
    from atbcmder.ui.universal_viewer.document_panel import DocumentPanel

    panel = DocumentPanel()
    qtbot.addWidget(panel)
    panel.filepath = str(tmp_path / "b.rtf")
    panel._textutil_generation = 5
    panel.browser.setPlainText("current")
    panel._on_textutil_finished(4, str(tmp_path / "a.rtf"), ".rtf", "<body><p>stale</p></body>")
    assert panel.browser.toPlainText() == "current"
    panel._on_textutil_finished(5, panel.filepath, ".rtf", "<body><p>fresh text</p></body>")
    assert "fresh text" in panel.browser.toPlainText()


@pytest.mark.skipif(sys.platform != "darwin", reason="textutil is macOS-only")
def test_legacy_doc_load_does_not_block(qtbot, tmp_path, monkeypatch):
    from atbcmder.ui.universal_viewer import document_panel as dp

    monkeypatch.setattr(dp, "_run_textutil", lambda path, timeout=0: "<body><p>converted</p></body>")
    path = tmp_path / "doc.rtf"
    path.write_text("{\\rtf1 hello}")
    panel = dp.DocumentPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    qtbot.waitUntil(lambda: "converted" in panel.browser.toPlainText(), timeout=3000)


def test_textutil_failure_falls_back_to_text_preview(qtbot, tmp_path):
    from atbcmder.ui.universal_viewer.document_panel import DocumentPanel

    path = tmp_path / "doc.rtf"
    path.write_bytes(b"plain readable words here")
    panel = DocumentPanel()
    qtbot.addWidget(panel)
    panel.filepath = str(path)
    panel._on_textutil_finished(panel._textutil_generation, str(path), ".rtf", None)
    assert "readable" in panel.browser.toPlainText()
