"""ImageEditorDialog undo history stays within a 256 MiB budget (#396)."""

from __future__ import annotations

from PySide6.QtGui import QImage

from atbcmder.ui import image_editor


def test_undo_budget_is_256_mib():
    assert image_editor._UNDO_MEMORY_BUDGET == 256 * 1024 * 1024
    assert (image_editor._UNDO_MIN_STEPS, image_editor._UNDO_MAX_STEPS) == (5, 25)


def test_undo_limit_bounds(qapp):
    small = QImage(100, 100, QImage.Format.Format_ARGB32)
    assert image_editor._undo_limit_for(small) == 25
    # 24 MP ARGB32 = 96 MB per snapshot -> 192 MB per step -> clamps to the 5-step floor.
    big = QImage(6000, 4000, QImage.Format.Format_ARGB32)
    assert image_editor._undo_limit_for(big) == 5
    # 2 MP ARGB32 = 8 MB/snapshot -> 16 MB/step -> 16 steps under 256 MiB.
    mid = QImage(2000, 1000, QImage.Format.Format_ARGB32)
    assert image_editor._undo_limit_for(mid) == (256 * 1024 * 1024) // (mid.sizeInBytes() * 2)
