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
from tests.viewer._loading import wait_loaded


def test_archive_panel_zip(tmp_path, qapp: QApplication):
    zip_path = str(tmp_path / "test.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("folder/hello.txt", "Hello World " * 100)
        zf.writestr("data.csv", "a,b,c\n1,2,3\n")

    panel = ArchiveInspectorPanel()
    panel.load(zip_path)
    wait_loaded(panel)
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
    wait_loaded(panel)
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
    wait_loaded(panel)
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
    wait_loaded(panel)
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
    wait_loaded(panel)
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
    wait_loaded(panel)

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
    wait_loaded(panel)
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
    wait_loaded(panel2)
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
    wait_loaded(panel)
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
    wait_loaded(panel)
    assert not panel.error_banner.isHidden()
    assert "password" in panel.error_label.text().lower()
    bogus = tmp_path / "bogus.rar"
    bogus.write_bytes(b"not a rar at all" * 4)
    panel.load(str(bogus))
    wait_loaded(panel)
    assert not panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 0


def test_archive_panel_rar_marks_encrypted_members(qapp: QApplication):
    pytest.importorskip("rarfile")
    from tests._paths import RAR_FIXTURES_DIR
    panel = ArchiveInspectorPanel()
    panel.load(str(RAR_FIXTURES_DIR / "rar5-psw.rar"))
    wait_loaded(panel)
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


def test_archives_list_in_background(tmp_path, qtbot):
    import io
    import tarfile
    tpath = tmp_path / "big.tar.gz"
    with tarfile.open(tpath, "w:gz") as tf:
        for i in range(20):
            data = b"y" * 100
            info = tarfile.TarInfo(f"dir/file{i}.txt")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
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


# ---------------------------------------------------------------------------
# Issue #381: Tree/Flat toggle with folder aggregate sizes, Zip-Slip protection,
# preview size cap, safe in-archive preview, Extract Selected/All, Browse vfs://,
# encrypted indicators & password prompt
# ---------------------------------------------------------------------------

def test_archive_tree_view_aggregates_folder_sizes_and_preserves_filter(tmp_path, qtbot):
    zip_path = str(tmp_path / "nested.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("src/a.py", "A" * 100)
        zf.writestr("src/sub/b.py", "B" * 250)
        zf.writestr("README.md", "R" * 50)

    panel = ArchiveInspectorPanel()
    qtbot.addWidget(panel)
    panel.load(zip_path)
    wait_loaded(panel)

    # Default flat view shows 3 top-level file entries
    assert not panel.is_tree_mode
    assert panel.tree.topLevelItemCount() == 3

    # Switch to Tree View
    panel.set_view_mode(True)
    assert panel.is_tree_mode
    assert panel.tree.topLevelItemCount() == 2  # 'src' folder + 'README.md'

    src_item = next(
        panel.tree.topLevelItem(i)
        for i in range(panel.tree.topLevelItemCount())
        if panel.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) == "src"
    )
    assert src_item.data(1, Qt.ItemDataRole.UserRole) == 350
    assert "(2 files)" in src_item.text(0)
    assert src_item.childCount() == 2  # 'sub' + 'a.py'

    sub_item = next(
        src_item.child(i)
        for i in range(src_item.childCount())
        if src_item.child(i).data(0, Qt.ItemDataRole.UserRole) == "src/sub"
    )
    assert sub_item.data(1, Qt.ItemDataRole.UserRole) == 250
    assert "(1 files)" in sub_item.text(0)

    # Filter in Tree View keeps matching parent folders visible & expanded
    panel.filter_edit.setText("b.py")
    assert not src_item.isHidden()
    assert not sub_item.isHidden()
    readme_item = next(
        panel.tree.topLevelItem(i)
        for i in range(panel.tree.topLevelItemCount())
        if panel.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) == "README.md"
    )
    assert readme_item.isHidden()

    # Switching back to Flat View preserves active filter
    panel.set_view_mode(False)
    visible_flat = [
        panel.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
        for i in range(panel.tree.topLevelItemCount())
        if not panel.tree.topLevelItem(i).isHidden()
    ]
    assert visible_flat == ["src/sub/b.py"]
    panel.cleanup()


