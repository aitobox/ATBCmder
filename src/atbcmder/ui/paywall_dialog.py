"""
Paywall and License Purchase Dialog for ATBCmder.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QProgressBar,
    QWidget,
)
import shiboken6
from ..core.i18n import tr, safe_tr
from ..core.license_service import get_license_service, LicenseState
from ..core.theme_manager import ThemeManager
from ..core.theme_styles import accent_button_qss
from .theme_binding import bind_style, bind_theme
from atbcmder.core.theme_metrics import font_px, insets, space


class PaywallDialog(QDialog):
    """Presents license purchase, restoration, and trial countdown options."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._closed = False
        self.service = get_license_service()
        self.setFixedWidth(560)
        self.setMinimumHeight(340)
        self.setWindowModality(Qt.NonModal)

        self._init_ui()
        self.retranslate_ui()
        self.service.state_changed.connect(self._on_state_changed)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("xxl"))
        layout.setSpacing(space("xl"))

        # Message Body & Title
        self.title_label = QLabel()
        title_font = self.title_label.font()
        title_font.setPointSize(16)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.title_label)

        self.info_label = QLabel()
        self.info_label.setWordWrap(True)
        self.info_label.setAlignment(Qt.AlignCenter)
        info_font = self.info_label.font()
        info_font.setPointSize(13)
        self.info_label.setFont(info_font)
        layout.addWidget(self.info_label)

        # Price / License Status Box
        self.price_box = QWidget()
        self.price_box.setObjectName("PriceBox")
        self.price_box.setStyleSheet(
            "#PriceBox { background-color: palette(alternate-base); border-radius: 8px; }"
        )
        price_layout = QVBoxLayout(self.price_box)
        price_layout.setContentsMargins(*insets("window", "xl"))
        price_layout.setSpacing(space("md"))

        self.price_title = QLabel()
        self.price_title.setAlignment(Qt.AlignCenter)
        self.price_title.setStyleSheet(f"font-weight: bold; font-size: {font_px('callout')}px;")

        self.price_desc = QLabel()
        self.price_desc.setAlignment(Qt.AlignCenter)
        self.price_desc.setStyleSheet(f"font-size: {font_px('body')}px;")
        self.price_desc.setWordWrap(True)

        price_layout.addWidget(self.price_title)
        price_layout.addWidget(self.price_desc)
        layout.addWidget(self.price_box)

        # Error / Status Label
        self.status_label = QLabel("")
        bind_style(self.status_label, "color: {danger};")
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setVisible(False)
        layout.addWidget(self.status_label)

        # Progress bar (hidden by default)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)  # indeterminate spinner
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        # Action Buttons
        button_layout = QHBoxLayout()
        button_layout.setSpacing(space("lg"))

        self.later_button = QPushButton()
        self.later_button.setStyleSheet(
            f"QPushButton {{ border-radius: 6px; padding: 6px 14px; font-size: {font_px('body')}px; min-height: 20px; }}"
        )
        self.later_button.clicked.connect(self._on_later_clicked)

        self.restore_button = QPushButton()
        self.restore_button.setStyleSheet(
            f"QPushButton {{ border-radius: 6px; padding: 6px 14px; font-size: {font_px('body')}px; min-height: 20px; }}"
        )
        self.restore_button.clicked.connect(self._on_restore)

        self.purchase_button = QPushButton()
        self.purchase_button.setDefault(True)
        bind_theme(self.purchase_button, self._style_purchase_button)
        self.purchase_button.clicked.connect(self._on_purchase)

        button_layout.addWidget(self.later_button)
        button_layout.addStretch()
        button_layout.addWidget(self.restore_button)
        button_layout.addWidget(self.purchase_button)

        layout.addLayout(button_layout)

    def _style_purchase_button(self) -> None:
        self.purchase_button.setStyleSheet(accent_button_qss(
            ThemeManager.instance().tokens(), extra=f"font-size: {font_px('body')}px; min-height: 20px;"
        ))

    def retranslate_ui(self) -> None:
        """Apply localized strings to dialog widgets based on current license state."""
        self.setWindowTitle(tr("Upgrade to ATBCmder Pro"))

        state = self.service.check()
        if state == LicenseState.LICENSED:
            self.title_label.setText(tr("✨ ATBCmder Pro Activated"))
            self.info_label.setText(
                tr(
                    "You have full lifetime access to ATBCmder Pro.\n"
                    "Thank you for supporting ATBCmder development!"
                )
            )
            self.price_title.setText(tr("Lifetime License — Active"))
            self.price_desc.setText(tr("Licensed for all your Mac devices on the same Apple ID"))
            self.later_button.setText(tr("Close"))
            self.later_button.setToolTip(tr("Close dialog"))
            self.purchase_button.setVisible(False)
        elif state == LicenseState.TRIAL_ACTIVE:
            self.title_label.setText(tr("🎉 Support ATBCmder Development"))
            days = self.service.days_remaining()
            self.info_label.setText(
                safe_tr(
                    "You are currently in your 90-day free trial period (%d days remaining).\n"
                    "Unlock lifetime access now to support ongoing updates!",
                    days,
                )
            )
            self.price_title.setText(tr("Lifetime License — One-time Purchase"))
            self.price_desc.setText(tr("Valid for all your Mac devices on the same Apple ID"))
            self.later_button.setText(tr("Maybe Later"))
            self.later_button.setToolTip(tr("Dismiss dialog and continue trial"))
            self.purchase_button.setText(tr("Buy Lifetime License"))
            self.purchase_button.setToolTip(tr("Purchase lifetime license via Mac App Store"))
            self.purchase_button.setVisible(True)
        elif state == LicenseState.TRIAL_EXPIRED:
            self.title_label.setText(tr("🎉 Support ATBCmder Development"))
            self.info_label.setText(
                tr(
                    "Your 90-day free trial has expired.\n"
                    "All features remain fully functional, but your support allows us to continue building ATBCmder!"
                )
            )
            self.price_title.setText(tr("Lifetime License — One-time Purchase"))
            self.price_desc.setText(tr("Valid for all your Mac devices on the same Apple ID"))
            self.later_button.setText(tr("Maybe Later"))
            self.later_button.setToolTip(tr("Dismiss dialog"))
            self.purchase_button.setText(tr("Buy Lifetime License"))
            self.purchase_button.setToolTip(tr("Purchase lifetime license via Mac App Store"))
            self.purchase_button.setVisible(True)
        else:
            self.title_label.setText(tr("🎉 Support ATBCmder Development"))
            self.info_label.setText(tr("License: Unregistered"))
            self.price_title.setText(tr("Lifetime License — One-time Purchase"))
            self.price_desc.setText(tr("Valid for all your Mac devices on the same Apple ID"))
            self.later_button.setText(tr("Maybe Later"))
            self.later_button.setToolTip(tr("Dismiss dialog"))
            self.purchase_button.setText(tr("Buy Lifetime License"))
            self.purchase_button.setToolTip(tr("Purchase lifetime license via Mac App Store"))
            self.purchase_button.setVisible(True)

        self.restore_button.setText(tr("Restore Purchases"))
        self.restore_button.setToolTip(tr("Restore previously purchased license from your Apple ID"))

    def _on_later_clicked(self) -> None:
        state = self.service.check()
        if state == LicenseState.LICENSED:
            self.accept()
        else:
            self.reject()

    def _set_loading(self, loading: bool) -> None:
        self.purchase_button.setEnabled(not loading)
        self.restore_button.setEnabled(not loading)
        self.later_button.setEnabled(not loading)
        self.progress_bar.setVisible(loading)
        if loading:
            self.status_label.setVisible(False)

    def _on_purchase(self) -> None:
        self._set_loading(True)
        self.service.purchase(self._on_purchase_complete)

    def _on_restore(self) -> None:
        self._set_loading(True)
        self.service.restore(self._on_purchase_complete)

    def _on_purchase_complete(self, success: bool, error_msg: str | None) -> None:
        if self._closed or not shiboken6.isValid(self):
            return
        self._set_loading(False)
        if success:
            self.accept()
        else:
            self.status_label.setText(error_msg or tr("Operation failed. Please try again."))
            self.status_label.setVisible(True)

    def _disconnect_service_signals(self) -> None:
        # done() and closeEvent() both land here; disconnect only once.
        if self._closed:
            return
        self._closed = True
        try:
            self.service.state_changed.disconnect(self._on_state_changed)
        except (RuntimeError, TypeError):
            pass

    def done(self, r: int) -> None:
        self._disconnect_service_signals()
        super().done(r)

    def closeEvent(self, event) -> None:
        self._disconnect_service_signals()
        super().closeEvent(event)

    def _on_state_changed(self, state: LicenseState) -> None:
        if self._closed or not shiboken6.isValid(self):
            return
        if state == LicenseState.LICENSED:
            self.accept()
        else:
            self.retranslate_ui()
