"""Tests for the i18n string extraction tool (atbcmder.scripts.extract_strings)."""
from __future__ import annotations

import os
import textwrap
from pathlib import Path

import pytest

from scripts.extract_strings import (
    extract,
    extract_into_pot,
    render_pot,
    _po_escape,
    _find_page_title_attrs,
)


@pytest.fixture
def sample_source(tmp_path: Path) -> Path:
    """A small fake source tree with tr()/ntr() usage to extract from."""
    src = tmp_path / "app"
    src.mkdir()
    (src / "__init__.py").write_text("")
    (src / "a.py").write_text(
        textwrap.dedent(
            '''
            from core import tr, ntr

            def hello():
                print(tr("Hello, world!"))
                print(tr("Goodbye &World"))
                # plural form
                msg = ntr("Copied %d file", "Copied %d files", count)
            '''
        )
    )
    (src / "b.py").write_text(
        textwrap.dedent(
            '''
            from core import tr

            def x():
                # Reuse of same msgid should merge locations
                print(tr("Hello, world!"))
                # Non-constant: should be skipped with a warning.
                print(tr(build_dynamic()))
            '''
        )
    )
    # Should be skipped: in scripts/
    (src / "scripts").mkdir()
    (src / "scripts" / "ignored.py").write_text('from core import tr\nprint(tr("IGNORE_ME"))\n')
    # Page-title-style class constants to be picked up by the page-title pass.
    (src / "page.py").write_text(
        textwrap.dedent(
            '''
            class FooPage:
                page_title = "My Page"
                page_category = "Tools"

            # Non-class assignments of the same name should NOT be collected.
            page_title = "Not in a class"
            '''
        )
    )
    return src


class TestExtract:
    def test_collects_tr_calls(self, sample_source: Path):
        entries = extract(sample_source, skip_dirs=("scripts",))
        assert "Hello, world!" in entries
        assert "Goodbye &World" in entries
        assert "Copied %d file" in entries
        # scripts/ file ignored
        assert "IGNORE_ME" not in entries

    def test_merges_locations(self, sample_source: Path):
        entries = extract(sample_source, skip_dirs=("scripts",))
        hello = entries["Hello, world!"]
        # Should appear in both a.py and b.py
        paths = {p for p, _ in hello.locations}
        assert (str(sample_source / "a.py")) in paths
        assert (str(sample_source / "b.py")) in paths
        assert len(hello.locations) == 2

    def test_plural_form_recorded(self, sample_source: Path):
        entries = extract(sample_source, skip_dirs=("scripts",))
        ntr_entry = entries["Copied %d file"]
        assert ntr_entry.plural == "Copied %d files"

    def test_skips_non_constant_args(self, sample_source: Path, capsys):
        entries = extract(sample_source, skip_dirs=("scripts",))
        # No entry should be created for the dynamic tr() call.
        # 'Hello, world!' and 'Goodbye &World' are the only tr strings.
        assert "Copied %d files" not in entries  # plural isn't a separate entry
        captured = capsys.readouterr()
        assert "not a constant string literal" in captured.err

    def test_skip_dirs(self, sample_source: Path):
        # If we DO NOT skip scripts, the IGNORE_ME string should be present.
        entries = extract(sample_source, skip_dirs=())
        assert "IGNORE_ME" in entries

    def test_page_title_class_attrs_collected(self, sample_source: Path):
        entries = extract(sample_source, skip_dirs=("scripts",))
        # Class-level page_title/page_category string constants are collected.
        assert "My Page" in entries
        assert "Tools" in entries
        # Non-class assignment of the same name is NOT picked up.
        assert "Not in a class" not in entries

    def test_annassign_page_title_collected(self, tmp_path: Path):
        src = tmp_path / "ann.py"
        src.write_text(
            textwrap.dedent(
                '''
                class P:
                    page_title: str = "Annotated Title"
                '''
            )
        )
        import ast as _ast
        tree = _ast.parse(src.read_text())
        sink: dict = {}
        _find_page_title_attrs(tree, str(src), sink)
        assert "Annotated Title" in sink

    def test_i18n_dynamic_directive_suppresses_warning(self, tmp_path: Path, capsys):
        from scripts.extract_strings import extract
        src = tmp_path / "app_dyn"
        src.mkdir()
        (src / "__init__.py").write_text("")
        (src / "d.py").write_text(
            textwrap.dedent(
                '''
                from core import tr

                def x(title):
                    # The msgid comes from elsewhere (page_title attribute).
                    print(tr(title))  # i18n: dynamic
                '''
            )
        )
        entries = extract(src, skip_dirs=())
        # Nothing was extracted; the call was deliberately skipped.
        assert entries == {}
        captured = capsys.readouterr()
        # No warning should be emitted when the directive is present.
        assert "not a constant string literal" not in captured.err


class TestPoEscape:
    def test_basic_escaping(self):
        assert _po_escape("Hello") == "Hello"
        assert _po_escape('He said "hi"') == 'He said \\"hi\\"'
        assert _po_escape("back\\slash") == "back\\\\slash"
        assert _po_escape("line\nbreak") == "line\\nbreak"


class TestRenderPot:
    def test_header_present(self, sample_source: Path):
        entries = extract(sample_source, skip_dirs=("scripts",))
        text = render_pot(entries)
        assert 'msgid ""' in text
        assert 'msgstr ""' in text
        assert "Project-Id-Version: atbcmder" in text
        assert "Content-Type: text/plain; charset=UTF-8" in text

    def test_entry_blocks(self, sample_source: Path):
        entries = extract(sample_source, skip_dirs=("scripts",))
        text = render_pot(entries)
        # Each msgid appears with surrounding blank lines.
        assert 'msgid "Hello, world!"' in text
        assert 'msgid "Goodbye &World"' in text
        # Plural entry uses msgid_plural + msgstr[0]/msgstr[1]
        assert 'msgid "Copied %d file"' in text
        assert 'msgid_plural "Copied %d files"' in text
        assert 'msgstr[0] ""' in text
        assert 'msgstr[1] ""' in text

    def test_location_lines(self, sample_source: Path):
        entries = extract(sample_source, skip_dirs=("scripts",))
        text = render_pot(entries)
        a_py = str(sample_source / "a.py")
        b_py = str(sample_source / "b.py")
        assert f"#: {a_py}:" in text
        assert f"#: {b_py}:" in text


class TestExtractIntoPot:
    def test_writes_file(self, tmp_path: Path, sample_source: Path):
        out = tmp_path / "out" / "messages.pot"
        count = extract_into_pot(str(sample_source), str(out), skip_dirs=("scripts",))
        assert out.exists()
        text = out.read_text(encoding="utf-8")
        assert "Hello, world!" in text
        assert count >= 3
        # Header present (first lines)
        assert "Project-Id-Version" in text

    def test_creates_locale_dir(self, tmp_path: Path, sample_source: Path):
        out = tmp_path / "deep" / "nested" / "atbcmder.pot"
        extract_into_pot(str(sample_source), str(out), skip_dirs=("scripts",))
        assert out.exists()


def test_ptr_context_extraction_and_render(tmp_path: Path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "sample.py").write_text(
        'x = ptr("action", "View")\ny = tr("View")\n',
        encoding="utf-8",
    )
    entries = extract(src, skip_dirs=())
    assert "action\x04View" in entries
    assert "View" in entries
    assert entries["action\x04View"].msgctxt == "action"
    assert entries["action\x04View"].msgid == "View"
    pot = render_pot(entries)
    assert 'msgctxt "action"\nmsgid "View"\nmsgstr ""' in pot
