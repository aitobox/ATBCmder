"""Embedded viewer panel toolbars collapse overflowing buttons into a rightmost dropdown."""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import QAbstractButton, QVBoxLayout, QWidget

import atbcmder.ui.universal_viewer.epub_panel as epub_mod
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.image_panel import ImagePanel
from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
from atbcmder.ui.universal_viewer.pdf_panel import QTPDF_AVAILABLE, PdfPanel


def _host(qtbot, panel):
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(panel)
    return host


def _menu_entries(overflow):
    menu = overflow.overflow_button.menu()
    menu.aboutToShow.emit()
    return [a for a in menu.actions() if not a.isSeparator()]


def _resize(qtbot, host, overflow, width):
    host.resize(width, 500)
    qtbot.wait(20)
    overflow.update()


def _make_simple_epub(monkeypatch):
    monkeypatch.setattr(epub_mod, "EBOOK_AVAILABLE", True)
    return epub_mod.SimpleEpubPanel()


def _make_pdf(_monkeypatch):
    if not QTPDF_AVAILABLE:
        pytest.skip("QtPdf not available")
    return PdfPanel()


@pytest.mark.parametrize("factory", [
    _make_pdf, _make_simple_epub, lambda _m: MarkdownPanel(), lambda _m: DataPanel(),
], ids=["pdf", "epub", "markdown", "data"])
def test_panel_toolbar_collapses_and_restores(qtbot, monkeypatch, factory):
    panel = factory(monkeypatch)
    host = _host(qtbot, panel)
    overflow = panel._toolbar_overflow
    # Large captions (big accessibility fonts) make even short toolbars overflow while the
    # rest of the panel still dictates its own minimum width.
    overflow.container.setStyleSheet("QPushButton { font-size: 36px; }")
    host.resize(4000, 500)
    host.show()
    qtbot.waitExposed(host)
    overflow.refresh()
    qtbot.wait(20)  # let the host adopt the row's lowered minimum width
    assert not overflow.hidden_items() and not overflow.overflow_button.isVisible()

    _resize(qtbot, host, overflow, 60)
    hidden = [item.widget for item in overflow.hidden_items()]
    assert hidden and overflow.overflow_button.isVisible()
    assert all(not w.isVisible() for w in hidden)
    toolbar = overflow.container
    assert toolbar.width() <= host.width() or toolbar.width() == toolbar.minimumWidth()
    layout = toolbar.layout()
    assert layout.indexOf(overflow.overflow_button) == layout.count() - 1
    entries = _menu_entries(overflow)
    assert len(entries) == len(hidden)
    assert all(e.text() and "\n" not in e.text() for e in entries)

    # Entries run the real button and mirror its enabled/checked state.  Checkable
    # toggles are preferred: other buttons may open modal dialogs.
    target = next((w for w in hidden if w.isCheckable()), hidden[0])
    assert isinstance(target, QAbstractButton)
    clicks = []
    target.clicked.connect(lambda *_: clicks.append(1))
    entry = _menu_entries(overflow)[hidden.index(target)]
    assert entry.isEnabled() is target.isEnabled()
    if target.isEnabled():
        entry.trigger()
        assert clicks == [1]

    _resize(qtbot, host, overflow, 4000)
    assert not overflow.hidden_items() and not overflow.overflow_button.isVisible()
    assert all(w.isVisible() for w in hidden)


def test_pdf_toolbar_keeps_caller_hidden_rotate_button(qtbot, monkeypatch):
    panel = _make_pdf(monkeypatch)
    host = _host(qtbot, panel)
    panel.rotate_btn.hide()
    host.resize(2400, 500)
    host.show()
    qtbot.waitExposed(host)
    overflow = panel._toolbar_overflow
    for width in (60, 2400):
        _resize(qtbot, host, overflow, width)
    assert panel.rotate_btn.isHidden()
    _resize(qtbot, host, overflow, 60)
    assert panel.rotate_btn.toolTip() not in [e.text() for e in _menu_entries(overflow)]


def test_image_overlay_toolbar_fits_narrow_view(qtbot):
    panel = ImagePanel()
    host = _host(qtbot, panel)
    host.resize(1600, 500)
    host.show()
    qtbot.waitExposed(host)
    overflow = panel._toolbar_overflow
    panel.toolbar.show()
    host.resize(1600, 501)
    qtbot.wait(20)
    overflow.update()
    assert not overflow.hidden_items()

    host.resize(180, 500)
    qtbot.wait(20)
    overflow.update()
    assert panel.toolbar.width() <= max(panel.view.width(), panel.toolbar.minimumWidth())
    hidden = [item.widget for item in overflow.hidden_items()]
    assert hidden and overflow.overflow_button.isVisible()
    labels = [e.text() for e in _menu_entries(overflow)]
    assert labels == [w.accessibleName() for w in hidden]

    host.resize(1600, 500)
    qtbot.wait(20)
    overflow.update()
    assert not overflow.hidden_items()
