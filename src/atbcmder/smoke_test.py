"""Smoke test module to verify package and bundle integrity.

Validates that all critical lazily-loaded modules, dialogs, third-party libraries,
and native assets are present and can be imported in the compiled binary.
Designed to run headless and exit 0 on success, exit 1 on failure.
"""
from __future__ import annotations

import contextlib
import importlib
import os
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple


class ModuleCheck(NamedTuple):
    module: str
    symbol: str | None = None
    description: str = ""


CRITICAL_CHECKS: list[ModuleCheck] = [
    # Secondary UI dialogs (frequently lazy-loaded)
    ModuleCheck("atbcmder.ui.copy_dialog", "CopyDialog", "Copy/Move Dialog (F5/F6)"),
    ModuleCheck("atbcmder.ui.search_dlg", "SearchDialog", "Search Dialog (Alt+F7)"),
    ModuleCheck("atbcmder.ui.sync_dirs_dlg", "SyncDirsDialog", "Sync Directories Dialog"),
    ModuleCheck("atbcmder.ui.diff_viewer", "DiffViewerDialog", "File Compare/Diff Viewer"),
    ModuleCheck("atbcmder.ui.multi_rename", "MultiRenameDialog", "Multi-Rename Dialog (Ctrl+M)"),
    ModuleCheck("atbcmder.ui.properties_dlg", "PropertiesDialog", "Properties Dialog (Alt+Enter)"),
    ModuleCheck("atbcmder.ui.archive_dlg", "ArchiveDialog", "Archive Pack/Unpack Dialog (Alt+F5)"),
    ModuleCheck("atbcmder.ui.checksum_dlg", "ChecksumDialog", "Checksum Dialog"),
    ModuleCheck("atbcmder.ui.split_link_dlg", "SplitLinkDialog", "Split/Combine Files Dialog"),
    ModuleCheck("atbcmder.ui.queue_viewer", "QueueViewerDialog", "Background Queue Viewer"),
    ModuleCheck("atbcmder.ui.audio_player_dialog", "AudioPlayerDialog", "Built-in Audio Player"),
    ModuleCheck("atbcmder.ui.dialogs", "AboutDialog", "About Dialog"),
    ModuleCheck("atbcmder.ui.dialogs", "ReleaseNotesDialog", "Release Notes Dialog"),
    ModuleCheck("atbcmder.ui.dialogs", "WhatsNewDialog", "What's New Dialog"),

    # Editor and Universal Viewer subsystems
    ModuleCheck("atbcmder.ui.editor", "EditorWindow", "F4 Editor Window"),
    ModuleCheck("atbcmder.ui.universal_viewer.dialog", "UniversalViewerDialog", "F3 Universal Viewer Dialog"),
    ModuleCheck("atbcmder.ui.universal_viewer.document_panel", "DocumentPanel", "Word Document Viewer Panel"),
    ModuleCheck("atbcmder.ui.universal_viewer.presentation_panel", "PresentationPanel", "PPT Presentation Viewer Panel"),
    ModuleCheck("atbcmder.ui.universal_viewer.spreadsheet_panel", "SpreadsheetPanel", "Excel Spreadsheet Viewer Panel"),
    ModuleCheck("atbcmder.ui.universal_viewer.image_panel", "ImagePanel", "Image Viewer Panel"),
    ModuleCheck("atbcmder.ui.universal_viewer.media_panel", "MediaPanel", "Audio/Video Viewer Panel"),
    ModuleCheck("atbcmder.ui.universal_viewer.sqlite_panel", "SqlitePanel", "SQLite Database Viewer Panel"),
    ModuleCheck("atbcmder.ui.universal_viewer.markdown_panel", "MarkdownPanel", "Markdown Viewer Panel"),
    ModuleCheck("atbcmder.ui.universal_viewer.archive_panel", "ArchiveInspectorPanel", "Archive Inspector Panel"),
    ModuleCheck("atbcmder.ui.universal_viewer.data_panel", "DataPanel", "JSON/YAML Data Viewer Panel"),

    ModuleCheck("atbcmder.ui.universal_viewer.office_panel", "OfficeViewerPanel", "ATBOffice Viewer Panel (F3)"),
    ModuleCheck("atbcmder.ui.office_editor", "OfficeEditorDialog", "ATBOffice Editor Window (F4)"),

    # Dynamic third-party libraries (must be present in standalone app bundle)
    ModuleCheck("docx", "Document", "python-docx library"),
    ModuleCheck("pptx", "Presentation", "python-pptx library"),
    ModuleCheck("openpyxl", "load_workbook", "openpyxl library"),
    ModuleCheck("xlrd", "open_workbook", "xlrd library"),
    ModuleCheck("yaml", "safe_load", "PyYAML library"),
    ModuleCheck("defusedxml", None, "defusedxml library"),
    ModuleCheck("mutagen", None, "mutagen audio metadata library"),
    ModuleCheck("markdown", "markdown", "Markdown parsing library"),
    ModuleCheck("markdown_it", "MarkdownIt", "markdown-it-py CommonMark parser"),
    ModuleCheck("mdit_py_plugins.footnote", "footnote_plugin", "markdown-it-py footnote plugin"),
    ModuleCheck("mdit_py_plugins.deflist", "deflist_plugin", "markdown-it-py definition list plugin"),
    ModuleCheck("python_calamine", "CalamineWorkbook", "python-calamine spreadsheet reader"),
    ModuleCheck("msgspec.json", "decode", "msgspec JSON parser"),
    ModuleCheck("zstandard", "ZstdDecompressor", "zstandard decompressor"),
    ModuleCheck("lz4.frame", "open", "LZ4 decompressor"),
    ModuleCheck("msgpack", "Unpacker", "MessagePack reader"),
    ModuleCheck("cbor2", "load", "CBOR reader"),
    ModuleCheck("docutils.parsers.rst", "Parser", "reStructuredText parser"),
    ModuleCheck("docutils.writers.html4css1", "Writer", "reStructuredText HTML writer"),
    ModuleCheck("pygments", "highlight", "Pygments syntax highlighter"),
    ModuleCheck("py7zr", "SevenZipFile", "py7zr 7z archive library"),
    ModuleCheck("rarfile", "RarFile", "rarfile RAR archive reader"),
    ModuleCheck("pyzipper", "AESZipFile", "pyzipper AES zip library"),
    ModuleCheck("paramiko", "SSHClient", "paramiko SFTP library"),
    ModuleCheck("fsspec", None, "fsspec file system spec library"),
    ModuleCheck("webdav3.client", "Client", "webdavclient3 WebDAV library"),
    ModuleCheck("dropbox", "Dropbox", "Dropbox SDK"),
    ModuleCheck("dropbox.files", "FileMetadata", "Dropbox Files SDK"),
    ModuleCheck("atbcmder.vfs.vfs_manager", "WebDAVFileSystem", "WebDAV file operations backend"),
    ModuleCheck("pypinyin", "lazy_pinyin", "pypinyin Chinese Pinyin library"),
    ModuleCheck("psutil", "Process", "psutil system monitoring library"),
    ModuleCheck("keyring", "get_password", "keyring keychain library"),
    ModuleCheck("send2trash", "send2trash", "Send2Trash library"),
    ModuleCheck("PIL.Image", None, "Pillow image library"),
    ModuleCheck("PIL._avif", None, "Pillow AVIF decoder"),
    ModuleCheck("psd_tools", "PSDImage", "Photoshop file reader"),
    ModuleCheck("PIL.ImageFilter", None, "Pillow image filter library"),
    ModuleCheck("numpy", None, "NumPy library"),
    ModuleCheck("chardet", "detect", "chardet encoding detection library"),

    # Core engine & platform glue
    ModuleCheck("atbcmder.core.elevation", None, "Privilege Elevation engine"),
    ModuleCheck("atbcmder.tool.benchmark_tool", None, "Disk Benchmark tool"),
    ModuleCheck("atbcmder.plugins.dsx.office_plugin", "OfficePlugin", "Office DSX Search plugin"),
    ModuleCheck("atbcmder.scripting.lua_engine", "LuaEngine", "Lua Scripting engine"),
    ModuleCheck("atbcmder.core.transfer_queue", "get_queue_manager", "Transfer Queue Manager"),
    ModuleCheck("atbcmder.platform.macos_memory", "compact_memory", "macOS Memory Compaction"),
    ModuleCheck("atbcmder.core.license_service", "LicenseService", "License Service"),
    ModuleCheck("atbcmder.platform.finder_bridge", "FinderBridge", "macOS Finder Bridge Protocol/Base"),
    ModuleCheck("atbcmder.platform.macos_finder", "MacOSFinder", "macOS Finder Integration"),
    ModuleCheck("atbcmder.platform.stub_finder", "StubFinder", "Stub Finder Integration"),
    ModuleCheck("atbcmder.core.clipboard_service", "ClipboardService", "Clipboard Service"),
    ModuleCheck("atbcmder.main", "main", "Main Application Entry Function"),
]


