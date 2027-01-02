"""Headers, libraries and symbols of ELF, Mach-O, PE and WebAssembly files."""
from __future__ import annotations

import time
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core.external_app_finder import is_builtin_viewable
from atbcmder.core.file_type_registry import (
    ContentKind,
    EditorKind,
    PanelId,
    resolve_editor_kind,
    resolve_viewer_panel,
    sniff_bytes,
)
from atbcmder.core.fs_model import FileEntry
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.executable_info import ExecutableInfo
from atbcmder.ui.universal_viewer.executable_panel import ExecutablePanel
from atbcmder.ui.universal_viewer.executable_reader import read_executable
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.text_panel import TextPanel
from tests.viewer import _programs as programs
from tests.viewer._loading import wait_loaded

ALL = {
    "elf64": programs.elf, "elf32": lambda: programs.elf(wide=False), "elf-be": lambda: programs.elf(order=">"),
    "macho": programs.macho, "pe64": programs.pe, "pe32": lambda: programs.pe(wide=False), "wasm": programs.wasm,
    "fat": lambda: programs.universal((0x01000007, programs.macho(cpu=0x01000007)), (0x0100000C, programs.macho())),
}


def _read(tmp_path, data: bytes) -> list[ExecutableInfo]:
    path = tmp_path / "program"
    path.write_bytes(data)
    return read_executable(str(path))


@pytest.mark.parametrize("wide, order, text", [(True, "<", "x86-64"), (False, "<", "ARM"), (True, ">", "x86-64")])
def test_elf(tmp_path, wide, order, text):
    info, = _read(tmp_path, programs.elf(wide=wide, order=order))
    assert info.problem == "" and info.format == f"ELF {64 if wide else 32}-bit" and info.architecture == text
    assert info.kind == "executable" and info.entry == 0x1000  # position-independent, not a library
    assert info.byte_order == ("Little Endian" if order == "<" else "Big Endian")
    assert dict(info.protections) == {
        "PIE": True, "NX": True, "RELRO": True, "Full RELRO": True, "Stack Canary": False}
    facts = dict(info.facts)
    assert facts["Build ID"] == "deadbeef" and facts["Interpreter"] == "/lib/ld.so" and facts["SONAME"] == "demo"
    assert info.libraries == ["libc.so.6"]
    assert info.imports == [("puts", "libc.so.6 (GLIBC_2.34)")]
    assert info.exports == [("run", 0x1000), ("stop", 0x1010)]  # neither local nor hidden symbols
    assert info.sections[0][:1] + info.sections[0][4:] == (".text", "r-x")


def test_elf_without_sections_still_has_symbols(tmp_path):
    info, = _read(tmp_path, programs.elf(sections=False, imports=("puts", "__stack_chk_fail")))
    assert info.problem == "" and not info.sections
    assert [symbol.name for symbol in info.imports] == ["puts", "__stack_chk_fail"]
    assert dict(info.protections)["Stack Canary"]


def test_macho(tmp_path):
    info, = _read(tmp_path, programs.macho(entitlements={"get-task-allow": True, "group": ["a"]}))
    assert info.problem == "" and (info.format, info.architecture, info.kind) == (
        "Mach-O 64-bit", "ARM64", "executable")
    assert info.entry == 0x100001000 and info.libraries == ["/usr/lib/libSystem.B.dylib"]
    assert info.imports == [("_puts", "libSystem.B.dylib")] and info.exports == [("_main", 0x100001000)]
    facts = dict(info.facts)
    assert facts["Minimum OS"] == "macOS 12.0" and facts["SDK"] == "14.2.1" and facts["RPATH"].startswith("@loader")
    signature = dict(info.signature)
    assert signature["Identifier"] == "org.example.demo" and signature["Team ID"] == "TEAM123456"
    assert signature["Entitlements"] == "get-task-allow\ngroup = ['a']"
    assert dict(info.protections)["Hardened Runtime"] and dict(info.protections)["PIE"]
    assert info.sections[0].name == "__TEXT,__text"


def test_universal_files_hold_several_programs(tmp_path):
    first, second = _read(tmp_path, ALL["fat"]())
    assert (first.architecture, second.architecture) == ("x86-64", "ARM64")
    assert first.exports and second.exports


@pytest.mark.parametrize("wide", [True, False])
def test_pe(tmp_path, wide):
    info, = _read(tmp_path, programs.pe(wide=wide))
    base = 0x180000000 if wide else 0x10000000
    assert info.problem == "" and info.format == ("PE32+" if wide else "PE32") and info.kind == "library"
    assert info.entry == base + 0x1234 and info.libraries == ["KERNEL32.dll"]
    assert info.imports == [("ExitProcess", "KERNEL32.dll"), ("#42", "KERNEL32.dll")]
    assert info.exports == [("Run", base + 0x1500), ("#2", "ntdll.Other")]
    facts = dict(info.facts)
    assert facts["ProductName"] == "Demo" and facts["FileVersion"] == "1.2.3"
    assert facts["Subsystem"] == "Windows Console" and facts["Linked"].startswith("2023-11-14")
    assert dict(info.protections)["ASLR"] and dict(info.protections)["DEP"]


def test_programs_for_dos(tmp_path):
    info, = _read(tmp_path, b"MZ\x90\x00".ljust(400, b"\0"))
    assert info.format == "DOS MZ" and not info.problem


