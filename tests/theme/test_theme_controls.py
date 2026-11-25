"""Visual state markers and fonts must survive shared theme styling."""
import importlib

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QRadioButton, QLineEdit


def test_checked_partial_radio_have_shape_markers(qapp, qtbot):
    assert importlib.util.find_spec("atbcmder.core.theme_styles") is not None
    from atbcmder.core.theme_styles import build_stylish_qss
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
    qapp.setStyleSheet(build_stylish_qss(resolve_tokens(AppearanceState())))
    from PySide6.QtWidgets import QStyle, QStyleOptionButton
    signatures = []
    for widget, state in ((QCheckBox("Check"), Qt.CheckState.Checked),
                          (QCheckBox("Partial"), Qt.CheckState.PartiallyChecked),
                          (QRadioButton("Radio"), Qt.CheckState.Checked)):
        qtbot.addWidget(widget)
        widget.resize(180, 40)
        if isinstance(widget, QCheckBox):
            widget.setCheckState(state)
        else:
            widget.setChecked(True)
        widget.show()
        qapp.processEvents()
        option = QStyleOptionButton()
        widget.initStyleOption(option)
        element = (QStyle.SubElement.SE_CheckBoxIndicator if isinstance(widget, QCheckBox)
                   else QStyle.SubElement.SE_RadioButtonIndicator)
        rect = widget.style().subElementRect(element, option, widget).adjusted(3, 3, -3, -3)
        image = widget.grab().toImage()
        # Account for Retina grabs; compare the shape within the colored indicator.
        ratio = image.devicePixelRatio()
        shape = tuple(image.pixelColor(round(x * ratio), round(y * ratio)).lightness() > 220
                      for x in range(rect.left(), rect.right() + 1)
                      for y in range(rect.top(), rect.bottom() + 1))
        assert any(shape) and not all(shape)
        signatures.append(shape)
    assert len(set(signatures)) == 3


def test_input_keyboard_focus_is_visible(qapp, qtbot):
    assert importlib.util.find_spec("atbcmder.core.theme_styles") is not None
    from atbcmder.core.theme_styles import build_stylish_qss
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
    qapp.setStyleSheet(build_stylish_qss(resolve_tokens(AppearanceState()), font_size=28))
    edit = QLineEdit("中文 text")
    qtbot.addWidget(edit)
    edit.show()
    edit.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    assert edit.sizeHint().height() > edit.fontMetrics().height()



def test_editor_content_palette_not_overridden(qapp, qtbot):
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QTextEdit
    from atbcmder.core.theme_styles import build_stylish_qss
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
    editor = QTextEdit()
    qtbot.addWidget(editor)
    palette = editor.palette()
    palette.setColor(QPalette.ColorRole.Base, QColor("#123456"))
    editor.setPalette(palette)
    qapp.setStyleSheet(build_stylish_qss(resolve_tokens(AppearanceState(dark=True))))
    editor.show()
    qapp.processEvents()
    assert editor.palette().color(QPalette.ColorRole.Base).name() == "#123456"