def check_qt_signals_and_freelist_integrity() -> None:
    """Verify Qt signal connections and compiler freelist integrity.

    Guards against compiler freelist corruption regressions (such as Nuitka 4.3's
    `doesCompiledMethodLeak` bug where temporary compiled slots connected to
    `QObject.destroyed` trigger extra Py_DECREFs upon C++ object deallocation,
    corrupting `free_list_functions` to 0xffffffffffffffff and causing SIGSEGV).
    """
    from PySide6.QtCore import QObject, Signal, QTimer

    class _ProbeEmitter(QObject):
        sig = Signal()

    class _ProbeReceiver(QObject):
        def __init__(self):
            super().__init__()
            self.called = False

        def on_sig(self):
            self.called = True

    emitter = _ProbeEmitter()
    receiver = _ProbeReceiver()
    emitter.sig.connect(receiver.on_sig)
    emitter.sig.emit()
    assert receiver.called, "Probe signal slot was not called!"
    emitter.sig.disconnect(receiver.on_sig)

    QTimer.singleShot(0, receiver.on_sig)

    del emitter, receiver

    # Verify that allocating new compiled functions after signal operations does not crash
    for i in range(10):
        def _dummy(val: int = i) -> int:
            return val * 2
        assert _dummy(5) == 10


def check_app_icon_integrity() -> None:
    """Verify high-resolution application icon asset and macOS AppKit icon loading."""
    from atbcmder.ui.utils import get_app_icon_path

    icon_path = get_app_icon_path()
    assert icon_path is not None and icon_path.exists(), f"Application icon asset missing: {icon_path}"
    assert icon_path.stat().st_size > 100_000, f"Application icon file unexpectedly small ({icon_path.stat().st_size} bytes)"

    if sys.platform == "darwin" and icon_path.suffix.lower() == ".icns":
        from AppKit import NSImage

        ns_img = NSImage.alloc().initWithContentsOfFile_(str(icon_path))
        assert ns_img is not None, f"NSImage failed to load {icon_path}"
        max_w = max((int(r.pixelsWide()) for r in ns_img.representations()), default=0)
        assert max_w >= 512, f"Expected >=512px representation in {icon_path}, got max {max_w}px"


