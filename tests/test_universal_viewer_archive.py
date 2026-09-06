"""Unit tests for ArchiveInspectorPanel in Universal Viewer."""
from __future__ import annotations

import io
import os
import tarfile
import zipfile
import py7zr
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.archive_panel import ArchiveInspectorPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_archive_panel_zip(tmp_path, qapp: QApplication):
    zip_path = str(tmp_path / "test.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("folder/hello.txt", "Hello World " * 100)
        zf.writestr("data.csv", "a,b,c\n1,2,3\n")

    panel = ArchiveInspectorPanel()
    panel.load(zip_path)
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    assert panel.format_badge.text() == "ZIP"
    assert panel.tree.topLevelItemCount() == 2

    # Verify summary stats
    stats_text = panel.summary_stats_label.text()
    assert "2 files" in stats_text
    assert "Total:" in stats_text
    assert "Saved" in stats_text

    # Test filtering
    panel.filter_edit.setText("csv")
    item0 = panel.tree.topLevelItem(0)
    item1 = panel.tree.topLevelItem(1)
    visible_count = sum(1 for item in (item0, item1) if not item.isHidden())
    assert visible_count == 1
    panel.filter_edit.setText("")

    panel.cleanup()
    panel.deleteLater()


def test_archive_panel_tar(tmp_path, qapp: QApplication):
    tar_path = str(tmp_path / "test.tar.gz")
    with tarfile.open(tar_path, "w:gz") as tf:
        data = b"Archive content " * 50
        ti = tarfile.TarInfo(name="doc.txt")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))

    panel = ArchiveInspectorPanel()
    panel.load(tar_path)
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 1
    panel.cleanup()
    panel.deleteLater()


def test_archive_panel_7z(tmp_path, qapp: QApplication):
    sz_path = str(tmp_path / "test.7z")
    with py7zr.SevenZipFile(sz_path, "w") as sz:
        sz.writestr("embedded.py", "print('hello 7z')")

    panel = ArchiveInspectorPanel()
    panel.load(sz_path)
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()
    assert panel.format_badge.text() == "7Z"
    assert panel.tree.topLevelItemCount() == 1
    panel.cleanup()
    panel.deleteLater()


def test_archive_corrupt(tmp_path, qapp: QApplication):
    corrupt_zip = tmp_path / "corrupt.zip"
    corrupt_zip.write_bytes(b"NOT A REAL ZIP ARCHIVE")

    panel = ArchiveInspectorPanel()
    panel.load(str(corrupt_zip))
    assert not panel.error_banner.isHidden()
    panel.cleanup()
    panel.deleteLater()


def test_dialog_routes_archive(tmp_path, qapp: QApplication):
    zip_path = str(tmp_path / "app.whl")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("test.py", "x = 1")

    dlg = UniversalViewerDialog(zip_path)
    assert isinstance(dlg.stack.currentWidget(), ArchiveInspectorPanel)
    dlg.close()
    dlg.deleteLater()


def test_archive_panel_standalone_gzip(tmp_path, qapp: QApplication):
    import gzip

    gz_path = str(tmp_path / "access.log.gz")
    with gzip.open(gz_path, "wb") as gz:
        gz.write(b"127.0.0.1 - - [01/Jan/2026] GET / HTTP/1.1 200\n" * 20)

    panel = ArchiveInspectorPanel()
    panel.load(gz_path)
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 1

    # Verify search bar bridge
    panel.show_search_bar()
    panel.filter_edit.setText("access")
    assert not panel.tree.topLevelItem(0).isHidden()

    # Verify retranslate_ui
    panel.retranslate_ui()

    panel.cleanup()
    panel.deleteLater()


def test_archive_numeric_sorting(tmp_path, qapp: QApplication):
    zip_path = str(tmp_path / "sort_test.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        # Small file: 10 bytes
        zf.writestr("small.txt", "1234567890")
        # Large file: 10,000 bytes
        zf.writestr("large.txt", "X" * 10000)
        # Medium file: 500 bytes
        zf.writestr("medium.txt", "M" * 500)

    panel = ArchiveInspectorPanel()
    panel.load(zip_path)

    # Sort column 1 (Size) ascending
    panel.tree.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    item_first = panel.tree.topLevelItem(0)
    item_last = panel.tree.topLevelItem(2)
    assert "small.txt" in item_first.text(0)
    assert "large.txt" in item_last.text(0)

    panel.cleanup()
    panel.deleteLater()

