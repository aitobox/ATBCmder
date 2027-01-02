"""reStructuredText files in the Markdown viewer."""
from __future__ import annotations

import sys

import pytest

from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.panel_job import JobCancelled
from atbcmder.ui.universal_viewer.rst_renderer import render_rst
from tests.viewer._loading import wait_loaded

pytest.importorskip("docutils")
SOURCE = """Title
=====

See :ref:`the guide <guide>` and :kbd:`Ctrl` and ``lit``.

Part *one*
----------

.. code-block:: python

   print("x")

.. toctree::

   intro

.. danger:: Hot

Other
=====

:math:`x^2`
"""


def test_headings_code_and_notes():
    rendered = render_rst(SOURCE, is_dark=False)
    title, other = rendered.toc_tokens
    assert (title["name"], title["line"], title["level"]) == ("Title", 1, 1)
    assert (title["children"][0]["name"], title["children"][0]["line"]) == ("Part one", 6)
    assert other["id"] == "other" and '<h2 id="part-one">' in rendered.body_html
    assert 'class="codehilite"' in rendered.body_html and "callout-caution" in rendered.body_html
    assert "<sup>2</sup>" in rendered.body_html


def test_markup_of_other_tools_stays_readable():
    body = render_rst(SOURCE, is_dark=False).body_html
    assert "the guide" in body and ":ref:" not in body and ":kbd:" not in body
    assert "toctree" in body and "intro" in body


def test_nothing_outside_the_text_is_used(tmp_path, monkeypatch):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "docutils.conf").write_text("[general]\nfile_insertion_enabled: yes\nraw_enabled: yes\n")
    body = render_rst(f"""
.. include:: {secret}

.. raw:: html

   <script>alert(1)</script>

.. raw:: html
   :file: {secret}

.. csv-table::
   :file: {secret}

.. literalinclude:: {secret}

`click <javascript:alert(1)>`_
""", is_dark=False).body_html
    assert "TOP SECRET" not in body and "<script" not in body and "javascript:" not in body


def test_rendering_can_be_cancelled():
    calls = []

    def check() -> None:
        calls.append(1)
        if len(calls) > 5:
            raise JobCancelled

    with pytest.raises(JobCancelled):
        render_rst("a paragraph\n\n" * 500, is_dark=False, check=check)
    assert len(calls) == 6


@pytest.mark.parametrize("source", ["", "=====", "Title\n==\n\n* a\n b\n", "\x00\x01", ".. |x| image::", "`a", "- " * 800])
def test_damaged_files_still_render(source):
    render_rst(source, is_dark=True)


def test_panel_shows_outline_and_source(qapp, tmp_path):
    path = tmp_path / "index.rst"
    path.write_text(SOURCE, encoding="utf-8")
    assert panel_class_for_file(str(path)) is MarkdownPanel
    panel = MarkdownPanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert "Title" in panel.browser.toPlainText() and panel.outline_tree.topLevelItemCount() == 2
    panel.cleanup()


def test_without_the_library_the_text_is_shown(monkeypatch):
    for name in [name for name in sys.modules if name.partition(".")[0] == "docutils"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "docutils", None)
    body = render_rst(SOURCE, is_dark=False).body_html
    assert "docutils" in body and "Part *one*" in body
