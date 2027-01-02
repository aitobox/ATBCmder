"""Unit tests for MarkdownPanel and Outline sidebar in Universal Viewer."""
from __future__ import annotations

import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from tests.viewer._loading import wait_loaded


def test_markdown_panel_render_and_toggle(tmp_path, qapp: QApplication):
    md_file = tmp_path / "sample.md"
    content = """# Heading 1

This is a **bold** paragraph with `inline code` and a [link](https://example.com).

| Feature | Supported |
| :--- | :--- |
| Tables | Yes |
| Code | Yes |

```python
def foo():
    return 42
```

> A smart quote.

- Item 1
- Item 2
"""
    md_file.write_text(content, encoding="utf-8")

    panel = MarkdownPanel()
    panel.load(str(md_file))
    wait_loaded(panel)
    assert panel.is_loaded is True

    # Check preview mode by default
    assert panel._is_preview_mode is True
    assert panel.stack.currentIndex() == 0
    plain_text = panel.browser.toPlainText()
    assert "Heading 1" in plain_text
    assert "Tables" in plain_text
    assert "def foo():" in plain_text

    # Check stats label
    assert "lines" in panel.info_label.text()
    assert "words" in panel.info_label.text()
    assert "headings" in panel.info_label.text()

    # Toggle to source mode
    panel._toggle_mode()
    assert panel._is_preview_mode is False
    assert panel.stack.currentIndex() == 1
    assert panel.source_edit.toPlainText() == content

    # Search in source mode
    panel._find_text("def foo", forward=True)
    cursor = panel.source_edit.textCursor()
    assert cursor.hasSelection()
    assert cursor.selectedText() == "def foo"

    # Toggle back to preview mode
    panel._toggle_mode()
    assert panel._is_preview_mode is True
    assert panel.stack.currentIndex() == 0

    panel.cleanup()
    panel.deleteLater()


def test_markdown_outline_sidebar(tmp_path, qapp: QApplication):
    md_file = tmp_path / "doc_with_headings.md"
    content = """# Project Overview

Some general introduction.

## Architecture Design

Deep dive into architecture.

### Storage Engine

Details on storage.

### Networking

Details on networking.

## Deployment Guide

How to deploy.
"""
    md_file.write_text(content, encoding="utf-8")

    panel = MarkdownPanel()
    panel.load(str(md_file))
    wait_loaded(panel)

    # Verify outline tree
    assert not panel.outline_frame.isHidden()
    root = panel.outline_tree.invisibleRootItem()
    assert root.childCount() == 1

    h1_item = root.child(0)
    assert h1_item.text(0) == "Project Overview"
    # Under H1, there are 2 H2 children: Architecture Design, Deployment Guide
    assert h1_item.childCount() == 2

    h2_arch = h1_item.child(0)
    assert h2_arch.text(0) == "Architecture Design"
    # Under Architecture Design, there are 2 H3 children: Storage Engine, Networking
    assert h2_arch.childCount() == 2
    assert h2_arch.child(0).text(0) == "Storage Engine"
    assert h2_arch.child(1).text(0) == "Networking"

    h2_deploy = h1_item.child(1)
    assert h2_deploy.text(0) == "Deployment Guide"

    # Test clicking outline item in preview mode
    panel._on_outline_item_clicked(h2_deploy, 0)

    # Test clicking outline item in source mode
    panel._toggle_mode()
    assert panel._is_preview_mode is False
    panel._on_outline_item_clicked(h2_arch.child(0), 0)
    cursor = panel.source_edit.textCursor()
    line_text = panel.source_edit.document().findBlock(cursor.position()).text()
    assert "Storage Engine" in line_text

    # Test outline filtering
    panel.outline_filter_edit.setText("Deploy")
    assert not h1_item.isHidden()
    assert not h2_deploy.isHidden()
    assert h2_arch.isHidden()

    panel.outline_filter_edit.setText("")
    assert not h2_arch.isHidden()

    # Test toggle outline visibility
    panel.btn_toggle_outline.setChecked(False)
    assert panel.outline_frame.isHidden()

    panel.btn_toggle_outline.setChecked(True)
    assert not panel.outline_frame.isHidden()

    # Verify retranslate_ui runs cleanly
    panel.retranslate_ui()

    panel.cleanup()
    panel.deleteLater()


def test_markdown_no_headings(tmp_path, qapp: QApplication):
    md_file = tmp_path / "no_headings.md"
    content = "Just plain paragraphs.\nNo markdown headers here."
    md_file.write_text(content, encoding="utf-8")

    panel = MarkdownPanel()
    panel.load(str(md_file))
    wait_loaded(panel)

    assert panel.outline_tree.isHidden()
    assert not panel.empty_outline_lbl.isHidden()

    panel.cleanup()
    panel.deleteLater()


def test_dialog_routes_markdown(tmp_path, qapp: QApplication):
    md_file = tmp_path / "README.markdown"
    md_file.write_text("# Hello World\n", encoding="utf-8")

    dlg = UniversalViewerDialog(str(md_file))
    current = dlg.stack.currentWidget()
    assert isinstance(current, MarkdownPanel)
    dlg.close()
    dlg.deleteLater()
