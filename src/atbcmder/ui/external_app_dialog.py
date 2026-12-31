"""
External App Dialog — prompt user to open a file with a discovered external application.

Displayed when F3 (view) or F4 (edit) is pressed on a file type that has no
suitable built-in handler. Offers to open with the discovered system app,
browse for a custom app, and optionally remember the choice for future use.
"""
from __future__ import annotations

import os
import sys
from enum import Enum, auto
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from .theme_binding import bind_style


class ExternalAppChoice(Enum):
    """The user's choice in the ExternalAppDialog."""
    OPEN_EXTERNAL = auto()   # Open with the suggested external app
    OPEN_CUSTOM = auto()     # Open with a user-selected custom app
    OPEN_TEXT = auto()       # Open with built-in text viewer/editor
    OPEN_HEX = auto()        # Open with built-in hex viewer/editor
    CANCEL = auto()          # Cancel, do nothing


def _browse_for_app(parent: Optional[QWidget] = None) -> tuple[str, str]:
    """Open a file dialog for the user to pick an application.

    Returns:
        A tuple of ``(app_name, app_path)``, or ``("", "")`` if cancelled.
    """
    if sys.platform == "darwin":
        # On macOS, applications are .app bundles in /Applications
        app_path, _ = QFileDialog.getOpenFileName(
            parent,
            tr("Select Application"),
            "/Applications",
            tr("Applications (*.app);;All Files (*)"),
        )
        if app_path:
            # Extract readable name: "/Applications/Preview.app" → "Preview"
            name = os.path.basename(app_path)
            if name.endswith(".app"):
                name = name[:-4]
            return name, app_path
    elif sys.platform == "win32":
        app_path, _ = QFileDialog.getOpenFileName(
            parent,
            tr("Select Application"),
            os.environ.get("ProgramFiles", "C:\\Program Files"),
            tr("Executables (*.exe);;All Files (*)"),
        )
        if app_path:
            name = os.path.splitext(os.path.basename(app_path))[0]
            return name.replace("_", " ").title(), app_path
    else:
        # Linux / other Unix
        app_path, _ = QFileDialog.getOpenFileName(
            parent,
            tr("Select Application"),
            "/usr/bin",
            tr("All Files (*)"),
        )
        if app_path:
            name = os.path.basename(app_path)
            return name.replace("-", " ").title(), app_path

    return "", ""


