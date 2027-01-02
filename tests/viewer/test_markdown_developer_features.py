"""Tests for MarkdownPanel developer features: synced Preview|Split|Source view,
CodeViewerWidget+Pygments source view, Pygments fenced-code preview, GFM task lists &
strikethrough, YAML frontmatter card, exact heading line tracking, and HTML/PDF export.
"""
from __future__ import annotations

from pathlib import Path

from atbcmder.core.i18n import change_language
from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
from atbcmder.ui.universal_viewer.markdown_panel import (
    MODE_PREVIEW,
    MODE_SOURCE,
    MODE_SPLIT,
    MarkdownPanel,
)
from atbcmder.ui.universal_viewer.markdown_renderer import (
    extract_yaml_frontmatter,
    render_markdown,
)
from tests.viewer._loading import wait_loaded


SAMPLE_MD = """---
title: Release Notes
author: ATB Team
tags:
  - viewer
  - markdown
---

# Overview

This has ~~deprecated~~ text and `~~literal~~` inline code.

- [x] Finished task
- [ ] Pending task

## Usage

First usage section.

```python
def compute(x: int) -> int:
    # ~~not strikethrough~~
    return x * 2
```

## Usage

Second usage section with identical heading title.

<script>alert('xss')</script>
"""


def test_markdown_renderer_frontmatter_gfm_pygments_and_xss_safety():
    fm, body, offset = extract_yaml_frontmatter(SAMPLE_MD)
    assert offset == 7
    assert ("title", "Release Notes") in fm
    assert ("author", "ATB Team") in fm
    assert ("tags", "viewer, markdown") in fm
    assert body.lstrip().startswith("# Overview")

    rendered = render_markdown(SAMPLE_MD, is_dark=False)
    html = rendered.body_html

    # Frontmatter card rendered and YAML fence not duplicated in body
    assert "frontmatter-card" in html
    assert "Release Notes" in html
    assert "ATB Team" in html

    # GFM strikethrough & task lists
    assert "<del>deprecated</del>" in html
    assert "<del>literal</del>" not in html  # inline code protected
    assert "<del>not strikethrough</del>" not in html  # fenced code protected
    assert 'type="checkbox"' in html
    assert "checked" in html
    assert "☑" in html
    assert "☐" in html

    # Pygments inline syntax color spans inside fenced code block
    assert 'class="language-python"' in html
    assert '<span style="color:' in html

    # XSS sanitizer still blocks active content
    assert "<script" not in html.lower()
    assert "alert(" not in html

    # Exact heading line tracking distinguishes duplicate heading titles
    assert len(rendered.toc_tokens) == 1
    overview = rendered.toc_tokens[0]
    assert overview["name"] == "Overview"
    assert overview["line"] == 9
    children = overview["children"]
    assert len(children) == 2
    assert children[0]["name"] == "Usage"
    assert children[1]["name"] == "Usage"
    assert children[0]["line"] < children[1]["line"]
    # Verify exact 1-based line numbers against raw source
    src_lines = SAMPLE_MD.splitlines()
    assert src_lines[children[0]["line"] - 1] == "## Usage"
    assert src_lines[children[1]["line"] - 1] == "## Usage"


def test_markdown_panel_split_view_scroll_sync_code_source_and_exact_outline(tmp_path: Path, qtbot):
    md_file = tmp_path / "guide.md"
    long_filler = "\n\n".join(f"Paragraph {i} with sample content." for i in range(50))
    md_file.write_text(SAMPLE_MD + "\n" + long_filler, encoding="utf-8")

    panel = MarkdownPanel()
    panel.resize(1000, 600)
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(md_file))
    wait_loaded(panel)

    # Source view is CodeViewerWidget with Markdown PygmentsHighlighter
    assert isinstance(panel.source_edit, CodeViewerWidget)
    assert panel.source_highlighter.document() is panel.source_edit.document()
    assert panel.source_highlighter.current_language in ("markdown", "md")

    # Switch to Split view -> both source and preview visible inside split_view
    panel.set_view_mode(MODE_SPLIT)
    assert panel.view_mode == MODE_SPLIT
    assert panel.stack.currentIndex() == 2
    assert panel.btn_split_mode.isChecked() is True
    assert panel.source_edit.isVisible() is True
    assert panel.browser.isVisible() is True

    # Scroll sync from source to preview in split mode
    src_sb = panel.source_edit.verticalScrollBar()
    dst_sb = panel.browser.verticalScrollBar()
    if src_sb.maximum() > 0 and dst_sb.maximum() > 0:
        src_sb.setValue(src_sb.maximum() // 2)
        assert dst_sb.value() > 0

    # Clicking second duplicate "## Usage" outline item jumps to exact second heading line
    root = panel.outline_tree.invisibleRootItem()
    overview_item = root.child(0)
    second_usage = overview_item.child(1)
    expected_line = second_usage.data(0, 0x0100 + 2)  # UserRole + 2
    assert isinstance(expected_line, int)

    panel.set_view_mode(MODE_SOURCE)
    panel._on_outline_item_clicked(second_usage, 0)
    assert panel.source_edit.textCursor().blockNumber() + 1 == expected_line

    # Switch back to Preview
    panel.set_view_mode(MODE_PREVIEW)
    assert panel.stack.currentIndex() == 0
    assert panel.btn_split_mode.isChecked() is False

    panel.cleanup()


def test_markdown_panel_export_html_and_pdf_and_i18n(tmp_path: Path, qtbot):
    md_file = tmp_path / "export.md"
    md_file.write_text(SAMPLE_MD, encoding="utf-8")

    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.load(str(md_file))
    wait_loaded(panel)

    html_out = tmp_path / "export.html"
    assert panel.export_html(str(html_out)) is True
    exported_html = html_out.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in exported_html
    assert "Release Notes" in exported_html
    assert "<script" not in exported_html.lower()

    pdf_out = tmp_path / "export.pdf"
    assert panel.export_pdf(str(pdf_out)) is True
    assert pdf_out.read_bytes().startswith(b"%PDF")

    try:
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.btn_split_mode.text() == "分屏"
        assert "导出" in panel.btn_export.text()
    finally:
        change_language("en")
        panel.cleanup()