def test_wasm(tmp_path):
    info, = _read(tmp_path, programs.wasm())
    assert info.problem == "" and info.format == "WebAssembly 1" and info.libraries == ["env", "wasi"]
    assert [symbol.name for symbol in info.imports] == ["log", "table", "memory", "base"]
    assert info.exports == [("run", "function 1")]
    assert ("Memory", "128 KiB") in info.facts and info.sections[-1].name == "custom: name"


@pytest.mark.parametrize("name", ALL)
def test_damaged_files_end_in_a_note(tmp_path, name):
    """Cut off anywhere, or with a wrong byte anywhere, a file is read without an error or a long wait."""
    data = ALL[name]()
    started = time.monotonic()
    step = max(1, len(data) // 150)
    for position in range(4, len(data), step):
        broken = bytearray(data)
        broken[position] ^= 0xFF
        for raw in (data[:position], bytes(broken)):
            try:
                _read(tmp_path, raw)
            except ValueError:  # no longer a program file, such as an unknown format inside a universal one
                continue
    assert time.monotonic() - started < 20


def test_symbols_are_read_after_the_headers(tmp_path):
    path = tmp_path / "program"
    path.write_bytes(programs.elf())
    seen = []
    read_executable(str(path), on_headers=lambda found: seen.append((found[0].architecture, len(found[0].exports))))
    assert seen == [("x86-64", 0)]


def test_recognition(tmp_path):
    for data in (make() for make in ALL.values()):
        assert sniff_bytes(data).kind is ContentKind.EXECUTABLE
    java = b"\xca\xfe\xba\xbe\x00\x00\x00\x3d" + b"\0" * 40
    assert sniff_bytes(java).kind is ContentKind.BINARY
    assert sniff_bytes(b"MZ".ljust(100, b"\0")).kind is ContentKind.BINARY


@pytest.mark.parametrize("name", ["tool", "lib.so", "app.exe", "lib.dylib", "mod.wasm", "data.bin"])
def test_enter_still_treats_programs_as_programs(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(programs.elf())
    resolution = resolve_viewer_panel(str(path))
    assert resolution.panel is PanelId.EXECUTABLE and not resolution.viewable
    assert not is_builtin_viewable(str(path)) and resolve_editor_kind(str(path)) is EditorKind.EXTERNAL_ONLY
    assert panel_class_for_file(str(path)) is ExecutablePanel


def test_panel(qapp, tmp_path):
    path = tmp_path / "universal"
    path.write_bytes(ALL["fat"]())
    panel = ExecutablePanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert panel.combo_architecture.isVisible() and panel.combo_architecture.count() == 2
    assert "x86-64" in panel.cards.as_text() and "org.example.demo" in panel.cards.as_text()
    panel.combo_architecture.setCurrentIndex(1)
    assert "ARM64" in panel.cards.as_text()
    panel.show_search_bar()
    assert panel.tabs.currentWidget() is panel.imports
    assert panel.imports.model.cell_text(0, 1) == "libSystem.B.dylib"
    path.write_bytes(programs.pe()[:700])
    panel.load(str(path))
    wait_loaded(panel)
    assert panel.banner.isVisible() and not panel.combo_architecture.isVisible()
    assert "x86-64" in panel.cards.as_text()  # what could be read is shown
    panel.retranslate_ui()
    panel.cleanup()


def test_viewer_switches_to_hex_and_back(qapp, tmp_path):
    path = tmp_path / "lib.so"
    path.write_bytes(programs.elf())
    dialog = UniversalViewerDialog(str(path))
    dialog.show()
    panel = dialog.stack.currentWidget()
    assert isinstance(panel, ExecutablePanel)
    dialog.set_view_mode("hex")
    text = dialog.stack.currentWidget()
    assert isinstance(text, TextPanel) and text.is_hex_mode
    dialog.set_view_mode("preview")
    assert isinstance(dialog.stack.currentWidget(), ExecutablePanel)
    dialog.close()


def test_quick_view_shows_programs(qapp, tmp_path):
    path = tmp_path / "tool"
    path.write_bytes(programs.macho())
    assert QuickViewContainer._panel_class_for(str(path)) is ExecutablePanel


@pytest.mark.parametrize("remote", [False, True])
def test_f3_looks_at_a_program_and_enter_does_not(qtbot, tmp_path, remote):
    """Neither key may run it by accident: F3 stays in the viewer, Enter asks the system as before."""
    path = tmp_path / "tool"
    path.write_bytes(programs.elf())
    window = MainWindow()
    qtbot.addWidget(window)
    entry = FileEntry.virtual(
        "tool", is_dir=False, size=10, path="vfs://sftp://host/tool" if remote else str(path))
    model = window.active_panel.current_model()
    model._entries, model._selected = [entry], {0}
    shown: list[str] = []
    with (
        patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True) as system,
        patch.object(window, "_try_external_app_fallback") as external,
        patch.object(window, "_show_viewer", side_effect=lambda viewer: shown.append(viewer.filepath)),
        patch.object(window, "_connect_vfs_in_background", return_value=(MagicMock(
            local_path=lambda _path: str(path)), "", False)),
    ):
        window.cmd_View()
        assert shown == [str(path)]
        system.assert_not_called()
        external.assert_not_called()
        window._open_vfs_file("vfs://sftp://host/tool") if remote else window._open_file(str(path))
        assert shown == [str(path)]
        system.assert_called_once()
