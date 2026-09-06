"""Unit tests for NotebookPanel in Universal Viewer."""
from __future__ import annotations

import json
import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.notebook_panel import NotebookPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_notebook_panel_render(tmp_path, qapp: QApplication):
    nb_file = tmp_path / "sample.ipynb"
    nb_data = {
        "cells": [
            {
                "cell_type": "markdown",
                "source": ["# Analysis Report\n", "This is an introductory note."],
            },
            {
                "cell_type": "code",
                "execution_count": 1,
                "source": ["import math\n", "print(math.pi)"],
                "outputs": [
                    {
                        "output_type": "stream",
                        "name": "stdout",
                        "text": ["3.141592653589793\n"],
                    }
                ],
            },
            {
                "cell_type": "code",
                "execution_count": 2,
                "source": ["# Plot chart"],
                "outputs": [
                    {
                        "output_type": "display_data",
                        "data": {
                            "image/png": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
                            "text/plain": ["<Figure size 640x480>"],
                        },
                    }
                ],
            },
            {
                "cell_type": "code",
                "execution_count": 3,
                "source": ["raise ValueError('oops')"],
                "outputs": [
                    {
                        "output_type": "error",
                        "ename": "ValueError",
                        "evalue": "oops",
                        "traceback": ["\x1b[0;31mValueError: oops\x1b[0m"],
                    }
                ],
            },
        ],
        "metadata": {
            "language_info": {"name": "python"},
            "kernelspec": {"display_name": "Python 3.12"},
        },
        "nbformat": 4,
        "nbformat_minor": 2,
    }
    nb_file.write_text(json.dumps(nb_data), encoding="utf-8")

    panel = NotebookPanel()
    panel.load(str(nb_file))
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    assert panel.kernel_badge.text() == "Python 3.12"
    assert "4 cells" in panel.stats_label.text()
    assert "3 code" in panel.stats_label.text()
    assert "1 markdown" in panel.stats_label.text()

    plain_text = panel.browser.toPlainText()
    assert "Analysis Report" in plain_text
    assert "3.141592" in plain_text
    assert "ValueError: oops" in plain_text

    # Search in notebook
    panel._find_text("math.pi", forward=True)
    assert panel.browser.textCursor().hasSelection()
    assert panel.browser.textCursor().selectedText() == "math.pi"

    panel.cleanup()
    panel.deleteLater()


def test_notebook_corrupt_or_empty(tmp_path, qapp: QApplication):
    empty_nb = tmp_path / "empty.ipynb"
    empty_nb.write_text("", encoding="utf-8")

    panel = NotebookPanel()
    panel.load(str(empty_nb))
    assert not panel.error_banner.isHidden()

    corrupt_nb = tmp_path / "corrupt.ipynb"
    corrupt_nb.write_text("{ not json ", encoding="utf-8")
    panel.load(str(corrupt_nb))
    assert not panel.error_banner.isHidden()

    panel.cleanup()
    panel.deleteLater()


def test_dialog_routes_notebook(tmp_path, qapp: QApplication):
    nb_file = tmp_path / "test.ipynb"
    nb_file.write_text('{"cells": [], "metadata": {}}', encoding="utf-8")

    dlg = UniversalViewerDialog(str(nb_file))
    assert isinstance(dlg.stack.currentWidget(), NotebookPanel)
    dlg.close()
    dlg.deleteLater()


def test_notebook_raw_cells_svg_multiline_and_zoom(tmp_path, qapp: QApplication):
    nb_file = tmp_path / "extended.ipynb"
    nb_data = {
        "cells": [
            {
                "cell_type": "raw",
                "source": ["RAW METADATA BLOCK\n"],
            },
            {
                "cell_type": "code",
                "execution_count": 1,
                "source": ["plot_svg()"],
                "outputs": [
                    {
                        "output_type": "display_data",
                        "data": {
                            "image/svg+xml": ["<svg width='100' height='100'><circle cx='50' cy='50' r='40'/></svg>"],
                        },
                    },
                    {
                        "output_type": "display_data",
                        "data": {
                            "image/png": ["iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ", "AAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="],
                        },
                    },
                ],
            },
        ],
        "metadata": {
            "language_info": {"name": "python"},
        },
    }
    nb_file.write_text(json.dumps(nb_data), encoding="utf-8")

    panel = NotebookPanel()
    panel.load(str(nb_file))
    assert panel.is_loaded is True

    html_content = panel.browser.toHtml()
    assert "RAW METADATA BLOCK" in html_content
    assert "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==" in html_content
    assert "image/svg+xml" in html_content

    # Test zoom and retranslate
    panel.zoom_in()
    panel.zoom_out()
    panel.reset_zoom()
    panel.retranslate_ui()

    panel.cleanup()
    panel.deleteLater()
