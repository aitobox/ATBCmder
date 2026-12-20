"""
Monkeypatches QDialog.exec, QDialog.show, and QMessageBox static convenience methods
to ensure all buttons (QPushButton) inside dialogs have FocusPolicy.StrongFocus.
This enables full keyboard focus navigation (Tab/Shift+Tab) on all platforms, including macOS.
Button order is left to the platform (``QDialogButtonBox`` roles), so macOS dialogs put
Cancel to the left of the default button as Apple's guidelines require.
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


class NativeDialogStyle(QProxyStyle):
    """Proxy style that keeps the platform's dialog button order.

    ``SH_DialogButtonLayout`` is deliberately not overridden, so ``QDialogButtonBox``
    uses the platform layout (macOS: Cancel to the left of the default button).
    On macOS the underlined shortcut mnemonics are hidden, matching native apps.
    """

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if sys.platform == "darwin" and hint == QStyle.StyleHint.SH_UnderlineShortcut:
            return 0
        return super().styleHint(hint, option, widget, returnData)


# The installed NativeDialogStyle. A style sheet wraps the application style in Qt's
# private QStyleSheetStyle, so ``app.style()`` alone cannot tell whether ours is in place.
_installed_style: NativeDialogStyle | None = None


def _native_style_installed(app) -> bool:
    if isinstance(app.style(), NativeDialogStyle):
        return True
    if _installed_style is None:
        return False
    try:
        from shiboken6 import isValid
    except ImportError:  # pragma: no cover - shiboken6 ships with PySide6
        return False
    # Qt deletes the previous application style when a new one is set.
    return isValid(_installed_style) and bool(app.styleSheet())


def install_native_dialog_style(app, base) -> None:
    """Set ``NativeDialogStyle`` wrapping *base* (a QStyle or style name) as the app style."""
    global _installed_style
    style = NativeDialogStyle(base)
    app.setStyle(style)
    _installed_style = style


def apply_native_dialog_style(app=None) -> None:
    """Wrap the application style in ``NativeDialogStyle`` unless it already is."""
    if app is None:
        app = QApplication.instance()
    if app is None:
        return
    try:
        cur_style = app.style()
    except Exception:
        return
    # If cur_style is a Mock (in unit tests) or not a valid QStyle, gracefully return
    if not isinstance(cur_style, QStyle) or _native_style_installed(app):
        return
    try:
        install_native_dialog_style(app, cur_style)
    except Exception as exc:
        logger.debug("setStyle(NativeDialogStyle) failed: %s", exc)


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

    apply_native_dialog_style()

    try:
        from ..core.i18n import _ensure_qt_translator, retranslate_standard_buttons_in_widget
        _ensure_qt_translator()
        retranslate_standard_buttons_in_widget(widget)
    except Exception as exc:
        logger.debug("Button retranslation skipped: %s", exc)

    # Accessibility baseline: name icon-only buttons, link "Caption:" labels to inputs.
    try:
        from ..ui.accessibility import apply_accessibility
        apply_accessibility(widget)
    except Exception as exc:
        logger.debug("Accessibility pass skipped: %s", exc)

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

# Also patch QMessageBox static methods to ensure they configure buttons with StrongFocus
def _exec_patched_message_box(
    parent,
    icon: QMessageBox.Icon,
    title: str,
    text: str,
    buttons,
    defaultButton,
) -> int:
    apply_native_dialog_style()
    box = QMessageBox(parent)
    try:
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(buttons)
        if defaultButton != QMessageBox.StandardButton.NoButton:
            box.setDefaultButton(defaultButton)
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

# Apply the native dialog style immediately if the app is already running
apply_native_dialog_style()

def present_as_sheet(dialog: QDialog) -> bool:
    """Attach *dialog* to its parent window as a sheet on macOS (#454).

    Sheets slide down from the window's title bar and keep the dialog tied to
    the window it acts on. Other platforms keep their usual modal dialogs.
    Returns True when the dialog will be shown as a sheet.
    """
    if sys.platform != "darwin" or dialog.parentWidget() is None:
        return False
    # Replace the window type: OR-ing Sheet into Dialog would yield Drawer.
    flags = dialog.windowFlags() & ~Qt.WindowType.WindowType_Mask
    dialog.setWindowFlags(flags | Qt.WindowType.Sheet)
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    return True


def get_text_sheet(parent, title: str, label: str, text: str = "") -> tuple[str, bool]:
    """Like ``QInputDialog.getText`` but shown as a sheet on macOS."""
    dialog = QInputDialog(parent)
    try:
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setTextValue(text)
        present_as_sheet(dialog)
        _apply_strong_focus(dialog)
        _deferred_apply(dialog)
        ok = dialog.exec() == QDialog.DialogCode.Accepted
        return (dialog.textValue(), ok)
    finally:
        dialog.deleteLater()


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
