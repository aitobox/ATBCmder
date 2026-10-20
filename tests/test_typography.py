"""Font scaling must grow actual content geometry rather than clip it."""
import importlib

from PySide6.QtGui import QFontMetrics


def test_typography_grows_rows_at_28pt(qapp):
    assert importlib.util.find_spec("atbcmder.ui.typography") is not None
    from atbcmder.ui.typography import font_for, row_height
    body = font_for("body", 28)
    assert body.pointSizeF() == 28
    assert row_height(body) >= QFontMetrics(body).height() + 6
    assert row_height(body) > row_height(font_for("body", 14))