def check_office_engine() -> None:
    """Open and save one document of each kind with the embedded ATBOffice engine.

    Importing it proves little: parts of the engine load on first use, and the build
    leaves packages and resources out on purpose.
    """
    import docx
    import openpyxl
    import pptx
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication, QWidget

    from atbcmder.core import office_bridge

    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication(sys.argv[:1])
    assert office_bridge.ensure_initialized(), "the engine is missing"
    assert "Carlito" in QFontDatabase.families(), "the engine's Latin fonts are missing"

    document = docx.Document()
    document.add_paragraph("smoke")
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = "smoke"
    deck = pptx.Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "smoke"
    with tempfile.TemporaryDirectory() as folder:
        for name, sample in (("a.docx", document), ("a.xlsx", workbook), ("a.pptx", deck)):
            path = os.path.join(folder, name)
            sample.save(path)
            view = office_bridge.create_office_widget(path, read_only=False)
            errors: list[str] = []
            view.load_failed.connect(errors.append)
            view.load_file(path)
            app.processEvents()
            assert not errors, f"{name}: {errors[0]}"
            assert view.find("smoke")[1] == 1, f"{name}: its text is not found"
            view.save(os.path.join(folder, f"copy-{name}"))
            view.cleanup()
            assert isinstance(view, QWidget)
            view.deleteLater()

        # Verify encrypted OOXML round-trip (msoffcrypto + olefile + cryptography).
        from atboffice.vfs.crypto import encrypt_package, is_encrypted_package

        plain_docx = Path(folder) / "a.docx"
        enc_path = Path(folder) / "encrypted.docx"
        enc_path.write_bytes(encrypt_package(plain_docx.read_bytes(), passcode="smoke"))
        assert is_encrypted_package(enc_path), "encrypted.docx was not encrypted"
        enc_view = office_bridge.create_office_widget(enc_path, read_only=False)
        enc_errors: list[str] = []
        enc_view.load_failed.connect(enc_errors.append)
        enc_view.load_file(enc_path, password="smoke")
        app.processEvents()
        assert not enc_errors, f"encrypted.docx: {enc_errors[0]}"
        assert enc_view.find("smoke")[1] == 1, "encrypted.docx: its text is not found"
        enc_copy = Path(folder) / "copy-encrypted.docx"
        enc_view.save(enc_copy)
        assert is_encrypted_package(enc_copy), "copy-encrypted.docx lost encryption"
        enc_view.cleanup()
        assert isinstance(enc_view, QWidget)
        enc_view.deleteLater()
        app.processEvents()


