"""Accessibility baseline for VoiceOver and keyboard-only use (#303)."""
from __future__ import annotations

from itertools import pairwise
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.ui.accessibility import (
    _partner_in_layout,
    _find_layout,
    apply_accessibility,
    apply_visual_tab_order,
    has_readable_text,
    is_internal_button,
    link_label_buddies,
    name_icon_buttons,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def test_icon_button_named_from_tooltip(qtbot):
    root = QWidget()
    qtbot.addWidget(root)
    btn = QToolButton(root)
    btn.setToolTip("<b>Swap</b> Left and Right\nmore text")
    assert name_icon_buttons(root) == 1
    assert btn.accessibleName() == "Swap Left and Right"


def test_ellipsis_button_is_named_browse(qtbot):
    root = QWidget()
    qtbot.addWidget(root)
    btn = QPushButton("...", root)
    name_icon_buttons(root)
    assert btn.accessibleName() == tr("Browse...")


def test_explicit_names_are_kept_and_auto_names_refresh(qtbot):
    root = QWidget()
    qtbot.addWidget(root)
    explicit = QToolButton(root)
    explicit.setToolTip("Tip")
    explicit.setAccessibleName("Chosen")
    auto = QToolButton(root)
    auto.setToolTip("First")
    name_icon_buttons(root)
    auto.setToolTip("Second")  # e.g. after a language switch
    name_icon_buttons(root)
    assert explicit.accessibleName() == "Chosen"
    assert auto.accessibleName() == "Second"


def test_buttons_with_text_are_left_alone(qtbot):
    root = QWidget()
    qtbot.addWidget(root)
    btn = QPushButton("OK", root)
    btn.setToolTip("Confirm")
    name_icon_buttons(root)
    assert btn.accessibleName() == ""
    assert has_readable_text(btn)
    assert not has_readable_text(QPushButton("🔄"))


def test_buddies_in_form_grid_and_box_layouts(qtbot):
    root = QWidget()
    qtbot.addWidget(root)
    outer = QVBoxLayout(root)

    form = QFormLayout()
    form_label, form_edit = QLabel("Name:"), QLineEdit()
    # setWidget (unlike addRow(label, field)) does not link a buddy by itself.
    form.setWidget(0, QFormLayout.ItemRole.LabelRole, form_label)
    form.setWidget(0, QFormLayout.ItemRole.FieldRole, form_edit)
    outer.addLayout(form)

    grid = QGridLayout()
    grid_label, grid_spin = QLabel("Step:"), QSpinBox()
    grid.addWidget(grid_label, 0, 0)
    grid.addWidget(grid_spin, 0, 1)
    outer.addLayout(grid)

    row = QHBoxLayout()
    box_label, box_edit = QLabel("Filter:"), QLineEdit()
    row.addWidget(box_label)
    row.addWidget(box_edit)
    outer.addLayout(row)

    info = QHBoxLayout()
    info_label, info_value = QLabel("Size:"), QLabel("12 KB")
    info.addWidget(info_label)
    info.addWidget(info_value)
    outer.addLayout(info)

    assert link_label_buddies(root) == 3
    assert form_label.buddy() is form_edit
    assert grid_label.buddy() is grid_spin
    assert box_label.buddy() is box_edit
    assert info_label.buddy() is None  # read-only value: nothing to focus


def test_visual_tab_order_reads_rows_left_to_right(qtbot):
    root = QWidget()
    qtbot.addWidget(root)
    grid = QGridLayout(root)
    a, b, c, d = (QLineEdit(root) for _ in range(4))
    # Created a, b, c, d but placed d c / b a.
    grid.addWidget(d, 0, 0)
    grid.addWidget(c, 0, 1)
    grid.addWidget(b, 1, 0)
    grid.addWidget(a, 1, 1)
    root.show()
    qtbot.waitExposed(root)
    assert apply_visual_tab_order(root) == [d, c, b, a]
    edits = {a, b, c, d}
    chain, w = [], d
    for _ in range(20):
        if w in edits and w not in chain:
            chain.append(w)
        w = w.nextInFocusChain()
    assert chain == [d, c, b, a]


# ---------------------------------------------------------------------------
# The ten most-used dialogs
# ---------------------------------------------------------------------------

def _dialogs(tmp_path):
    from atbcmder.ui.archive_dlg import ArchiveDialog
    from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
    from atbcmder.ui.copy_dialog import CopyDialog
    from atbcmder.ui.multi_rename import MultiRenameDialog
    from atbcmder.ui.options.options_dialog import OptionsDialog
    from atbcmder.ui.paste_rename_dialog import PasteRenameDialog
    from atbcmder.ui.properties_dlg import PropertiesDialog
    from atbcmder.ui.search_dlg import SearchDialog
    from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog

    left, right = tmp_path / "l", tmp_path / "r"
    left.mkdir()
    right.mkdir()
    f = left / "f.txt"
    f.write_text("x")

    def connection_manager():
        with patch("atbcmder.vfs.connection_manager.VFSConfig") as cfg_cls:
            cfg = MagicMock()
            cfg.get_connections.return_value = []
            cfg_cls.return_value = cfg
            return ConnectionManagerDialog()

    return {
        "copy_move": lambda: CopyDialog([str(f)], str(right)),
        "rename": lambda: PasteRenameDialog(str(f), str(right), "f (2).txt", set(), multiple=False),
        "multi_rename": lambda: MultiRenameDialog([str(f)]),
        "search": lambda: SearchDialog(str(left)),
        "options": lambda: OptionsDialog(),
        "properties": lambda: PropertiesDialog(str(f)),
        "connection_manager": connection_manager,
        "sync_dirs": lambda: SyncDirsDialog(str(left), str(right)),
        "pack": lambda: ArchiveDialog([str(f)], str(right)),
    }


_DIALOG_NAMES = ["copy_move", "rename", "multi_rename", "search", "options", "properties",
                 "connection_manager", "sync_dirs", "pack"]


def _assert_accessible(root: QWidget) -> None:
    unnamed = [
        f"{type(b).__name__}:{b.objectName()}"
        for b in root.findChildren(QAbstractButton)
        if b.isVisible() and not has_readable_text(b) and not b.accessibleName()
        and not is_internal_button(b)
    ]
    assert not unnamed, f"icon-only buttons without accessible name: {unnamed}"
    missing = []
    for label in root.findChildren(QLabel):
        if not label.isVisible() or not label.text().strip().endswith(":"):
            continue
        parent = label.parentWidget()
        owner = _find_layout(parent.layout(), label) if parent and parent.layout() else None
        partner = _partner_in_layout(owner, label) if owner else None
        if partner is not None and label.buddy() is None:
            missing.append(label.text())
    assert not missing, f"captions without buddy: {missing}"


@pytest.mark.parametrize("name", _DIALOG_NAMES)
def test_dialog_meets_accessibility_baseline(qtbot, tmp_path, name):
    dialog = _dialogs(tmp_path)[name]()
    qtbot.addWidget(dialog)
    assert isinstance(dialog, QDialog)
    dialog.show()  # the QDialog.show patch runs the accessibility pass
    qtbot.waitExposed(dialog)
    qtbot.wait(10)
    _assert_accessible(dialog)


def test_options_page_tab_order_is_visual(qtbot):
    from atbcmder.ui.options.options_dialog import OptionsDialog

    dialog = OptionsDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)
    qtbot.wait(20)
    page = dialog._stacked.currentWidget()
    chain = []
    w = page.nextInFocusChain()
    while w is not page and len(chain) < 200:
        if w.isVisible() and w.isEnabled() and (w.focusPolicy() & Qt.FocusPolicy.TabFocus) and page.isAncestorOf(w):
            chain.append(w)
        w = w.nextInFocusChain()
    positions = [w.mapTo(page, QPoint(0, 0)) for w in chain]
    for (p1, w1), (p2, w2) in pairwise(zip(positions, chain, strict=True)):
        assert p2.y() >= p1.y() - 12, f"{type(w2).__name__} above {type(w1).__name__}"


