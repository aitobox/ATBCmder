"""OfficeUpsellBar — one line above an Office file that points to the full ATBOffice."""
from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QToolButton, QWidget

from atbcmder.core import office_bridge
from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import bind_style

from .theme_subscription import ThemeSubscription


class OfficeUpsellBar(QFrame):
    """Links to the ATBOffice website and, when it is installed, hands the file over to it.

    *before_open_external* runs before the hand-over and cancels it by returning False.
    """

    _dismissed: set[str] = set()  # modes closed by the user, until the application ends

    def __init__(
        self,
        mode: Literal["preview", "edit"],
        filepath: Callable[[], str],
        *,
        before_open_external: Callable[[], bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._mode = mode
        self._filepath = filepath
        self._before_open_external = before_open_external
        self._message = ""
        self.setObjectName("OfficeUpsellBar")
        bind_style(
            self,
            "#OfficeUpsellBar {{ background: {surface}; border-bottom: 1px solid {separator}; }}"
            f" #OfficeUpsellBar QLabel {{{{ color: {{secondary}}; font-size: {font_px('footnote')}px; }}}}",
        )

        self.message_label = QLabel(self)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.open_button = QPushButton(self)
        self.open_button.clicked.connect(self.open_in_atboffice)
        self.open_button.setVisible(office_bridge.detect_local_atboffice() is not None)
        self.website_button = QPushButton(self)
        self.website_button.clicked.connect(self.open_website)
        self.close_button = QToolButton(self)
        self.close_button.setAutoRaise(True)
        self.close_button.clicked.connect(self.dismiss)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("sm", "xs"))
        layout.setSpacing(space("sm"))
        layout.addWidget(self.message_label, 1)
        layout.addWidget(self.open_button)
        layout.addWidget(self.website_button)
        layout.addWidget(self.close_button)

        self._theme = ThemeSubscription(self)
        self._theme.bind(self._refresh_icon)
        self._refresh_icon()
        self.retranslate_ui()
        self.setVisible(mode not in self._dismissed)

    def open_website(self) -> None:
        QDesktopServices.openUrl(QUrl(office_bridge.OFFICE_WEBSITE_URL))

    def open_in_atboffice(self) -> None:
        """Open the file in the installed ATBOffice, unless the host cancels."""
        if self._before_open_external is not None and not self._before_open_external():
            return
        if not office_bridge.open_in_local_atboffice(self._filepath()):
            QMessageBox.warning(self, tr("Launch Failed"), tr("ATBOffice could not be started."))

    def dismiss(self) -> None:
        """Hide the bar for the rest of the session."""
        self._dismissed.add(self._mode)
        self.hide()

    def _refresh_icon(self, *_args: object) -> None:
        from ..utils import lucide_icon
        icon = lucide_icon("x", 16)
        if icon is not None:
            self.close_button.setIcon(icon)

    def _elide(self) -> None:
        width = self.message_label.width()
        self.message_label.setText(
            self.message_label.fontMetrics().elidedText(self._message, Qt.TextElideMode.ElideRight, width))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def retranslate_ui(self) -> None:
        self._message = (
            tr("Basic Office preview — Get full ATBOffice at office.aitobox.com")
            if self._mode == "preview"
            else tr("Basic Office editing — Get full ATBOffice at office.aitobox.com")
        )
        self.message_label.setToolTip(self._message)
        self.message_label.setAccessibleName(self._message)
        self.open_button.setText(tr("Open in ATBOffice"))
        self.website_button.setText(tr("Get ATBOffice"))
        self.website_button.setToolTip(office_bridge.OFFICE_WEBSITE_URL)
        self.close_button.setToolTip(tr("Close"))
        self.close_button.setAccessibleName(tr("Close"))
        self._elide()
