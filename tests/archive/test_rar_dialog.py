"""RAR in the Pack/Extract dialog, its workers, and the Packer preferences page."""

import shutil
import stat

import pytest

pytest.importorskip("rarfile")

from atbcmder.core import archive_drivers as ad  # noqa: E402
from atbcmder.ui import archive_dlg  # noqa: E402
from atbcmder.ui.archive_dlg import ArchiveDialog, ExtractWorker, PackWorker  # noqa: E402
from tests._paths import FIXTURES_DIR  # noqa: E402

RAR = FIXTURES_DIR / "rar"


@pytest.fixture(autouse=True)
def _no_external_tools(monkeypatch):
    monkeypatch.setattr(ad, "_rar_tools_state", {"tool": False})
    monkeypatch.setattr(ad, "_sandboxed", lambda: False)


def _pack_dialog(qtbot, monkeypatch, tmp_path, supported: bool) -> ArchiveDialog:
    monkeypatch.setattr(archive_dlg, "is_rar_pack_supported", lambda: supported)
    dlg = ArchiveDialog([str(tmp_path / "docs")], str(tmp_path))
    qtbot.addWidget(dlg)
    return dlg


def _rar_item(dlg: ArchiveDialog):
    return dlg.format_combo.model().item(dlg.format_combo.findText("RAR"))


def test_rar_format_disabled_with_guidance_when_rar_missing(qtbot, monkeypatch, tmp_path):
    dlg = _pack_dialog(qtbot, monkeypatch, tmp_path, supported=False)
    item = _rar_item(dlg)
    assert item is not None and not item.isEnabled()
    assert "brew install rar" in item.toolTip()


def test_rar_format_explains_sandbox(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    dlg = _pack_dialog(qtbot, monkeypatch, tmp_path, supported=False)
    assert "App Store" in _rar_item(dlg).toolTip()


def test_selecting_rar_switches_extension_and_enables_password(qtbot, monkeypatch, tmp_path):
    dlg = _pack_dialog(qtbot, monkeypatch, tmp_path, supported=True)
    assert _rar_item(dlg).isEnabled()
    dlg.format_combo.setCurrentText("TAR")
    assert not dlg.password_input.isEnabled()
    dlg.format_combo.setCurrentText("RAR")
    assert dlg.archive_input.text().endswith("docs.rar")
    assert dlg.password_input.isEnabled()
    dlg.format_combo.setCurrentText("ZIP")
    assert dlg.archive_input.text().endswith("docs.zip")


def test_default_rar_format_falls_back_to_zip_when_unavailable(qtbot, monkeypatch, tmp_path):
    from atbcmder.core.config import Config
    cfg = Config()
    old = cfg.get("packer", "default_format", default="zip")
    cfg.set("packer", "default_format", "rar")
    try:
        dlg = _pack_dialog(qtbot, monkeypatch, tmp_path, supported=False)
        assert dlg.format_combo.currentText() == "ZIP"
        assert dlg.archive_input.text().endswith(".zip")
    finally:
        cfg.set("packer", "default_format", old)


def test_extract_worker_unpacks_rar_with_auto_rename(qtbot, tmp_path):
    archive = tmp_path / "set.rar"
    shutil.copy(RAR / "rar5-subdirs.rar", archive)
    dest = tmp_path / "out"
    (dest / "sub" / "dir1").mkdir(parents=True)
    (dest / "sub" / "dir1" / "file1.txt").write_text("mine")
    worker = ExtractWorker(str(archive), str(dest))
    worker.conflict_detected.connect(lambda _name: worker.resolve_conflict(5))
    results = []
    worker.finished_extract.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    assert results and results[0][0], results
    assert (dest / "sub" / "dir1" / "file1.txt").read_text() == "mine"
    assert (dest / "sub" / "dir1" / "file1_1.txt").stat().st_size == 6
    assert (dest / "sub" / "üȵĩöḋè" / "file.txt").exists()


def test_extract_worker_reports_missing_password(qtbot, tmp_path):
    worker = ExtractWorker(str(RAR / "rar5-hpsw.rar"), str(tmp_path / "out"))
    results = []
    worker.finished_extract.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    assert results and not results[0][0]
    assert "password" in results[0][1].lower()


def test_pack_worker_wires_cancellation_into_rar(qtbot, monkeypatch, tmp_path):
    script = tmp_path / "bin" / "rar"
    script.parent.mkdir()
    # Create the archive named after "--" so the worker sees a finished file.
    script.write_text('#!/bin/sh\nwhile [ "$1" != "--" ]; do shift; done\ntouch "$2"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(ad, "find_rar_executable", lambda configured_path=None: str(script))
    seen = []
    real_init = ad.RarDriver.__init__

    def spy_init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        seen.append(self)

    monkeypatch.setattr(ad.RarDriver, "__init__", spy_init)
    src = tmp_path / "note.txt"
    src.write_text("hello")
    out = tmp_path / "note.rar"
    worker = PackWorker([str(src)], str(out))
    results = []
    worker.finished_pack.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    assert results and results[0][0], results
    assert out.exists()
    assert seen and seen[0].cancel_check is not None and seen[0].cancel_check() is False


def test_packer_page_saves_rar_path(qtbot, tmp_path):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_packer import PackerPage
    cfg = Config()
    old = cfg.get("packer", "rar_path", default="rar")
    page = PackerPage()
    qtbot.addWidget(page)
    assert page._rar_group.isEnabled()
    fake = tmp_path / "rar"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    try:
        page._rar_edit.setText(str(fake))
        assert str(fake) in page._rar_status.text()
        page.save_settings()
        assert cfg.get("packer", "rar_path") == str(fake)
        page._rar_edit.setText("")
        page.save_settings()
        assert cfg.get("packer", "rar_path") == "rar"
    finally:
        cfg.set("packer", "rar_path", old)


def test_packer_page_disables_rar_in_sandbox(qtbot, monkeypatch):
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    from atbcmder.ui.options.page_packer import PackerPage
    page = PackerPage()
    qtbot.addWidget(page)
    assert not page._rar_group.isEnabled()
    assert page._rar_group.toolTip()
    assert "App Store" in page._rar_status.text()


def test_rar_is_a_known_archive_everywhere():
    from atbcmder.core.config import _DEFAULTS  # noqa: PLC2701 - default table under test
    from atbcmder.core.semantic_filter import _EXTENSIONS
    from atbcmder.ui.options.page_packer import ARCHIVE_FORMATS
    assert _DEFAULTS["packer"]["rar_path"] == "rar"
    assert "rar" in _EXTENSIONS
    assert "rar" in ARCHIVE_FORMATS
