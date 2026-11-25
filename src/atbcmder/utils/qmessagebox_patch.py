"""
Monkeypatches QDialog.exec, QDialog.show, and QMessageBox static convenience methods
to ensure all buttons (QPushButton) inside dialogs have FocusPolicy.StrongFocus.
This enables full keyboard focus navigation (Tab/Shift+Tab) on all platforms, including macOS.
Also enforces unified button ordering across dialogs: 'Yes' ('是') before 'No' ('否').
"""

import logging
import sys

from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QProxyStyle,
    QStyle,
)
from PySide6.QtCore import Qt, QTimer

logger = logging.getLogger(__name__)


class UnifiedDialogButtonStyle(QProxyStyle):
    """
    Enforces unified dialog button order (WinLayout: Yes before No, Ok before Cancel).
    Consistent across all platforms (macOS, Windows, Linux).
    """
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_DialogButtonLayout:
            return QDialogButtonBox.ButtonLayout.WinLayout.value
        if sys.platform == "darwin" and hint == QStyle.StyleHint.SH_UnderlineShortcut:
            return 0
        return super().styleHint(hint, option, widget, returnData)


def apply_unified_button_style(app=None) -> None:
    """Ensure the application style uses UnifiedDialogButtonStyle to order Yes before No."""
    if app is None:
        app = QApplication.instance()
    if app is None:
        return
    try:
        cur_style = app.style()
    except Exception:
        return
    # If cur_style is a Mock (in unit tests) or not a valid QStyle, gracefully return
    if not isinstance(cur_style, QStyle):
        return
    try:
        if cur_style.styleHint(QStyle.StyleHint.SH_DialogButtonLayout) == QDialogButtonBox.ButtonLayout.WinLayout.value:
            return
    except Exception as exc:
        logger.debug("StyleHint check failed: %s", exc)
    try:
        app.setStyle(UnifiedDialogButtonStyle(cur_style))
    except Exception as exc:
        logger.debug("setStyle(UnifiedDialogButtonStyle) failed: %s", exc)


def _ensure_button_order(widget) -> None:
    """
    Enforces that 'Yes' / '是' buttons appear BEFORE 'No' / '否' buttons in any
    QMessageBox, QDialogButtonBox, or QDialog containing a QDialogButtonBox.
    """
    if not widget:
        return
    try:
        from shiboken6 import isValid
        if not isValid(widget):
            return
    except ImportError:
        pass

    boxes = []
    if isinstance(widget, QDialogButtonBox):
        boxes = [widget]
    elif hasattr(widget, "findChildren"):
        try:
            boxes = widget.findChildren(QDialogButtonBox)
        except Exception:
            boxes = []

    for bb in boxes:
        lay = bb.layout()
        if not lay:
            continue
        yes_btn = None
        no_btn = None
        yes_all_btn = None

        if isinstance(widget, QMessageBox):
            try:
                yes_btn = widget.button(QMessageBox.StandardButton.Yes)
                no_btn = widget.button(QMessageBox.StandardButton.No)
                yes_all_btn = widget.button(QMessageBox.StandardButton.YesToAll)
            except Exception as exc:
                logger.debug("QMessageBox standard button lookup failed: %s", exc)

        if not yes_btn or not no_btn:
            for btn in bb.buttons():
                role = bb.buttonRole(btn)
                if role == QDialogButtonBox.ButtonRole.YesRole:
                    yes_btn = btn
                elif role == QDialogButtonBox.ButtonRole.NoRole:
                    no_btn = btn

        if yes_btn and no_btn:
            yes_idx = lay.indexOf(yes_btn)
            no_idx = lay.indexOf(no_btn)
            if yes_idx > no_idx and yes_idx != -1 and no_idx != -1:
                lay.removeWidget(yes_btn)
                lay.insertWidget(no_idx, yes_btn)
                if yes_all_btn and lay.indexOf(yes_all_btn) != -1:
                    lay.removeWidget(yes_all_btn)
                    new_yes_idx = lay.indexOf(yes_btn)
                    lay.insertWidget(new_yes_idx + 1, yes_all_btn)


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

    apply_unified_button_style()
    _ensure_button_order(widget)

    try:
        from ..core.i18n import _ensure_qt_translator, retranslate_standard_buttons_in_widget
        _ensure_qt_translator()
        retranslate_standard_buttons_in_widget(widget)
    except Exception as exc:
        logger.debug("Button retranslation skipped: %s", exc)

    # Re-verify button order after translation
    _ensure_button_order(widget)

    # 1. Gather all buttons in the dialog
    buttons = []
    if hasattr(widget, "buttons"):
        try:
            buttons = list(widget.buttons())
        except Exception as exc:
            logger.debug("widget.buttons() failed: %s", exc)
    if not buttons:
        buttons = widget.findChildren(QAbstractButton)

    # 2. Set FocusPolicy to StrongFocus for all buttons
    for btn in buttons:
        btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # 3. For QMessageBox, explicitly set keyboard input focus to the default button
    # (or the first button in visual layout order if no default is set) so keyboard navigation works immediately.
    if isinstance(widget, QMessageBox):
        default_btn = widget.defaultButton()
        if default_btn:
            default_btn.setFocus()
        else:
            bb = widget.findChild(QDialogButtonBox)
            focused = False
            if bb and bb.layout():
                lay = bb.layout()
                for i in range(lay.count()):
                    w = lay.itemAt(i).widget()
                    if isinstance(w, QAbstractButton) and w.isVisible():
                        w.setFocus()
                        focused = True
                        break
            if not focused and buttons:
                buttons[0].setFocus()