def _configure_stdio_utf8() -> None:
    """Reconfigure stdout/stderr for UTF-8 with replacement so minimal C/ASCII locales never crash."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError, LookupError):
            with contextlib.suppress(OSError, ValueError):
                reconfigure(errors="replace")


def _safe_print(message: str) -> None:
    """Print ``message``, replacing unencodable characters if stdout stays non-UTF-8."""
    try:
        print(message)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(message.encode(encoding, errors="replace").decode(encoding, errors="replace"))


def run_smoke_test() -> int:
    """Run all smoke test checks and report results."""
    _configure_stdio_utf8()
    _safe_print("==================================================")
    _safe_print("🚀 ATBCmder Post-Packaging Smoke Test (Headless)")
    _safe_print("==================================================")

    failed = []
    passed = 0

    for check in CRITICAL_CHECKS:
        desc = check.description or check.module
        try:
            mod = importlib.import_module(check.module)
            if check.symbol:
                if not hasattr(mod, check.symbol):
                    raise AttributeError(f"Module '{check.module}' has no attribute '{check.symbol}'")
            passed += 1
            _safe_print(f"  ✅ [PASS] {desc}")
        except Exception as e:
            failed.append((check, str(e)))
            _safe_print(f"  ❌ [FAIL] {desc}: {e}")

    # Runtime Qt signal connection and compiler freelist integrity check
    try:
        check_qt_signals_and_freelist_integrity()
        passed += 1
        _safe_print("  ✅ [PASS] Qt Signal/Slot & Compiler Freelist Integrity")
    except Exception as e:
        failed.append((ModuleCheck("PySide6.QtCore", "Signal", "Qt Signal/Slot & Compiler Freelist"), str(e)))
        _safe_print(f"  ❌ [FAIL] Qt Signal/Slot & Compiler Freelist Integrity: {e}")

    # High-resolution AppIcon.icns asset and AppKit NSImage integrity check
    try:
        check_app_icon_integrity()
        passed += 1
        _safe_print("  ✅ [PASS] High-Resolution AppIcon Asset & AppKit NSImage Integrity")
    except Exception as e:
        failed.append((ModuleCheck("atbcmder.ui.utils", "get_app_icon_path", "High-Resolution AppIcon Integrity"), str(e)))
        _safe_print(f"  ❌ [FAIL] High-Resolution AppIcon Asset & AppKit NSImage Integrity: {e}")

    # Opening, searching and saving Office files with the embedded engine
    try:
        check_office_engine()
        passed += 1
        _safe_print("  ✅ [PASS] ATBOffice Engine Opens & Saves Documents")
    except Exception as e:
        failed.append((ModuleCheck("atbcmder.core.office_bridge", None, "ATBOffice Engine"), repr(e)))
        _safe_print(f"  ❌ [FAIL] ATBOffice Engine Opens & Saves Documents: {e!r}")

    _safe_print("--------------------------------------------------")
    if failed:
        _safe_print(f"❌ Smoke test FAILED: {len(failed)} of {len(CRITICAL_CHECKS)} checks failed!")
        for check, err in failed:
            _safe_print(f"   - {check.module} ({check.description}): {err}")
        return 1

    _safe_print(f"✅ Smoke test PASSED: All {passed} critical modules loaded successfully!")
    return 0


if __name__ == "__main__":
    sys.exit(run_smoke_test())
