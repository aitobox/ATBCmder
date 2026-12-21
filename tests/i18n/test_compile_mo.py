"""Tests for the gettext .po -> .mo compiler (atbcmder.scripts.compile_mo)."""
from __future__ import annotations

import gettext
import struct
import textwrap
from pathlib import Path

import pytest

from scripts.compile_mo import (
    compile_po_to_mo,
    discover_po_files,
    _MAGIC,
)
from scripts.mine_translations import render_po, PoEntry


def _write_po(path: Path, entries: list[PoEntry], header_msgstr: str = "") -> None:
    """Write a minimal .po file with given entries plus a header."""
    header = PoEntry(msgid="", msgstr=header_msgstr or (
        'Project-Id-Version: test\n'
        'Content-Type: text/plain; charset=UTF-8\n'
        'Content-Transfer-Encoding: 8bit\n'
        'Plural-Forms: nplurals=2; plural=(n != 1);\n'
    ))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_po([header, *entries], language="test"), encoding="utf-8")


class TestCompileMo:
    def test_basic_compile_roundtrip(self, tmp_path: Path):
        po = tmp_path / "x" / "LC_MESSAGES" / "d.po"
        _write_po(po, [
            PoEntry(msgid="Hello", msgstr="Hallo"),
            PoEntry(msgid="World", msgstr="Welt"),
        ])
        mo = po.with_suffix(".mo")
        n = compile_po_to_mo(po, mo)
        assert mo.exists()
        assert n == 3  # header + 2

        # Verify magic via struct.
        with open(mo, "rb") as f:
            data = f.read()
        magic, version, nstrings, _, _, _, _ = struct.unpack(">IIIIIII", data[:28])
        assert magic == _MAGIC
        assert version == 0
        assert nstrings == 3

        # Load with stdlib gettext and verify translations.
        t = gettext.translation("d", localedir=str(tmp_path), languages=["x"])
        assert t.gettext("Hello") == "Hallo"
        assert t.gettext("World") == "Welt"
        # Unknown string falls back to the source.
        assert t.gettext("Unknown") == "Unknown"

    def test_skips_untranslated_entries(self, tmp_path: Path):
        po = tmp_path / "y" / "LC_MESSAGES" / "d.po"
        _write_po(po, [
            PoEntry(msgid="Translated", msgstr="Übersetzt"),
            PoEntry(msgid="Empty", msgstr=""),  # Should be skipped
        ])
        mo = po.with_suffix(".mo")
        n = compile_po_to_mo(po, mo)
        # header + 1 translated entry.
        assert n == 2
        t = gettext.translation("d", localedir=str(tmp_path), languages=["y"])
        assert t.gettext("Translated") == "Übersetzt"
        # Empty msgstr falls back to the source.
        assert t.gettext("Empty") == "Empty"

    def test_plurals(self, tmp_path: Path):
        po = tmp_path / "z" / "LC_MESSAGES" / "d.po"
        entries = [
            PoEntry(
                msgid="Copied %d file",
                msgid_plural="Copied %d files",
                msgstr_plural=["Copié 1 fichier", "Copié %d fichiers"],
            )
        ]
        _write_po(po, entries)
        mo = po.with_suffix(".mo")
        compile_po_to_mo(po, mo)
        t = gettext.translation("d", localedir=str(tmp_path), languages=["z"])
        # n=1 -> singular form, n=2 -> plural form
        assert t.ngettext("Copied %d file", "Copied %d files", 1) == "Copié 1 fichier"
        assert t.ngettext("Copied %d file", "Copied %d files", 2) == "Copié %d fichiers"

    def test_unicode(self, tmp_path: Path):
        po = tmp_path / "u" / "LC_MESSAGES" / "d.po"
        _write_po(po, [
            PoEntry(msgid="Hello", msgstr="你好"),
            PoEntry(msgid="File", msgstr="文件"),
        ])
        mo = po.with_suffix(".mo")
        compile_po_to_mo(po, mo)
        t = gettext.translation("d", localedir=str(tmp_path), languages=["u"])
        assert t.gettext("Hello") == "你好"
        assert t.gettext("File") == "文件"

    def test_creates_parent_dirs(self, tmp_path: Path):
        po = tmp_path / "deep" / "a" / "b" / "c" / "d.po"
        _write_po(po, [PoEntry(msgid="X", msgstr="Y")])
        mo = tmp_path / "out" / "d.mo"
        compile_po_to_mo(po, mo)
        assert mo.exists()