def test_archive_zip_slip_path_traversal_rejected(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.archive_tree_helper import (
        UnsafeArchivePathError,
        validate_archive_member_path,
    )

    dest = tmp_path / "dest"
    dest.mkdir()
    bad_paths = [
        "../escape.txt",
        "a/../../escape.txt",
        "/etc/passwd",
        "\\Windows\\System32\\cmd.exe",
        "C:evil.txt",
        "C:\\evil.txt",
        "foo\\..\\..\\bar.txt",
        "bad\x00name.txt",
        "",
        ".",
    ]
    for bad in bad_paths:
        with pytest.raises(UnsafeArchivePathError):
            validate_archive_member_path(bad, str(dest))

    # Symlink escape inside destination folder is also rejected
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(str(outside), str(dest / "link"))
    with pytest.raises(UnsafeArchivePathError):
        validate_archive_member_path("link/payload.txt", str(dest))

    # Archive containing Zip-Slip entry cannot be previewed or extracted
    evil_zip = str(tmp_path / "evil.zip")
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../pwned.txt", "malicious")

    panel = ArchiveInspectorPanel()
    qtbot.addWidget(panel)
    panel.load(evil_zip)
    wait_loaded(panel)
    assert panel.preview_member("../../pwned.txt", open_dialog=False) is None
    assert not panel.error_banner.isHidden()
    assert not (tmp_path / "pwned.txt").exists()
    panel.cleanup()


def test_archive_preview_size_cap_and_safe_temp_cleanup(tmp_path, qtbot, monkeypatch):
    zip_path = str(tmp_path / "preview.zip")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("notes/small.txt", "hello archive preview")
        zf.writestr("notes/large.bin", b"X" * 2048)

    panel = ArchiveInspectorPanel()
    qtbot.addWidget(panel)
    panel.load(zip_path)
    wait_loaded(panel)

    # Oversized entry refused cleanly
    monkeypatch.setattr(panel, "MAX_PREVIEW_MEMBER_BYTES", 512)
    assert panel.preview_member("notes/large.bin", open_dialog=False) is None
    assert not panel.error_banner.isHidden()
    assert "preview limit" in panel.error_label.text().lower() or "512" in panel.error_label.text()

    # Small entry previews safely and opens UniversalViewerDialog
    opened_paths: list[str] = []
    panel.preview_opened.connect(opened_paths.append)
    extracted = panel.preview_member("notes/small.txt", open_dialog=True)
    assert extracted is not None
    assert os.path.isfile(extracted)
    assert open(extracted, encoding="utf-8").read() == "hello archive preview"
    assert opened_paths == [extracted]
    assert len(panel._preview_dialogs) == 1
    temp_dir = panel._preview_temp_dirs[0]
    assert os.path.isdir(temp_dir)

    # Cleanup guarantees temporary directory deletion
    panel.cleanup()
    assert not os.path.exists(temp_dir)


def test_archive_extract_selected_and_extract_all(tmp_path, qtbot):
    zip_path = str(tmp_path / "pack.zip")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("docs/one.txt", "content one")
        zf.writestr("docs/two.txt", "content two")
        zf.writestr("root.txt", "root content")

    panel = ArchiveInspectorPanel()
    qtbot.addWidget(panel)
    panel.load(zip_path)
    wait_loaded(panel)

    # Extract Selected
    out_sel = tmp_path / "out_sel"
    finished: list[tuple[int, str]] = []
    panel.extraction_finished.connect(lambda cnt, d: finished.append((cnt, d)))
    panel.extract_to_directory(str(out_sel), member_names=["docs/one.txt"])
    qtbot.waitUntil(lambda: len(finished) == 1, timeout=5000)
    assert (out_sel / "docs" / "one.txt").read_text(encoding="utf-8") == "content one"
    assert not (out_sel / "docs" / "two.txt").exists()

    # Extract All
    out_all = tmp_path / "out_all"
    panel.extract_to_directory(str(out_all), member_names=None)
    qtbot.waitUntil(lambda: len(finished) == 2, timeout=5000)
    assert (out_all / "docs" / "one.txt").exists()
    assert (out_all / "docs" / "two.txt").exists()
    assert (out_all / "root.txt").read_text(encoding="utf-8") == "root content"
    panel.cleanup()


def test_archive_browse_in_panel_vfs_signal_wired_through_dialog(tmp_path, qtbot):
    zip_path = str(tmp_path / "browse.zip")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("hello.txt", "hi")

    navigated: list[str] = []

    class _FakeModel:
        def navigate_to(self, uri: str) -> None:
            navigated.append(uri)

    class _FakePanel:
        def current_model(self):
            return _FakeModel()

    from PySide6.QtWidgets import QWidget

    class _FakeMainWindow(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.active_panel = _FakePanel()

    owner = _FakeMainWindow()
    qtbot.addWidget(owner)
    dlg = UniversalViewerDialog(zip_path, parent=owner)
    qtbot.addWidget(dlg)
    dlg.show()

    received: list[str] = []
    dlg.browse_archive_requested.connect(received.append)

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, ArchiveInspectorPanel)
    qtbot.waitUntil(lambda: panel.is_loaded, timeout=5000)
    panel.btn_browse_vfs.click()

    expected_uri = f"vfs://{os.path.abspath(zip_path)}/"
    assert received == [expected_uri]
    assert navigated == [expected_uri]
    dlg.close()


def test_archive_encrypted_zip_and_7z_indicators_and_password_prompt(tmp_path, qtbot, monkeypatch):
    pyzipper = pytest.importorskip("pyzipper")
    from PySide6.QtWidgets import QInputDialog

    # 1. Encrypted ZIP shows 🔒 indicator and prompts once, caching session password
    enc_zip = str(tmp_path / "secret.zip")
    with pyzipper.AESZipFile(enc_zip, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES) as zf:
        zf.setpassword(b"s3cr3t")
        zf.writestr("a.txt", "top secret A")
        zf.writestr("b.txt", "top secret B")

    panel = ArchiveInspectorPanel()
    qtbot.addWidget(panel)
    panel.load(enc_zip)
    wait_loaded(panel)
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 2
    assert all("🔒" in panel.tree.topLevelItem(i).text(5) for i in range(2))
    assert all("🔒" in panel.tree.topLevelItem(i).text(0) for i in range(2))

    prompts: list[str] = []

    def _fake_get_text(*args, **kwargs):
        prompts.append(str(args[2] if len(args) > 2 else ""))
        return "s3cr3t", True

    monkeypatch.setattr(QInputDialog, "getText", _fake_get_text)

    first = panel.preview_member("a.txt", open_dialog=False)
    assert first is not None and open(first, encoding="utf-8").read() == "top secret A"
    assert len(prompts) == 1
    assert panel.session_password == "s3cr3t"

    # Second encrypted member uses cached session password without re-prompting
    second = panel.preview_member("b.txt", open_dialog=False)
    assert second is not None and open(second, encoding="utf-8").read() == "top secret B"
    assert len(prompts) == 1

    # 2. Encrypted-header 7z shows password button & unlocks via prompt
    enc_7z = str(tmp_path / "header_secret.7z")
    with py7zr.SevenZipFile(enc_7z, "w", password="seven") as sz:
        sz.set_encoded_header_mode(True)
        sz.set_encrypted_header(True)
        sz.writestr(b"hidden payload", "inside.txt")

    panel.load(enc_7z)
    wait_loaded(panel)
    assert panel.session_password is None  # reset on new archive load
    assert not panel.error_banner.isHidden()
    assert not panel.btn_enter_password.isHidden()

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("seven", True))
    assert panel.request_password_and_reload() is True
    wait_loaded(panel)
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 1
    assert "🔒" in panel.tree.topLevelItem(0).text(5)

    extracted_7z = panel.preview_member("inside.txt", open_dialog=False)
    assert extracted_7z is not None
    assert open(extracted_7z, "rb").read() == b"hidden payload"

    # Verify i18n retranslate_ui on ArchiveInspectorPanel
    from atbcmder.core.i18n import change_language
    try:
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.btn_browse_vfs.text() == "在面板中浏览"
        assert panel.btn_extract_all.text() == "全部解压…"
    finally:
        change_language("en")
        panel.retranslate_ui()

    panel.cleanup()


