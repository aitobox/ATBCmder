"""Issue #122: atomic saves, truncation-tolerant encoding detection, safe log pruning."""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QCloseEvent, QColor, QImage
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.config import Config
from atbcmder.core.differ import detect_file_attributes
from atbcmder.utils import atomic_write as atomic_mod
from atbcmder.utils.atomic_write import atomic_write_bytes, atomic_write_text


# --- atomic-write helper ---------------------------------------------------------

def test_atomic_write_replaces_content_and_keeps_mode(tmp_path: Path) -> None:
    target = tmp_path / "script.sh"
    target.write_text("old")
    target.chmod(0o755)
    atomic_write_text(target, "new")
    assert target.read_text() == "new"
    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    assert [p.name for p in tmp_path.iterdir()] == ["script.sh"]


def test_atomic_write_through_symlink_keeps_link(tmp_path: Path) -> None:
    real = tmp_path / "real.txt"
    real.write_text("old")
    link = tmp_path / "link.txt"
    link.symlink_to(real)
    atomic_write_text(link, "new")
    assert link.is_symlink()
    assert real.read_text() == "new"


def test_encode_error_leaves_original_untouched(tmp_path: Path) -> None:
    target = tmp_path / "latin.txt"
    target.write_bytes(b"original")
    with pytest.raises(UnicodeEncodeError):
        atomic_write_text(target, "中文", "latin-1")
    assert target.read_bytes() == b"original"
    assert [p.name for p in tmp_path.iterdir()] == ["latin.txt"]


def test_failed_replace_keeps_original_and_removes_temp(tmp_path: Path) -> None:
    target = tmp_path / "data.bin"
    target.write_bytes(b"original")
    with patch.object(atomic_mod.os, "replace", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            atomic_write_bytes(target, b"new")
    assert target.read_bytes() == b"original"
    assert [p.name for p in tmp_path.iterdir()] == ["data.bin"]


def test_read_only_target_is_not_replaced(tmp_path: Path) -> None:
    target = tmp_path / "locked.txt"
    target.write_text("original")
    target.chmod(0o444)
    try:
        with pytest.raises(PermissionError):
            atomic_write_text(target, "new")
        assert target.read_text() == "original"
        assert [p.name for p in tmp_path.iterdir()] == ["locked.txt"]
    finally:
        target.chmod(0o644)


def test_new_file_gets_default_umask_mode(tmp_path: Path) -> None:
    target = tmp_path / "fresh.txt"
    atomic_write_bytes(target, b"x")
    umask = os.umask(0)
    os.umask(umask)
    assert stat.S_IMODE(target.stat().st_mode) == 0o666 & ~umask


# --- encoding detection -----------------------------------------------------------

def test_utf8_cut_mid_sequence_at_sample_boundary_is_utf8(tmp_path: Path) -> None:
    path = tmp_path / "cjk.txt"
    data = ("中文测试内容" * 1000).encode("utf-8")
    assert len(data) > 8192
    path.write_bytes(data)
    with pytest.raises(UnicodeDecodeError):
        data[:8192].decode("utf-8")  # precondition: the cut really is mid-sequence
    assert detect_file_attributes(str(path))[1] == "utf-8"


def test_truncated_sequence_at_real_eof_is_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "broken.txt"
    path.write_bytes("abc中".encode("utf-8")[:-1])
    assert detect_file_attributes(str(path))[1] != "utf-8"


def test_genuine_gb18030_still_detected(tmp_path: Path) -> None:
    path = tmp_path / "gb.txt"
    path.write_bytes(("中文测试内容" * 2000).encode("gb18030"))
    assert detect_file_attributes(str(path))[1] == "gb18030"


# --- diff viewer save ------------------------------------------------------------

def test_diff_viewer_unencodable_save_keeps_file(qapp, tmp_path: Path) -> None:
    from atbcmder.ui.diff_viewer import DiffViewerDialog

    left = tmp_path / "left.txt"
    right = tmp_path / "right.txt"
    left.write_bytes(b"caf\xe9\n")  # latin-1
    right.write_bytes(b"other\n")
    dlg = DiffViewerDialog(str(left), str(right))
    try:
        dlg._left_encoding = "latin-1"
        dlg._editor_left.setPlainText("中文")
        dlg._editor_left.set_modified(True)
        with patch.object(QMessageBox, "critical") as critical:
            assert dlg._save_file("left") is False
        critical.assert_called_once()
        assert left.read_bytes() == b"caf\xe9\n"
    finally:
        dlg.close()


def test_diff_viewer_save_preserves_utf8_content(qapp, tmp_path: Path) -> None:
    from atbcmder.ui.diff_viewer import DiffViewerDialog

    left = tmp_path / "left.txt"
    right = tmp_path / "right.txt"
    left.write_text("中文测试内容" * 1000, encoding="utf-8")
    right.write_text("x", encoding="utf-8")
    dlg = DiffViewerDialog(str(left), str(right))
    try:
        assert dlg._left_encoding == "utf-8"
        dlg._editor_left.setPlainText("新内容")
        dlg._editor_left.set_modified(True)
        assert dlg._save_file("left") is True
        assert left.read_text(encoding="utf-8") == "新内容"
    finally:
        dlg.close()


# --- file associations -----------------------------------------------------------

def test_file_associations_save_is_atomic(tmp_path: Path) -> None:
    from atbcmder.core import file_associations as fa

    xml_path = tmp_path / "assoc.xml"
    with patch.object(fa, "associations_file_path", return_value=xml_path):
        mgr = fa.AssociationManager()
        mgr.save()
        good = xml_path.read_bytes()
        assert good.startswith(b"<?xml")
        with patch("atbcmder.utils.atomic_write.os.replace", side_effect=OSError("boom")):
            with pytest.raises(OSError):
                mgr.save()
        assert xml_path.read_bytes() == good
        reloaded = fa.AssociationManager()
        assert len(reloaded._associations) == len(mgr._associations)


# --- image editor ----------------------------------------------------------------

@pytest.fixture
def editor(qtbot, tmp_path: Path):
    from atbcmder.ui.image_editor import ImageEditorDialog

    path = tmp_path / "pic.png"
    img = QImage(40, 30, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    for y in range(30):
        for x in range(10):
            img.setPixelColor(x, y, QColor("red"))  # asymmetric, so a flip changes pixels
    assert img.save(str(path))
    dlg = ImageEditorDialog(str(path))
    qtbot.addWidget(dlg)
    QThreadPool.globalInstance().waitForDone(2000)
    qtbot.waitUntil(lambda: not dlg.current_image.isNull(), timeout=2000)
    return dlg, path


def test_image_overwrite_requires_confirmation(editor) -> None:
    dlg, path = editor
    before = path.read_bytes()
    dlg._flip_image(True, False)
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as q:
        assert dlg._save_overwrite() is False
    q.assert_called_once()
    assert path.read_bytes() == before
    assert dlg._is_modified()

    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        assert dlg._save_overwrite() is True
    assert path.read_bytes() != before
    assert not dlg._is_modified()


def test_image_save_error_is_reported_and_state_kept(editor) -> None:
    dlg, path = editor
    before = path.read_bytes()
    dlg._flip_image(True, False)
    undo_depth = dlg._undo_stack.count()
    with patch("atbcmder.utils.atomic_write.os.replace", side_effect=OSError("read-only")), \
         patch.object(QMessageBox, "critical") as critical:
        assert dlg._save_overwrite(confirm=False) is False
    critical.assert_called_once()
    assert path.read_bytes() == before
    assert dlg._undo_stack.count() == undo_depth


def test_image_unsupported_format_reported(editor, tmp_path: Path) -> None:
    dlg, _ = editor
    with patch.object(QMessageBox, "critical") as critical:
        assert dlg._write_image(dlg.current_image, str(tmp_path / "pic.nosuchfmt")) is False
    critical.assert_called_once()
    assert not (tmp_path / "pic.nosuchfmt").exists()


def test_cancelled_close_keeps_i18n_subscription(editor) -> None:
    dlg, _ = editor
    dlg._flip_image(True, False)
    unsub = dlg._unsubscribe_i18n
    assert callable(unsub)
    with patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel):
        event = QCloseEvent()
        dlg.closeEvent(event)
    assert not event.isAccepted()
    assert dlg._unsubscribe_i18n is unsub

    with patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Discard):
        event = QCloseEvent()
        dlg.closeEvent(event)
    assert event.isAccepted()
    assert dlg._unsubscribe_i18n is None