def _deferred_apply(widget):
    # Defer to ensure Qt C++ initialization/layout/showEvent does not reset focus policies or layout
    def _deferred():
        _ensure_button_order(widget)
        _apply_strong_focus(widget)
    QTimer.singleShot(0, _deferred)

def patched_dialog_show(self):
    res = _orig_dialog_show(self)
    _deferred_apply(self)
    return res

def patched_dialog_exec(self):
    # Call original first to let Qt construct the modal loop, or apply immediately.
    # To be safe, we apply before and also defer to run right after the loop starts.
    app = QApplication.instance()
    is_msgbox_or_input = isinstance(self, (QMessageBox, QInputDialog))
    toggle_native = is_msgbox_or_input and app is not None

    if toggle_native:
        old_state = app.testAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
        app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, True)

    if is_msgbox_or_input:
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
        if toggle_native:
            app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, old_state)

    return res

# Apply patches to QDialog
QDialog.show = patched_dialog_show
QDialog.exec = patched_dialog_exec

# Also patch QMessageBox static methods to ensure they configure buttons with StrongFocus and proper order
def _exec_patched_message_box(
    parent,
    icon: QMessageBox.Icon,
    title: str,
    text: str,
    buttons,
    defaultButton,
) -> int:
    apply_unified_button_style()
    box = QMessageBox(parent)
    try:
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(buttons)
        if defaultButton != QMessageBox.StandardButton.NoButton:
            box.setDefaultButton(defaultButton)
        _ensure_button_order(box)
        _apply_strong_focus(box)
        _deferred_apply(box)
        return box.exec()
    finally:
        box.deleteLater()


def custom_question(parent, title, text, buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, defaultButton=QMessageBox.StandardButton.NoButton):
    return _exec_patched_message_box(parent, QMessageBox.Icon.Question, title, text, buttons, defaultButton)

def custom_warning(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=QMessageBox.StandardButton.NoButton):
    return _exec_patched_message_box(parent, QMessageBox.Icon.Warning, title, text, buttons, defaultButton)

def custom_critical(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=QMessageBox.StandardButton.NoButton):
    return _exec_patched_message_box(parent, QMessageBox.Icon.Critical, title, text, buttons, defaultButton)

def custom_information(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=QMessageBox.StandardButton.NoButton):
    return _exec_patched_message_box(parent, QMessageBox.Icon.Information, title, text, buttons, defaultButton)

QMessageBox.question = custom_question
QMessageBox.warning = custom_warning
QMessageBox.critical = custom_critical
QMessageBox.information = custom_information

# Apply unified button layout style immediately if app is already running
apply_unified_button_style()

def custom_get_text(parent, title, label, echo=QLineEdit.EchoMode.Normal, text="", flags=Qt.WindowType.Widget, inputMethodHints=Qt.InputMethodHint.ImhNone):
    dialog = QInputDialog(parent, flags)
    try:
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setTextValue(text)
        dialog.setTextEchoMode(echo)
        dialog.setInputMethodHints(inputMethodHints)
        _apply_strong_focus(dialog)
        _deferred_apply(dialog)
        ok = dialog.exec() == QDialog.DialogCode.Accepted
        return (dialog.textValue(), ok)
    finally:
        dialog.deleteLater()

def custom_get_item(parent, title, label, items, current=0, editable=True, flags=Qt.WindowType.Widget, inputMethodHints=Qt.InputMethodHint.ImhNone):
    dialog = QInputDialog(parent, flags)
    try:
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setComboBoxItems(items)
        dialog.setTextValue(items[current] if 0 <= current < len(items) else "")
        dialog.setComboBoxEditable(editable)
        dialog.setInputMethodHints(inputMethodHints)
        _apply_strong_focus(dialog)
        _deferred_apply(dialog)
        ok = dialog.exec() == QDialog.DialogCode.Accepted
        return (dialog.textValue(), ok)
    finally:
        dialog.deleteLater()

def custom_get_int(parent, title, label, value=0, minValue=-2147483647, maxValue=2147483647, step=1, flags=Qt.WindowType.Widget):
    dialog = QInputDialog(parent, flags)
    try:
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
    finally:
        dialog.deleteLater()

def custom_get_double(parent, title, label, value=0.0, minValue=-2147483647.0, maxValue=2147483647.0, decimals=1, flags=Qt.WindowType.Widget, step=1.0):
    dialog = QInputDialog(parent, flags)
    try:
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
    finally:
        dialog.deleteLater()

def custom_get_multi_line_text(parent, title, label, text="", flags=Qt.WindowType.Widget, inputMethodHints=Qt.InputMethodHint.ImhNone):
    dialog = QInputDialog(parent, flags)
    try:
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setOption(QInputDialog.InputDialogOption.UsePlainTextEditForTextInput, True)
        dialog.setTextValue(text)
        dialog.setInputMethodHints(inputMethodHints)
        _apply_strong_focus(dialog)
        _deferred_apply(dialog)
        ok = dialog.exec() == QDialog.DialogCode.Accepted
        return (dialog.textValue(), ok)
    finally:
        dialog.deleteLater()

QInputDialog.getText = custom_get_text
QInputDialog.getItem = custom_get_item
QInputDialog.getInt = custom_get_int
QInputDialog.getDouble = custom_get_double
QInputDialog.getMultiLineText = custom_get_multi_line_text
