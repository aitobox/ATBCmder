"""Tests for the single file-type registry and its content sniffer."""
from __future__ import annotations

import ast
import codecs
from pathlib import Path

import pytest

from atbcmder.core.file_type_registry import (
    ContentKind,
    EditorKind,
    PanelId,
    is_audio_player_eligible,
    resolve_editor_kind,
    resolve_viewer_panel,
    sniff_bytes,
    sniff_file,
)
from tests._paths import SRC_ROOT

TS_SOURCE = "export const greet = (name: string): string => `hi ${name}`;\n"


def _mpeg_ts(packets: int = 8, packet_size: int = 188) -> bytes:
    packet = bytes([0x47, 0x40, 0x00, 0x10]) + b"\xff" * (packet_size - 4)
    return packet * packets


def test_registry_has_no_qt_or_ui_imports() -> None:
    source = (SRC_ROOT / "atbcmder" / "core" / "file_type_registry.py").read_text("utf-8")
    modules: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    assert not [m for m in modules if m.startswith("PySide6") or ".ui" in m or m.startswith("atbcmder.ui")]


# --- sniffing ---------------------------------------------------------------

@pytest.mark.parametrize("bom,body_codec,encoding", [
    (codecs.BOM_UTF8, "utf-8", "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16-le", "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16-be", "utf-16"),
    (codecs.BOM_UTF32_LE, "utf-32-le", "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32-be", "utf-32"),
])
def test_bom_text_is_text_not_binary(bom: bytes, body_codec: str, encoding: str) -> None:
    result = sniff_bytes(bom + "line one\r\nline two\r\n".encode(body_codec))
    assert result.kind is ContentKind.TEXT
    assert result.encoding == encoding


def test_bomless_utf16_le_is_text() -> None:
    result = sniff_bytes("hello world\nsecond line\n".encode("utf-16-le"))
    assert result.kind is ContentKind.TEXT
    assert result.encoding == "utf-16-le"