# ---------------------------------------------------------------------------
# Main window and viewer controls
# ---------------------------------------------------------------------------

def test_main_window_icon_buttons_are_named(qtbot):
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    _assert_accessible(win)


def test_image_viewer_controls_are_keyboard_reachable(qtbot, tmp_path):
    from PySide6.QtGui import QImage

    from atbcmder.ui.image_viewer import ImageViewerDialog

    img = tmp_path / "a.png"
    image = QImage(8, 8, QImage.Format.Format_RGB32)
    image.fill(0)
    image.save(str(img))
    viewer = ImageViewerDialog(str(img))
    qtbot.addWidget(viewer)
    for btn in (viewer.prev_btn, viewer.next_btn, viewer.zoom_in_btn, viewer.zoom_out_btn, viewer.fit_btn):
        assert btn.focusPolicy() & Qt.FocusPolicy.TabFocus


def test_pdf_controls_are_keyboard_reachable_and_named(qtbot):
    from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel

    panel = PdfPanel()
    qtbot.addWidget(panel)
    apply_accessibility(panel)
    buttons = [b for b in panel.findChildren(QAbstractButton) if not is_internal_button(b)]
    assert buttons
    not_reachable = [b.objectName() or b.text() for b in buttons if b.focusPolicy() == Qt.FocusPolicy.NoFocus]
    assert not not_reachable, f"mouse-only PDF controls: {not_reachable}"
    unnamed = [b.toolTip() for b in buttons if not has_readable_text(b) and not b.accessibleName()]
    assert not unnamed, f"unnamed PDF controls: {unnamed}"
