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
from ..core import i18n
from ..core.license_service import get_license_service, LicenseState


class PaywallDialog(QDialog):
    """Presents license purchase, restoration, and trial countdown options."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.service = get_license_service()
        self.setWindowTitle(i18n.tr("Upgrade to ATBCmder Pro"))
        self.setFixedWidth(460)
        self.setWindowModality(Qt.NonModal)

        self._init_ui()
        self.service.state_changed.connect(self._on_state_changed)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # Message Body & Title
        state = self.service.check()
        if state == LicenseState.LICENSED:
            title_text = i18n.tr("✨ ATBCmder Pro Activated")
            info_text = i18n.tr(
                "You have full lifetime access to ATBCmder Pro.\n"
                "Thank you for supporting ATBCmder development!"
            )
        elif state == LicenseState.TRIAL_ACTIVE:
            title_text = i18n.tr("🎉 Support ATBCmder Development")
            days = self.service.days_remaining()
            info_text = i18n.tr(
                "You are currently in your 90-day free trial period (%d days remaining).\n"
                "Unlock lifetime access now to support ongoing updates!"
            ) % days
        else:
            title_text = i18n.tr("🎉 Support ATBCmder Development")
            info_text = i18n.tr(
                "Your 90-day free trial has expired.\n"
                "All features remain fully functional, but your support allows us to continue building ATBCmder!"
            )

        title_label = QLabel(title_text)
        title_font = title_label.font()
        title_font.setPointSize(16)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)

        self.info_label = QLabel(info_text)
        self.info_label.setWordWrap(True)
        self.info_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.info_label)

        # Price / License Status Box
        price_box = QWidget()
        price_box.setStyleSheet(
            "background-color: palette(alternate-base); border-radius: 8px; padding: 12px;"
        )
        price_layout = QVBoxLayout(price_box)
        if state == LicenseState.LICENSED:
            price_title = QLabel(i18n.tr("Lifetime License — Active"))
            price_desc = QLabel(i18n.tr("Licensed for all your Mac devices on the same Apple ID"))
        else:
            price_title = QLabel(i18n.tr("Lifetime License — One-time Purchase"))
            price_desc = QLabel(i18n.tr("Valid for all your Mac devices on the same Apple ID"))
        price_title.setAlignment(Qt.AlignCenter)
        font = price_title.font()
        font.setBold(True)
        price_title.setFont(font)
        price_desc.setAlignment(Qt.AlignCenter)
        price_layout.addWidget(price_title)
        price_layout.addWidget(price_desc)
        layout.addWidget(price_box)

        # Error / Status Label
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #d9534f;")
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
        button_layout.setSpacing(10)

        if state == LicenseState.LICENSED:
            self.later_button = QPushButton(i18n.tr("Close"))
            self.later_button.clicked.connect(self.accept)
        else:
            self.later_button = QPushButton(i18n.tr("Maybe Later"))
            self.later_button.clicked.connect(self.reject)

        self.restore_button = QPushButton(i18n.tr("Restore Purchases"))
        self.restore_button.clicked.connect(self._on_restore)

        self.purchase_button = QPushButton(i18n.tr("Buy Lifetime License"))
        self.purchase_button.setDefault(True)
        self.purchase_button.setStyleSheet(
            "QPushButton { background-color: #007aff; color: white; border-radius: 4px; padding: 6px 12px; font-weight: bold; }"
            "QPushButton:hover { background-color: #0062cc; }"
        )
        self.purchase_button.clicked.connect(self._on_purchase)
        if state == LicenseState.LICENSED:
            self.purchase_button.setVisible(False)

        button_layout.addWidget(self.later_button)
        button_layout.addStretch()
        button_layout.addWidget(self.restore_button)
        button_layout.addWidget(self.purchase_button)

        layout.addLayout(button_layout)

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
        self._set_loading(False)
        if success:
            self.accept()
        else:
            self.status_label.setText(error_msg or i18n.tr("Operation failed. Please try again."))
            self.status_label.setVisible(True)

    def done(self, r: int) -> None:
        try:
            self.service.state_changed.disconnect(self._on_state_changed)
        except (RuntimeError, TypeError):
            pass
        super().done(r)

    def _on_state_changed(self, state: LicenseState) -> None:
        if state == LicenseState.LICENSED:
            self.accept()