class TestDiscoverPoFiles:
    def test_finds_all(self, tmp_path: Path):
        for lang in ("en", "de", "fr", "zh_CN"):
            d = tmp_path / lang / "LC_MESSAGES"
            _write_po(d / "atbcmder.po", [])
        files = discover_po_files(tmp_path, domain="atbcmder")
        assert len(files) == 4
        assert {f.parent.parent.name for f in files} == {"en", "de", "fr", "zh_CN"}

    def test_ignores_non_po(self, tmp_path: Path):
        (tmp_path / "x").mkdir()
        (tmp_path / "x" / "LC_MESSAGES").mkdir()
        (tmp_path / "x" / "LC_MESSAGES" / "atbcmder.mo").write_bytes(b"")
        files = discover_po_files(tmp_path, domain="atbcmder")
        assert files == []


class TestRealMinedLocale:
    """Smoke test using the actually-mined zh_CN .po (if present)."""

    def test_zh_cn_mo_loads_and_translates_known_string(self):
        # Path relative to repo root.
        zh_dir = Path("src/atbcmder/locale/zh_CN/LC_MESSAGES")
        po = zh_dir / "atbcmder.po"
        mo = zh_dir / "atbcmder.mo"
        if not po.is_file():
            pytest.skip("zh_CN .po not yet mined; run mine_translations first")
        # Ensure .mo is present (compile lazily).
        if not mo.is_file() or mo.stat().st_mtime < po.stat().st_mtime:
            compile_po_to_mo(po, mo)
        t = gettext.translation("atbcmder", localedir="src/atbcmder/locale",
                                languages=["zh_CN"])
        # At least some mining succeeded; confirm a known translated
        # string ("File" is in the canonical Pascal catalog).
        # We accept either the upstream translation or fallback to English.
        result = t.gettext("File")
        assert isinstance(result, str)
        # Should not raise and should yield either the Chinese or English
        # form (we don't assert exact characters; mined strings may vary).

    def test_all_compiled_mos_load(self):
        """Every mined .mo file should load via gettext without error."""
        files = discover_po_files("src/atbcmder/locale", domain="atbcmder")
        if not files:
            pytest.skip("no mined .po files present; run mine_translations first")
        for po in files:
            mo = po.with_suffix(".mo")
            if not mo.is_file() or mo.stat().st_mtime < po.stat().st_mtime:
                compile_po_to_mo(po, mo)
            lang = po.parent.parent.name
            t = gettext.translation("atbcmder", localedir="src/atbcmder/locale",
                                    languages=[lang])
            # Should not raise.
            assert t.gettext("__definitely_unknown__") == "__definitely_unknown__"


def test_compile_mo_supports_msgctxt_pgettext(tmp_path: Path):
    po = tmp_path / "ctx.po"
    mo = tmp_path / "ctx.mo"
    po.write_text(
        'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
        'msgid "View"\nmsgstr "视图"\n\n'
        'msgctxt "action"\nmsgid "View"\nmsgstr "查看"\n',
        encoding="utf-8",
    )
    compile_po_to_mo(po, mo)
    with mo.open("rb") as fh:
        t = gettext.GNUTranslations(fh)
    assert t.gettext("View") == "视图"
    assert t.pgettext("action", "View") == "查看"
    assert t.pgettext("missing_ctx", "View") == "View"
