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


def test_archive_panel_chinese_zip_and_tar(tmp_path, qapp: QApplication):
    import struct

    def make_raw_zip(raw_filename_bytes: bytes, content: bytes = b"hello") -> bytes:
        buf = io.BytesIO()
        placeholder = b"X" * len(raw_filename_bytes)
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(placeholder.decode("ascii"), content)
        data = bytearray(buf.getvalue())
        flags = struct.unpack_from("<H", data, 6)[0]
        flags &= ~0x800
        struct.pack_into("<H", data, 6, flags)
        data[30:30 + len(placeholder)] = raw_filename_bytes
        cd_offset = data.find(b"PK\x01\x02")
        cd_flags = struct.unpack_from("<H", data, cd_offset + 8)[0]
        cd_flags &= ~0x800
        struct.pack_into("<H", data, cd_offset + 8, cd_flags)
        data[cd_offset + 46:cd_offset + 46 + len(placeholder)] = raw_filename_bytes
        return bytes(data)

    # Chinese ZIP without UTF-8 flag (GBK encoded)
    zip_path = tmp_path / "gbk_test.zip"
    gbk_name = "中文测试目录/中文文件.txt".encode("gb18030")
    zip_path.write_bytes(make_raw_zip(gbk_name, b"Chinese test in zip"))

    panel = ArchiveInspectorPanel()
    panel.load(str(zip_path))
    assert panel.is_loaded is True
    assert panel.tree.topLevelItemCount() == 1
    item = panel.tree.topLevelItem(0)
    assert "中文测试目录/中文文件.txt" in item.text(0)
    panel.cleanup()
    panel.deleteLater()

    # Chinese TAR
    tar_path = str(tmp_path / "tar_test.tar")
    with tarfile.open(tar_path, "w", encoding="utf-8") as tf:
        data = b"Chinese test in tar"
        ti = tarfile.TarInfo("归档目录/文档.txt")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))

    panel2 = ArchiveInspectorPanel()
    panel2.load(tar_path)
    assert panel2.is_loaded is True
    assert panel2.tree.topLevelItemCount() == 1
    assert "归档目录/文档.txt" in panel2.tree.topLevelItem(0).text(0)
    panel2.cleanup()
    panel2.deleteLater()



def test_archive_panel_rar(tmp_path, qapp: QApplication, monkeypatch):
    pytest.importorskip("rarfile")
    from atbcmder.core import archive_drivers
    from tests._paths import RAR_FIXTURES_DIR
    monkeypatch.setattr(archive_drivers, "_rar_tools_state", {"tool": False})
    panel = ArchiveInspectorPanel()
    panel.load(str(RAR_FIXTURES_DIR / "rar5-crc.rar"))
    assert panel.error_banner.isHidden()
    assert panel.format_badge.text() == "RAR"
    assert panel.tree.topLevelItemCount() == 2
    item = next(panel.tree.topLevelItem(i) for i in range(2)
                if panel.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) == "stest1.txt")
    assert item.data(1, Qt.ItemDataRole.UserRole) == 2048
    assert item.data(2, Qt.ItemDataRole.UserRole) == 55
    assert item.text(5) == "C5B7E6A2"
    assert "2 files" in panel.summary_stats_label.text()


def test_archive_panel_rar_errors_show_banner(tmp_path, qapp: QApplication):
    pytest.importorskip("rarfile")
    from tests._paths import RAR_FIXTURES_DIR
    panel = ArchiveInspectorPanel()
    panel.load(str(RAR_FIXTURES_DIR / "rar5-hpsw.rar"))
    assert not panel.error_banner.isHidden()
    assert "password" in panel.error_label.text().lower()
    bogus = tmp_path / "bogus.rar"
    bogus.write_bytes(b"not a rar at all" * 4)
    panel.load(str(bogus))
    assert not panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 0


def test_archive_panel_rar_marks_encrypted_members(qapp: QApplication):
    pytest.importorskip("rarfile")
    from tests._paths import RAR_FIXTURES_DIR
    panel = ArchiveInspectorPanel()
    panel.load(str(RAR_FIXTURES_DIR / "rar5-psw.rar"))
    assert panel.error_banner.isHidden()
    assert all("🔒" in panel.tree.topLevelItem(i).text(5) for i in range(panel.tree.topLevelItemCount()))


# ---------------------------------------------------------------------------
# Background listing, entry cap, .lzma and true single-stream sizes
# ---------------------------------------------------------------------------

def test_lzma_and_bz2_report_true_uncompressed_size(tmp_path):
    import bz2
    import lzma
    from atbcmder.ui.universal_viewer.archive_listing import list_archive
    payload = b"abc" * 100_000
    (tmp_path / "data.lzma").write_bytes(lzma.compress(payload, format=lzma.FORMAT_ALONE))
    (tmp_path / "data.bz2").write_bytes(bz2.compress(payload))
    (tmp_path / "data.xz").write_bytes(lzma.compress(payload))
    for name in ("data.lzma", "data.bz2", "data.xz"):
        listing = list_archive(str(tmp_path / name))
        (entry,) = listing.entries
        assert entry[0] == "data"
        assert entry[1] == len(payload)
        assert entry[2] < len(payload)


def test_lzma_routes_to_archive_panel(tmp_path):
    from atbcmder.core.file_type_registry import PanelId, panel_for_extension
    assert panel_for_extension(".lzma") is PanelId.ARCHIVE


def test_listing_honours_cap_and_cancellation(tmp_path):
    import pytest
    import zipfile
    from atbcmder.ui.universal_viewer.archive_listing import ListingCancelled, list_archive
    zpath = tmp_path / "many.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        for i in range(50):
            zf.writestr(f"f{i}.txt", "x")
    capped = list_archive(str(zpath), max_entries=10)
    assert len(capped.entries) == 10 and capped.truncated
    with pytest.raises(ListingCancelled):
        list_archive(str(zpath), cancelled=lambda: True)


def test_large_tar_gz_lists_in_background(tmp_path, qtbot, monkeypatch):
    import io
    import tarfile
    tpath = tmp_path / "big.tar.gz"
    with tarfile.open(tpath, "w:gz") as tf:
        for i in range(20):
            data = b"y" * 100
            info = tarfile.TarInfo(f"dir/file{i}.txt")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    monkeypatch.setattr(ArchiveInspectorPanel, "SYNC_LIST_LIMIT", 0)
    panel = ArchiveInspectorPanel()
    qtbot.addWidget(panel)
    panel.load(str(tpath))
    assert panel.tree.topLevelItemCount() == 0  # GUI thread returned immediately
    qtbot.waitUntil(lambda: panel.tree.topLevelItemCount() == 20, timeout=5000)
    assert not panel.is_listing

    # Cleanup during a listing drops its late result.
    panel.load(str(tpath))
    panel.cleanup()
    qtbot.wait(200)
    assert panel.tree.topLevelItemCount() == 0