class ExternalAppDialog(QDialog):
    """Dialog asking whether to open a file with an external application.

    Shows the discovered app name, offers Open / Browse / Hex Mode / Cancel,
    and a checkbox to remember the choice for this file extension.
    """

    def __init__(
        self,
        filepath: str,
        app_name: str,
        app_path: str,
        mode: str = "view",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._filepath = filepath
        self._app_name = app_name
        self._app_path = app_path
        self._mode = mode  # "view" or "edit"
        self._choice: ExternalAppChoice = ExternalAppChoice.CANCEL
        self._remember: bool = False
        # Track the final app used (may differ from initial suggestion after browse)
        self._selected_app_name: str = app_name
        self._selected_app_path: str = app_path

        self._setup_ui()

    @property
    def choice(self) -> ExternalAppChoice:
        """The user's selection after the dialog closes."""
        return self._choice

    @property
    def remember(self) -> bool:
        """Whether the user checked 'Remember this choice'."""
        return self._remember

    @property
    def selected_app_name(self) -> str:
        """The final app name (may be updated after browse)."""
        return self._selected_app_name

    @property
    def selected_app_path(self) -> str:
        """The final app path (may be updated after browse)."""
        return self._selected_app_path

    def _setup_ui(self) -> None:
        self._ext = os.path.splitext(self._filepath)[1].lower()

        self.setMinimumWidth(440)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(space("md"))
        layout.setContentsMargins(*insets("window"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Edit — No Built-in Editor") if self._mode == "edit" else tr("View — No Built-in Viewer"),
            symbol_name="app",
            parent=self,
        )
        self._msg_label = self._header_bar.subtitle_label
        self._msg_label.setWordWrap(True)
        layout.addWidget(self._header_bar)

        # App info card
        app_card = DialogCardFrame(self)
        app_card_layout = QVBoxLayout(app_card)
        app_card_layout.setContentsMargins(*insets("lg", "md"))
        app_card_layout.setSpacing(space("xs"))

        self._app_label = QLabel(app_card)
        self._app_label.setTextFormat(Qt.TextFormat.RichText)
        self._app_label.setWordWrap(True)
        self._update_app_label(self._app_name, self._app_path)
        app_card_layout.addWidget(self._app_label)

        # File name
        self._file_label = QLabel(app_card)
        self._file_label.setTextFormat(Qt.TextFormat.RichText)
        bind_style(self._file_label, "color: {secondary};")
        app_card_layout.addWidget(self._file_label)
        layout.addWidget(app_card)

        # Remember checkbox
        self._remember_cb = QCheckBox(self)
        layout.addWidget(self._remember_cb)

        layout.addWidget(make_hairline_divider(self))

        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(space("md"))

        self._btn_open = QPushButton(self)
        self._btn_open.setDefault(True)
        self._btn_open.clicked.connect(self._on_open)

        self._btn_browse = QPushButton(self)
        self._btn_browse.clicked.connect(self._on_browse)

        self._btn_text = QPushButton(self)
        self._btn_text.clicked.connect(self._on_text)

        self._btn_hex = QPushButton(self)
        self._btn_hex.clicked.connect(self._on_hex)

        self._btn_cancel = QPushButton(self)
        self._btn_cancel.clicked.connect(self.reject)

        btn_layout.addStretch()
        btn_layout.addWidget(self._btn_open)
        btn_layout.addWidget(self._btn_text)
        btn_layout.addWidget(self._btn_hex)
        btn_layout.addWidget(self._btn_browse)
        btn_layout.addWidget(self._btn_cancel)
        layout.addLayout(btn_layout)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        name = self._selected_app_name
        filename = os.path.basename(self._filepath)
        if self._mode == "edit":
            title = tr("Edit — No Built-in Editor")
            self.setWindowTitle(title)
            self._header_bar.set_title(title)
            btn_open_text = safe_tr("Edit with %s", name)
            self._btn_text.setToolTip(tr("Open with built-in text editor"))
        else:
            title = tr("View — No Built-in Viewer")
            self.setWindowTitle(title)
            self._header_bar.set_title(title)
            btn_open_text = safe_tr("View with %s", name)
            self._btn_text.setToolTip(tr("Open with built-in text viewer"))
        self._header_bar.set_subtitle(safe_tr(
            'No built-in handler for "%s" files.\n\n'
            "Found external application:",
            self._ext,
        ))
        self._file_label.setText(safe_tr("File: %s", f"<code>{filename}</code>"))
        self._remember_cb.setText(safe_tr('Always use %s for "%s" files', name, self._ext))
        self._remember_cb.setToolTip(
            safe_tr("Remember this choice so that next time, the file opens directly in %s.", name)
        )
        self._btn_open.setText(f"  {btn_open_text}  ")
        self._btn_browse.setText(tr("Browse…"))
        self._btn_browse.setToolTip(tr("Choose a different application"))
        self._btn_text.setText(tr("Open in Text Mode"))
        self._btn_hex.setText(tr("Open in Hex Mode"))
        self._btn_hex.setToolTip(tr("Open with built-in hex viewer"))
        self._btn_cancel.setText(tr("Cancel"))

    def _update_app_label(self, name: str, path: str) -> None:
        """Update the app info card with new name/path."""
        text = f"  📱  <b>{name}</b>"
        if path:
            text += f"<br>  <small>{path}</small>"
        self._app_label.setText(text)

    def _on_open(self) -> None:
        self._choice = ExternalAppChoice.OPEN_EXTERNAL
        self._remember = self._remember_cb.isChecked()
        self.accept()

    def _on_browse(self) -> None:
        """Let the user pick a custom application."""
        name, path = _browse_for_app(self)
        if not path:
            return  # User cancelled the file dialog

        # Update the dialog to reflect the chosen app
        self._selected_app_name = name
        self._selected_app_path = path
        self._update_app_label(name, path)
        self.retranslate_ui()

    def _on_text(self) -> None:
        self._choice = ExternalAppChoice.OPEN_TEXT
        self._remember = False
        self.accept()

    def _on_hex(self) -> None:
        self._choice = ExternalAppChoice.OPEN_HEX
        self._remember = False
        self.accept()


class NoExternalAppDialog(QDialog):
    """Dialog shown when no external app was found at all.

    Offers to browse for an app, open in hex mode, or cancel.
    """

    def __init__(
        self,
        filepath: str,
        mode: str = "view",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._filepath = filepath
        self._mode = mode
        self._choice: ExternalAppChoice = ExternalAppChoice.CANCEL
        self._remember: bool = False
        self._selected_app_name: str = ""
        self._selected_app_path: str = ""

        self._setup_ui()

    @property
    def choice(self) -> ExternalAppChoice:
        return self._choice

    @property
    def remember(self) -> bool:
        return self._remember

    @property
    def selected_app_name(self) -> str:
        return self._selected_app_name

    @property
    def selected_app_path(self) -> str:
        return self._selected_app_path

    def _setup_ui(self) -> None:
        # Raw extension; "(no extension)" is translated in retranslate_ui.
        self._raw_ext = os.path.splitext(self._filepath)[1].lower()

        self.setMinimumWidth(400)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(space("md"))
        layout.setContentsMargins(*insets("window"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Edit — No Handler Found") if self._mode == "edit" else tr("View — No Handler Found"),
            symbol_name="app",
            parent=self,
        )
        self._msg_label = self._header_bar.subtitle_label
        self._msg_label.setWordWrap(True)
        layout.addWidget(self._header_bar)

        file_card = DialogCardFrame(self)
        file_card_layout = QVBoxLayout(file_card)
        file_card_layout.setContentsMargins(*insets("lg", "md"))
        file_card_layout.setSpacing(space("xs"))

        self._file_label = QLabel(file_card)
        self._file_label.setTextFormat(Qt.TextFormat.RichText)
        bind_style(self._file_label, "color: {secondary};")
        file_card_layout.addWidget(self._file_label)
        layout.addWidget(file_card)

        # Remember checkbox (hidden until user browses an app)
        self._remember_cb = QCheckBox(self)
        self._remember_cb.setVisible(False)
        layout.addWidget(self._remember_cb)

        layout.addWidget(make_hairline_divider(self))

        self._btn_layout = QHBoxLayout()
        self._btn_layout.setSpacing(space("md"))

        self._btn_text = QPushButton(self)
        self._btn_text.setDefault(True)
        self._btn_text.clicked.connect(self._on_text)

        self._btn_browse = QPushButton(self)
        self._btn_browse.clicked.connect(self._on_browse)

        self._btn_hex = QPushButton(self)
        self._btn_hex.clicked.connect(self._on_hex)

        self._btn_cancel = QPushButton(self)
        self._btn_cancel.clicked.connect(self.reject)

        # Created on demand once the user has browsed for an application
        self._btn_open: Optional[QPushButton] = None

        self._btn_layout.addStretch()
        self._btn_layout.addWidget(self._btn_text)
        self._btn_layout.addWidget(self._btn_hex)
        self._btn_layout.addWidget(self._btn_browse)
        self._btn_layout.addWidget(self._btn_cancel)
        layout.addLayout(self._btn_layout)

        self.retranslate_ui()

    @property
    def _ext(self) -> str:
        return self._raw_ext or tr("(no extension)")

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        filename = os.path.basename(self._filepath)
        name = self._selected_app_name
        if self._mode == "edit":
            title = tr("Edit — No Handler Found")
            self.setWindowTitle(title)
            self._header_bar.set_title(title)
            self._btn_text.setToolTip(tr("Open with built-in text editor"))
        else:
            title = tr("View — No Handler Found")
            self.setWindowTitle(title)
            self._header_bar.set_title(title)
            self._btn_text.setToolTip(tr("Open with built-in text viewer"))
        if self._selected_app_path:
            self._header_bar.set_subtitle(
                safe_tr("Open with <b>%s</b>?", name)
                + f"<br><small>{self._selected_app_path}</small>"
            )
            self._btn_browse.setText(tr("Change…"))
        else:
            self._header_bar.set_subtitle(safe_tr(
                'No built-in handler or external application found for "%s" files.\n\n'
                "You can choose an application to open it, or use hex mode to inspect "
                "the raw binary content.",
                self._ext,
            ))
            self._btn_browse.setText(tr("Browse…"))
        self._file_label.setText(safe_tr("File: %s", f"<code>{filename}</code>"))
        self._remember_cb.setText(safe_tr('Always use %s for "%s" files', name, self._ext))
        self._remember_cb.setToolTip(
            safe_tr("Remember this choice so that next time, the file opens directly in %s.", name)
        )
        self._btn_text.setText(tr("Open in Text Mode"))
        self._btn_browse.setToolTip(tr("Choose an application to open this file"))
        self._btn_hex.setText(tr("Open in Hex Mode"))
        self._btn_cancel.setText(tr("Cancel"))
        if self._btn_open is not None:
            self._btn_open.setText(safe_tr("Open with %s", name))

    def _on_browse(self) -> None:
        """Let the user pick an application, then let them confirm opening with it."""
        name, path = _browse_for_app(self)
        if not path:
            return  # User cancelled

        self._selected_app_name = name
        self._selected_app_path = path
        self._choice = ExternalAppChoice.OPEN_CUSTOM

        # Show remember checkbox and ask
        self._remember_cb.setVisible(True)
        self._remember_cb.setChecked(False)

        # Instead of closing immediately, show the chosen app and an "Open" button
        # so the user can confirm or check "remember".
        if self._btn_open is None:
            self._btn_open = QPushButton(self)
            self._btn_open.setDefault(True)
            self._btn_open.clicked.connect(self._on_open_custom)
            # Insert after the stretch (index 0), before the other buttons
            self._btn_layout.insertWidget(1, self._btn_open)
        self.retranslate_ui()

    def _on_open_custom(self) -> None:
        self._choice = ExternalAppChoice.OPEN_CUSTOM
        self._remember = self._remember_cb.isChecked()
        self.accept()

    def _on_text(self) -> None:
        self._choice = ExternalAppChoice.OPEN_TEXT
        self.accept()

    def _on_hex(self) -> None:
        self._choice = ExternalAppChoice.OPEN_HEX
        self.accept()
