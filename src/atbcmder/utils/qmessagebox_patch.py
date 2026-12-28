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
    QGridLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProxyStyle,
    QStyle,
    QVBoxLayout,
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


# Save original QDialog / QMessageBox methods
_orig_dialog_show = QDialog.show
_orig_dialog_exec = QDialog.exec
_orig_msgbox_set_title = QMessageBox.setWindowTitle


def _patched_msgbox_set_window_title(self: QMessageBox, title: str) -> None:
    # Qt 6 on macOS silently drops QMessageBox.setWindowTitle(), so remember it
    # for Sheet heading injection without mutating QMessageBox.text().
    self.setProperty("_atb_intended_title", title)
    _orig_msgbox_set_title(self, title)


QMessageBox.setWindowTitle = _patched_msgbox_set_window_title

def _apply_dialog_chrome(widget) -> None:
    """Bind macOS blended titlebar styling once for standalone QDialogs."""
    if not isinstance(widget, QDialog) or widget.property("_atb_dialog_chrome_bound"):
        return
    win_type = widget.windowFlags() & Qt.WindowType.WindowType_Mask
    if win_type in (Qt.WindowType.Sheet, Qt.WindowType.Popup):
        return
    if widget.windowFlags() & Qt.WindowType.FramelessWindowHint:
        return
    widget.setProperty("_atb_dialog_chrome_bound", True)
    try:
        from ..core.theme_manager import ThemeManager
        from ..platform.macos import apply_macos_titlebar_style
        from ..ui.theme_binding import bind_theme

        def _sync_titlebar() -> None:
            try:
                tm = ThemeManager.instance()
                apply_macos_titlebar_style(
                    widget,
                    unified=(tm.get_theme() == "stylish"),
                    background_hex=tm.tokens().window,
                )
            except Exception as exc:  # best-effort window chrome update
                logger.debug("Dialog titlebar sync skipped: %s", exc)

        bind_theme(widget, _sync_titlebar)
    except Exception as exc:  # best-effort dialog chrome binding
        logger.debug("Dialog chrome binding skipped: %s", exc)


_MSGBOX_ICON_MAP: dict[QMessageBox.Icon, str] = {
    QMessageBox.Icon.Information: "info",
    QMessageBox.Icon.Question: "question",
    QMessageBox.Icon.Warning: "warning",
    QMessageBox.Icon.Critical: "critical",
}


def _polish_message_box(box: QMessageBox) -> None:
    """Apply high-DPI vector badge, spacing, and macOS Sheet presentation to QMessageBox."""
    try:
        from ..core.theme_manager import ThemeManager
        from ..core.theme_metrics import insets, space
        from ..ui.icons import get_alert_badge_icon
    except Exception as exc:  # fall back cleanly if UI modules are unavailable
        logger.debug("QMessageBox polish import skipped: %s", exc)
        return

    if ThemeManager.instance().get_theme() != "stylish":
        return

    if not box.property("_atb_msgbox_polished"):
        icon_kind = _MSGBOX_ICON_MAP.get(box.icon())
        if icon_kind is not None:
            box.setIconPixmap(get_alert_badge_icon(icon_kind, 40).pixmap(40, 40))

        layout = box.layout()
        if isinstance(layout, QGridLayout):
            layout.setContentsMargins(*insets("window"))
            layout.setHorizontalSpacing(space("lg"))
            layout.setVerticalSpacing(space("md"))
        box.setMinimumWidth(max(box.minimumWidth(), 380))

        parent = box.parentWidget()
        win_type = box.windowFlags() & Qt.WindowType.WindowType_Mask
        if (
            sys.platform == "darwin"
            and parent is not None
            and parent.isVisible()
            and win_type != Qt.WindowType.Sheet
        ):
            present_as_sheet(box)

        win_type = box.windowFlags() & Qt.WindowType.WindowType_Mask
        title = (box.windowTitle() or str(box.property("_atb_intended_title") or "")).strip()
        if (
            win_type == Qt.WindowType.Sheet
            and title
            and title != box.text().strip()
            and box.findChild(QLabel, "SheetHeadingLabel") is None
        ):
            text_label = box.findChild(QLabel, "qt_msgbox_label")
            if text_label is not None and isinstance(layout, QGridLayout):
                idx = layout.indexOf(text_label)
                if idx >= 0:
                    row, col, row_span, col_span = layout.getItemPosition(idx)
                    layout.removeWidget(text_label)
                    heading = QLabel(title, box)
                    heading.setObjectName("SheetHeadingLabel")
                    heading.setWordWrap(True)
                    text_stack = QVBoxLayout()
                    text_stack.setContentsMargins(0, 0, 0, 0)
                    text_stack.setSpacing(space("xs"))
                    text_stack.addWidget(heading)
                    text_stack.addWidget(text_label)
                    layout.addLayout(text_stack, row, col, row_span, col_span)

        box.setProperty("_atb_msgbox_polished", True)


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
    _apply_dialog_chrome(widget)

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
        if isinstance(self, QMessageBox):
            _polish_message_box(self)

    if (
        (self.windowFlags() & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Sheet
        and not _can_present_as_sheet(self)
    ):
        flags = self.windowFlags() & ~Qt.WindowType.WindowType_Mask
        self.setWindowFlags(flags | Qt.WindowType.Dialog)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)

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
        _polish_message_box(box)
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

def _can_present_as_sheet(dialog: QDialog) -> bool:
    """Return True when *dialog* can safely be shown as a macOS sheet."""
    parent = dialog.parentWidget()
    if sys.platform != "darwin" or parent is None:
        return False
    app = QApplication.instance()
    if isinstance(app, QApplication):
        active_modal = app.activeModalWidget()
        if active_modal is not None and active_modal is not dialog:
            return False
    parent_win = parent.window()
    if parent_win is not None:
        if parent_win.isModal():
            return False
        if (parent_win.windowFlags() & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Sheet:
            return False
        for child in parent_win.children():
            if (
                isinstance(child, QDialog)
                and child is not dialog
                and child.isVisible()
                and (child.windowFlags() & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Sheet
            ):
                return False
    return True


def present_as_sheet(dialog: QDialog) -> bool:
    """Attach *dialog* to its parent window as a sheet on macOS (#454).

    Sheets slide down from the window's title bar and keep the dialog tied to
    the window it acts on. Other platforms keep their usual modal dialogs.
    Skips sheet presentation when another modal dialog is active, when the
    parent window is itself modal or a sheet, or when the parent window already
    shows a sheet — on macOS Cocoa a WindowModal sheet attached behind an
    ApplicationModal progress dialog sits underneath it and blocks input.
    Returns True when the dialog will be shown as a sheet.
    """
    if not _can_present_as_sheet(dialog):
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