@pytest.mark.parametrize("head,kind", [
    (b"%PDF-1.7\n", ContentKind.PDF),
    (b"SQLite format 3\x00" + b"\x00" * 16, ContentKind.SQLITE),
    (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", ContentKind.IMAGE),
    (b"\xff\xd8\xff\xe0\x00\x10JFIF", ContentKind.IMAGE),
    (b"RIFF\x00\x00\x00\x00WEBPVP8 ", ContentKind.IMAGE),
    (b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00", ContentKind.IMAGE),
    (b"PK\x03\x04\x14\x00", ContentKind.ARCHIVE),
    (b"\x1f\x8b\x08\x00", ContentKind.ARCHIVE),
    (b"7z\xbc\xaf\x27\x1c\x00\x04", ContentKind.ARCHIVE),
    (b"\x7fELF\x02\x01\x01\x00", ContentKind.EXECUTABLE),
    (b"\xcf\xfa\xed\xfe\x07\x00\x00\x01", ContentKind.EXECUTABLE),
    (b"#!/bin/sh\necho hi\n", ContentKind.TEXT),
    (b"", ContentKind.EMPTY),
    (b"DATA\x00\x01\x02\x03\xff", ContentKind.BINARY),
])
def test_magic_bytes(head: bytes, kind: ContentKind) -> None:
    assert sniff_bytes(head).kind is kind


def test_mpeg_ts_sync_cadence() -> None:
    assert sniff_bytes(_mpeg_ts()).kind is ContentKind.MPEG_TS
    # 192-byte M2TS packets carry a 4-byte timestamp before the sync byte.
    m2ts = (b"\x00\x00\x00\x00" + _mpeg_ts(1)) * 8
    assert sniff_bytes(m2ts).kind is ContentKind.MPEG_TS


def test_text_starting_with_g_is_not_mpeg_ts() -> None:
    assert sniff_bytes(b"Generated file\n" * 50).kind is ContentKind.TEXT


def test_utf8_cut_mid_character_is_still_text() -> None:
    data = ("中文" * 3000).encode("utf-8")[:8191]
    assert sniff_bytes(data).kind is ContentKind.TEXT


def test_sniff_file_missing_returns_none(tmp_path: Path) -> None:
    assert sniff_file(str(tmp_path / "missing")) is None
    assert sniff_file(str(tmp_path)) is None


# --- viewer routing -----------------------------------------------------------

def test_typescript_source_opens_as_text(tmp_path: Path) -> None:
    src = tmp_path / "app.ts"
    src.write_text(TS_SOURCE, encoding="utf-8")
    res = resolve_viewer_panel(str(src))
    assert res.panel is PanelId.TEXT and res.viewable


def test_mpeg_ts_opens_in_media_panel(tmp_path: Path) -> None:
    clip = tmp_path / "clip.ts"
    clip.write_bytes(_mpeg_ts())
    assert resolve_viewer_panel(str(clip)).panel is PanelId.MEDIA


def test_ts_without_sniffing_defaults_to_text() -> None:
    assert resolve_viewer_panel("/nonexistent/app.ts", sniff=False).panel is PanelId.TEXT


def test_utf16_text_with_unknown_extension_is_viewable(tmp_path: Path) -> None:
    f = tmp_path / "notes.dat"
    f.write_bytes(codecs.BOM_UTF16_LE + "hello\r\nworld\r\n".encode("utf-16-le"))
    res = resolve_viewer_panel(str(f))
    assert res.panel is PanelId.TEXT and res.viewable


def test_extensionless_binary_not_viewable_but_script_is(tmp_path: Path) -> None:
    macho = tmp_path / "tool"
    macho.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 64)
    assert resolve_viewer_panel(str(macho)).viewable is False

    script = tmp_path / "run"
    script.write_text("#!/usr/bin/env python3\nprint('hi')\n", encoding="utf-8")
    assert resolve_viewer_panel(str(script)).viewable is True


def test_extensionless_pdf_routes_by_content(tmp_path: Path) -> None:
    f = tmp_path / "download"
    f.write_bytes(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    assert resolve_viewer_panel(str(f)).panel is PanelId.PDF


@pytest.mark.parametrize("name,panel", [
    ("sheet.xlsx", PanelId.SPREADSHEET),
    ("deck.pptx", PanelId.PRESENTATION),
    ("font.ttf", PanelId.FONT),
    ("db.sqlite", PanelId.SQLITE),
    ("nb.ipynb", PanelId.NOTEBOOK),
    ("a.zip", PanelId.ARCHIVE),
    ("book.epub", PanelId.EPUB),
    ("mail.eml", PanelId.EMAIL),
    ("README.md", PanelId.MARKDOWN),
    ("PHOTO.JPG", PanelId.IMAGE),
])
def test_rich_formats_resolve_to_dedicated_panels(name: str, panel: PanelId) -> None:
    res = resolve_viewer_panel(f"/nonexistent/{name}")
    assert res.panel is panel and res.viewable


@pytest.mark.parametrize("name", ["disk.iso", "pkg.cab", "data.cpio", "app.dmg", "lib.dylib"])
def test_unsupported_archives_and_binaries_not_viewable(name: str) -> None:
    assert resolve_viewer_panel(f"/nonexistent/{name}").viewable is False


def test_uppercase_r_is_text() -> None:
    assert resolve_viewer_panel("/nonexistent/analysis.R").panel is PanelId.TEXT
    assert resolve_editor_kind("/nonexistent/analysis.R") is EditorKind.TEXT


# --- editor routing -----------------------------------------------------------

@pytest.mark.parametrize("name,kind", [
    ("main.py", EditorKind.TEXT),
    ("app.ts", EditorKind.TEXT),
    ("icon.svg", EditorKind.TEXT),
    ("Makefile", EditorKind.TEXT),
    ("photo.png", EditorKind.IMAGE),
    ("doc.pdf", EditorKind.EXTERNAL_ONLY),
    ("sheet.xlsx", EditorKind.OFFICE),
    ("sheet.numbers", EditorKind.EXTERNAL_ONLY),
    ("setup.exe", EditorKind.EXTERNAL_ONLY),
])
def test_editor_kind_by_name(name: str, kind: EditorKind) -> None:
    assert resolve_editor_kind(f"/nonexistent/{name}") is kind


def test_editor_kind_sniffs_extensionless(tmp_path: Path) -> None:
    binary = tmp_path / "a.out"
    binary.write_bytes(b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 32)
    assert resolve_editor_kind(str(binary)) is EditorKind.EXTERNAL_ONLY

    noext = tmp_path / "tool"
    noext.write_bytes(b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 32)
    assert resolve_editor_kind(str(noext)) is EditorKind.EXTERNAL_ONLY

    script = tmp_path / "deploy"
    script.write_text("#!/bin/bash\necho ok\n", encoding="utf-8")
    assert resolve_editor_kind(str(script)) is EditorKind.TEXT

    assert resolve_editor_kind(str(tmp_path / "new_file")) is EditorKind.TEXT


def test_audio_player_eligibility() -> None:
    assert is_audio_player_eligible("/x/song.FLAC")
    assert not is_audio_player_eligible("/x/movie.mp4")
    assert not is_audio_player_eligible("/x/app.ts")


# --- parity: Enter / F3 / F4 / Quick View ------------------------------------

@pytest.mark.parametrize("name", [
    "sheet.xlsx", "deck.pptx", "font.ttf", "db.sqlite", "nb.ipynb", "a.zip", "app.ts", "notes.txt",
])
def test_enter_f3_and_quick_view_agree(name: str) -> None:
    from atbcmder.core.external_app_finder import is_builtin_viewable
    from atbcmder.core.file_type_detector import is_viewer_supported

    path = f"/nonexistent/{name}"
    assert is_viewer_supported(path) is True
    assert is_builtin_viewable(path) is True