def test_archive_async_listing_safe_when_panel_cleaned_up_mid_load(tmp_path, qtbot, monkeypatch):
    import threading
    from atbcmder.ui.universal_viewer import archive_panel as ap
    from atbcmder.ui.universal_viewer.archive_listing import ArchiveListing

    zip_path = str(tmp_path / "slow.zip")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("a.txt", "hello")

    entered = threading.Event()
    release = threading.Event()

    def _slow_list(path, *, cancelled=lambda: False, max_entries=1000, password=None, on_batch=None):
        entered.set()
        release.wait(timeout=3.0)
        return ArchiveListing(entries=[("a.txt", 5, 5, "-", "-", False)], truncated=False)

    monkeypatch.setattr(ap, "list_archive", _slow_list)

    panel = ArchiveInspectorPanel()
    qtbot.addWidget(panel)
    panel.load(zip_path)
    assert entered.wait(timeout=3.0)
    panel.cleanup()
    panel.deleteLater()
    release.set()
    qtbot.wait(50)


def test_archive_extract_rar_rejects_symlink_member(tmp_path, monkeypatch):
    from atbcmder.ui.universal_viewer import archive_tree_helper as ath
    from atbcmder.core.archive_drivers import ArchiveMember

    class _FakeRarInfo:
        def is_symlink(self) -> bool:
            return True

    class _FakeRarDriver:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def get_members(self) -> list[ArchiveMember]:
            return [ArchiveMember(name="evil_link", size=0, is_dir=False, original_obj="evil_link", mtime=0.0)]

        def _info_for(self, _member: ArchiveMember) -> _FakeRarInfo:
            return _FakeRarInfo()

        def extract_member(self, _member: ArchiveMember, _dest: str) -> None:
            raise AssertionError("extract_member must not be called for symlink members")

        def close(self) -> None:
            pass

    monkeypatch.setattr(ath, "RarDriver", _FakeRarDriver)
    with pytest.raises(ath.UnsafeArchivePathError):
        ath.extract_archive_members(str(tmp_path / "dummy.rar"), str(tmp_path / "out"))
