"""
Monkeypatches QDialog.exec, QDialog.show, and QMessageBox static convenience methods
to ensure all buttons (QPushButton) inside dialogs have FocusPolicy.StrongFocus.
This enables full keyboard focus navigation (Tab/Shift+Tab) on all platforms, including macOS.
"""

from PySide6.QtWidgets import QDialog, QPushButton, QMessageBox, QAbstractButton, QInputDialog, QLineEdit
from PySide6.QtCore import Qt, QTimer

# Save original QDialog methods
_orig_dialog_show = QDialog.show
_orig_dialog_exec = QDialog.exec

def _apply_strong_focus(widget):
    if not widget:
        return
    # Guard against C++ object already deleted (e.g. deferred timer fires after dialog close)
    try:
        from shiboken6 import isValid  # type: ignore[import]
        if not isValid(widget):
            return
    except ImportError:
        pass

    try:
        from ..core.i18n import _ensure_qt_translator, retranslate_standard_buttons_in_widget
        _ensure_qt_translator()
        retranslate_standard_buttons_in_widget(widget)
    except Exception:
        pass

    # 1. Gather all buttons in the dialog
    buttons = []
    if hasattr(widget, "buttons"):
        try:
            buttons = list(widget.buttons())
        except Exception:
            pass
    if not buttons:
        buttons = widget.findChildren(QAbstractButton)

    # 2. Set FocusPolicy to StrongFocus for all buttons
    for btn in buttons:
        btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # 3. For QMessageBox, explicitly set keyboard input focus to the default button
    # (or the first button if no default is set) so keyboard navigation works immediately.
    if isinstance(widget, QMessageBox):
        default_btn = widget.defaultButton()
        if default_btn:
            default_btn.setFocus()
        elif buttons:
            buttons[0].setFocus()

def _deferred_apply(widget):
    # Defer to ensure Qt C++ initialization/layout/showEvent does not reset focus policies
    QTimer.singleShot(0, lambda: _apply_strong_focus(widget))

def patched_dialog_show(self):
    res = _orig_dialog_show(self)
    _deferred_apply(self)
    return res

def patched_dialog_exec(self):
    # Call original first to let Qt construct the modal loop, or apply immediately.
    # To be safe, we apply before and also defer to run right after the loop starts.
    from PySide6.QtWidgets import QApplication, QMessageBox, QInputDialog
    
    app = QApplication.instance()
    is_msgbox_or_input = isinstance(self, (QMessageBox, QInputDialog))
    
    if is_msgbox_or_input:
        old_state = app.testAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
        app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, True)
        
        # Explicitly configure ESC key if it hasn't been set
        if isinstance(self, QMessageBox) and not self.escapeButton():
            for btn_type in [QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.No, 
                             QMessageBox.StandardButton.Close, QMessageBox.StandardButton.Abort]:
                btn = self.button(btn_type)
                if btn:
                    self.setEscapeButton(btn)
                    break

    _apply_strong_focus(self)
    _deferred_apply(self)
    try:
        res = _orig_dialog_exec(self)
    finally:
        if is_msgbox_or_input:
            app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, old_state)
        
    return res

# Apply patches to QDialog
QDialog.show = patched_dialog_show
QDialog.exec = patched_dialog_exec

# Also patch QMessageBox static methods to ensure they configure buttons with StrongFocus
def custom_question(parent, title, text, buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, defaultButton=QMessageBox.StandardButton.NoButton):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(buttons)
    if defaultButton != QMessageBox.StandardButton.NoButton:
        box.setDefaultButton(defaultButton)
    _apply_strong_focus(box)
    _deferred_apply(box)
    return box.exec()

def custom_warning(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=QMessageBox.StandardButton.NoButton):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(buttons)
    if defaultButton != QMessageBox.StandardButton.NoButton:
        box.setDefaultButton(defaultButton)
    _apply_strong_focus(box)
    _deferred_apply(box)
    return box.exec()

def custom_critical(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=QMessageBox.StandardButton.NoButton):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(buttons)
    if defaultButton != QMessageBox.StandardButton.NoButton:
        box.setDefaultButton(defaultButton)
    _apply_strong_focus(box)
    _deferred_apply(box)
    return box.exec()

def custom_information(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=QMessageBox.StandardButton.NoButton):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(buttons)
    if defaultButton != QMessageBox.StandardButton.NoButton:
        box.setDefaultButton(defaultButton)
    _apply_strong_focus(box)
    _deferred_apply(box)
    return box.exec()

QMessageBox.question = custom_question
QMessageBox.warning = custom_warning
QMessageBox.critical = custom_critical
QMessageBox.information = custom_information

def custom_get_text(parent, title, label, echo=QLineEdit.EchoMode.Normal, text="", flags=Qt.WindowType.Widget, inputMethodHints=Qt.InputMethodHint.ImhNone):
    dialog = QInputDialog(parent, flags)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setTextValue(text)
    dialog.setTextEchoMode(echo)
    dialog.setInputMethodHints(inputMethodHints)
    _apply_strong_focus(dialog)
    _deferred_apply(dialog)
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return (dialog.textValue(), ok)

def custom_get_item(parent, title, label, items, current=0, editable=True, flags=Qt.WindowType.Widget, inputMethodHints=Qt.InputMethodHint.ImhNone):
    dialog = QInputDialog(parent, flags)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setComboBoxItems(items)
    dialog.setTextValue(items[current] if current < len(items) else "")
    dialog.setComboBoxEditable(editable)
    dialog.setInputMethodHints(inputMethodHints)
    _apply_strong_focus(dialog)
    _deferred_apply(dialog)
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return (dialog.textValue(), ok)

def custom_get_int(parent, title, label, value=0, minValue=-2147483647, maxValue=2147483647, step=1, flags=Qt.WindowType.Widget):
    dialog = QInputDialog(parent, flags)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setInputMode(QInputDialog.InputMode.IntInput)
    dialog.setIntValue(value)
    dialog.setIntMinimum(minValue)
    dialog.setIntMaximum(maxValue)
    dialog.setIntStep(step)
    _apply_strong_focus(dialog)
    _deferred_apply(dialog)
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return (dialog.intValue(), ok)

def custom_get_double(parent, title, label, value=0.0, minValue=-2147483647.0, maxValue=2147483647.0, decimals=1, flags=Qt.WindowType.Widget, step=1.0):
    dialog = QInputDialog(parent, flags)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setInputMode(QInputDialog.InputMode.DoubleInput)
    dialog.setDoubleValue(value)
    dialog.setDoubleMinimum(minValue)
    dialog.setDoubleMaximum(maxValue)
    dialog.setDoubleDecimals(decimals)
    dialog.setDoubleStep(step)
    _apply_strong_focus(dialog)
    _deferred_apply(dialog)
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return (dialog.doubleValue(), ok)

def custom_get_multi_line_text(parent, title, label, text="", flags=Qt.WindowType.Widget, inputMethodHints=Qt.InputMethodHint.ImhNone):
    dialog = QInputDialog(parent, flags)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setOption(QInputDialog.InputDialogOption.UsePlainTextEditForTextInput, True)
    dialog.setTextValue(text)
    dialog.setInputMethodHints(inputMethodHints)
    _apply_strong_focus(dialog)
    _deferred_apply(dialog)
    ok = dialog.exec() == QDialog.DialogCode.Accepted
    return (dialog.textValue(), ok)

QInputDialog.getText = custom_get_text
QInputDialog.getItem = custom_get_item
QInputDialog.getInt = custom_get_int
QInputDialog.getDouble = custom_get_double
QInputDialog.getMultiLineText = custom_get_multi_line_text
