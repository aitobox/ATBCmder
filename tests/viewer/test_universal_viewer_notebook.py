"""Unit tests for NotebookPanel and notebook_helpers in Universal Viewer."""
from __future__ import annotations

import json
import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QImage, QTextDocument
from PySide6.QtWidgets import QApplication

from atbcmder.core.i18n import change_language
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.notebook_helpers import (
    ansi_to_html,
    get_pygments_css,
    rasterize_svg_to_image,
)
from atbcmder.ui.universal_viewer.notebook_panel import NotebookPanel

PNG_1PX = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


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
                            "image/png": PNG_1PX,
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

    # ANSI color span preserved in traceback HTML
    assert "color:" in (panel._last_cards_html or "")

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


def test_notebook_raw_cells_rasterized_svg_multiline_and_zoom(tmp_path, qapp: QApplication):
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
                            "image/svg+xml": [
                                "<svg xmlns='http://www.w3.org/2000/svg' width='100' height='100'>"
                                "<circle cx='50' cy='50' r='40' fill='blue'/></svg>"
                            ],
                        },
                    },
                    {
                        "output_type": "display_data",
                        "data": {
                            "image/png": [PNG_1PX[:40], PNG_1PX[40:]],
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

    cards_html = panel._last_cards_html or ""
    assert "RAW METADATA BLOCK" in cards_html
    assert f"data:image/png;base64,{PNG_1PX}" in cards_html
    assert "cid:nb-svg-0" in cards_html

    # SVG output must be rasterized into QTextDocument as a real QImage resource
    res = panel.browser.document().resource(
        QTextDocument.ResourceType.ImageResource,
        QUrl("cid:nb-svg-0"),
    )
    assert isinstance(res, QImage)
    assert not res.isNull()
    assert res.width() == 100
    assert res.height() == 100

    panel.zoom_in()
    panel.zoom_out()
    panel.reset_zoom()
    panel.retranslate_ui()

    panel.cleanup()
    panel.deleteLater()


def test_notebook_ansi_pygments_and_svg_helpers(qapp: QApplication):
    # ANSI 16-color, bold, 256-color, RGB, and XSS escaping
    colored = ansi_to_html("\x1b[1;31mError\x1b[0m \x1b[38;5;196m256\x1b[0m \x1b[38;2;10;20;30mRGB\x1b[0m <script>x</script>")
    assert "font-weight: 700" in colored
    assert "#cf222e" in colored
    assert "#ff0000" in colored
    assert "#0a141e" in colored
    assert "&lt;script&gt;" in colored
    assert "<script>" not in colored

    # Full Pygments CSS defs for both light and dark modes
    light_css = get_pygments_css(False)
    dark_css = get_pygments_css(True)
    assert ".highlight .k" in light_css and len(light_css) > 1000
    assert ".highlight .k" in dark_css and len(dark_css) > 1000

    # SVG rasterizer handles valid & invalid SVGs gracefully
    img = rasterize_svg_to_image(b"<svg xmlns='http://www.w3.org/2000/svg' width='64' height='32'><rect width='64' height='32'/></svg>")
    assert img is not None and not img.isNull() and img.width() == 64 and img.height() == 32
    assert rasterize_svg_to_image(b"not svg") is None


def test_notebook_stderr_attachments_outline_toggles_and_exports(tmp_path, qtbot):
    nb_file = tmp_path / "features.ipynb"
    svg_att = "<svg xmlns='http://www.w3.org/2000/svg' width='40' height='40'><rect width='40' height='40' fill='red'/></svg>"
    nb_data = {
        "cells": [
            {
                "cell_type": "markdown",
                "source": [
                    "# Section One\n\n",
                    "![png](attachment:pic.png)\n\n",
                    "![vec](attachment:vec.svg)\n",
                ],
                "attachments": {
                    "pic.png": {"image/png": PNG_1PX},
                    "vec.svg": {"image/svg+xml": svg_att},
                },
            },
            {
                "cell_type": "code",
                "execution_count": 7,
                "source": ["def compute():\n    return 42\n"],
                "outputs": [
                    {"output_type": "stream", "name": "stdout", "text": "stdout-msg\n"},
                    {"output_type": "stream", "name": "stderr", "text": "stderr-warning\n"},
                ],
            },
        ],
        "metadata": {
            "language_info": {"name": "python"},
            "kernelspec": {"display_name": "Python 3"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    nb_file.write_text(json.dumps(nb_data), encoding="utf-8")

    panel = NotebookPanel()
    qtbot.addWidget(panel)
    panel.load(str(nb_file))

    cards = panel._last_cards_html or ""
    # Distinct stderr vs stdout CSS classes
    assert 'class="output-stream"' in cards
    assert 'class="output-stderr"' in cards
    assert "stderr-warning" in cards

    # Cell attachments resolved and registered in QTextDocument
    assert "cid:nb-att-0" in cards
    assert "cid:nb-svg-0" in cards
    att_png = panel.browser.document().resource(QTextDocument.ResourceType.ImageResource, QUrl("cid:nb-att-0"))
    att_svg = panel.browser.document().resource(QTextDocument.ResourceType.ImageResource, QUrl("cid:nb-svg-0"))
    assert isinstance(att_png, QImage) and not att_png.isNull()
    assert isinstance(att_svg, QImage) and not att_svg.isNull()

    # Cell outline sidebar lists heading and code cell
    assert panel.outline_tree.topLevelItemCount() == 2
    assert "Section One" in panel.outline_tree.topLevelItem(0).text(0)
    assert "In [7]: def compute():" in panel.outline_tree.topLevelItem(1).text(0)
    # Clicking outline item jumps to anchor without error
    panel._on_outline_item_clicked(panel.outline_tree.topLevelItem(1), 0)

    # Toggle Code off hides code inputs while preserving outputs
    panel.set_show_code(False)
    assert "def compute" not in panel.browser.toPlainText()
    assert "stdout-msg" in panel.browser.toPlainText()

    # Toggle Outputs off hides outputs while restoring code
    panel.set_show_code(True)
    panel.set_show_outputs(False)
    assert "def compute" in panel.browser.toPlainText()
    assert "stdout-msg" not in panel.browser.toPlainText()
    panel.set_show_outputs(True)

    # Export .py
    py_out = tmp_path / "exported.py"
    assert panel.export_to_python(str(py_out)) is True
    py_text = py_out.read_text(encoding="utf-8")
    assert "# %% [markdown]" in py_text
    assert "# # Section One" in py_text
    assert "def compute():" in py_text

    # Export .html (self-contained with inlined data URIs)
    html_out = tmp_path / "exported.html"
    assert panel.export_to_html(str(html_out)) is True
    html_text = html_out.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html_text
    assert "data:image/png;base64," in html_text
    assert "data:image/svg+xml;base64," in html_text
    assert ".highlight" in html_text

    panel.cleanup()


def test_notebook_panel_async_load_and_i18n(tmp_path, qtbot):
    nb_file = tmp_path / "async.ipynb"
    nb_file.write_text(
        json.dumps(
            {
                "cells": [{"cell_type": "code", "execution_count": 1, "source": "x = 99", "outputs": []}],
                "metadata": {"kernelspec": {"display_name": "AsyncKernel"}},
            }
        ),
        encoding="utf-8",
    )

    panel = NotebookPanel()
    qtbot.addWidget(panel)
    panel.load(str(nb_file), async_load=True)
    qtbot.waitUntil(lambda: panel.kernel_badge.text() == "AsyncKernel", timeout=5000)
    assert "x = 99" in panel.browser.toPlainText()

    try:
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.btn_toggle_outline.text() == "大纲"
        assert panel.btn_toggle_code.text() == "代码"
        assert panel.btn_toggle_outputs.text() == "输出"
        assert panel.btn_export_py.text() == "导出 .py"
        assert panel.btn_export_html.text() == "导出 .html"
    finally:
        change_language("en")
        panel.cleanup()