def test_close_save_does_not_ask_overwrite_again(editor) -> None:
    dlg, path = editor
    before = path.read_bytes()
    dlg._flip_image(True, False)
    with patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Save), \
         patch.object(QMessageBox, "question") as question:
        event = QCloseEvent()
        dlg.closeEvent(event)
    question.assert_not_called()
    assert event.isAccepted()
    assert path.read_bytes() != before


# --- date-log pruning ------------------------------------------------------------

@pytest.fixture
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Config]:
    import atbcmder.core.config as config_module

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    Config._instance = None
    yield Config()
    Config._instance = None


def test_date_log_pruning_spares_unrelated_files(isolated_config: Config, tmp_path: Path) -> None:
    from atbcmder.core.operation_log import write_log

    logs = tmp_path / "logs"
    logs.mkdir()
    for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
        (logs / f"atbcmder_{day}.log").write_text("old")
    unrelated = [logs / "notes_2025-12-31.log", logs / "photos_2020-01-01.log",
                 logs / "xatbcmder_2020-01-01.log"]
    for item in unrelated:
        item.write_text("user data")

    cfg = isolated_config
    cfg.set("log", "enabled", True)
    cfg.set("log", "filename", str(logs / "atbcmder.log"))
    cfg.set("log", "include_date", True)
    cfg.set("log", "file_count", 2)
    assert write_log("hello", now=datetime(2026, 1, 4, 9, 0, 0))

    remaining = sorted(p.name for p in logs.iterdir())
    assert all(item.exists() for item in unrelated)
    assert "atbcmder_2026-01-04.log" in remaining
    assert "atbcmder_2026-01-03.log" in remaining
    assert "atbcmder_2026-01-02.log" not in remaining
    assert "atbcmder_2026-01-01.log" not in remaining
