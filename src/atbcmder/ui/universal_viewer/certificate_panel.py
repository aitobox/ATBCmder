"""CertificatePanel — certificates, signing requests and PKCS#12 containers as readable cards."""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHeaderView,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr

from .base_panel import ViewerCapabilities
from .certificate_reader import (
    MAX_FILE_BYTES,
    PKCS12_EXTENSIONS,
    CertificateEntry,
    PasswordRequired,
    read_certificates,
)
from .fact_card import Badge, CardArea, Fact
from .panel_job import JobContext
from .pdf_password_dialog import PdfPasswordDialog
from .structured_panel import StructuredPanel, ViewerFileError, local_date
from .viewer_palette import ViewerPalette


class CertificatePanel(StructuredPanel):
    """Lists every entry of the file as a chain; the selected one is shown in full."""

    SUPPORTED_EXTENSIONS = frozenset({".pem", ".crt", ".cer", ".der", ".csr", ".p12", ".pfx"})
    REQUIRED_PACKAGES = ["cryptography"]
    CAPABILITIES = ViewerCapabilities.EDIT_HANDOFF

    def build_ui(self, content: QWidget) -> None:
        self.unlock_button = QPushButton(self.banner)
        self.unlock_button.clicked.connect(self.ask_password)
        self.unlock_button.hide()
        banner_layout = self.banner.layout()
        assert banner_layout is not None
        banner_layout.addWidget(self.unlock_button)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Vertical, content)
        self.tree = QTreeWidget(self.splitter)
        self.tree.setColumnCount(1)
        self.tree.setHeaderHidden(True)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tree.currentItemChanged.connect(self._on_current_item)
        self.cards = CardArea(1, self.splitter)
        self.card = self.cards.cards[0]
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([110, 400])
        layout.addWidget(self.splitter)

    # -- loading -----------------------------------------------------------

    def read_file(self, ctx: JobContext, filepath: str) -> list[CertificateEntry]:
        return self._read(ctx, filepath, None)

    @staticmethod
    def _read(ctx: JobContext, filepath: str, password: Optional[str]) -> list[CertificateEntry]:
        if os.path.getsize(filepath) > MAX_FILE_BYTES:
            raise ViewerFileError(tr("This file contains no readable certificate."))
        with open(filepath, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES)
        pkcs12 = filepath.lower().endswith(PKCS12_EXTENSIONS)
        return read_certificates(data, pkcs12=pkcs12, password=password, ctx=ctx)

    def describe_error(self, error: Exception) -> str:
        if isinstance(error, PasswordRequired):
            if error.wrong:
                return tr("Incorrect password. Please try again.")
            return tr("This file is password-protected.")
        return super().describe_error(error)

    def _on_error(self, error: Exception) -> None:
        super()._on_error(error)
        self.unlock_button.setVisible(isinstance(error, PasswordRequired))

    def ask_password(self) -> None:
        """Ask for the password of an encrypted container and read it again."""
        dialog = PdfPasswordDialog(filename=os.path.basename(self.filepath), parent=self)
        dialog.remember_chk.hide()
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.unlock(dialog.get_password())
        finally:
            dialog.password_input.clear()
            dialog.deleteLater()

    def unlock(self, password: str) -> None:
        """Read the current file with *password*, which is not kept."""
        filepath = self.filepath
        self._reset()
        self._job.start(
            lambda ctx: self._read(ctx, filepath, password), on_done=self._on_done, on_error=self._on_error)

    def clear_content(self) -> None:
        self.unlock_button.hide()
        self.tree.clear()
        self.cards.clear_cards()

    # -- display -----------------------------------------------------------

    def show_result(self, result: list[CertificateEntry]) -> None:
        self.tree.clear()
        items = [QTreeWidgetItem([entry.friendly_name or entry.title]) for entry in result]
        for position, (entry, item) in enumerate(zip(result, items, strict=True)):
            item.setData(0, Qt.ItemDataRole.UserRole, position)
            item.setToolTip(0, entry.subject or entry.title)
            if entry.parent is None:
                self.tree.addTopLevelItem(item)
            else:
                items[entry.parent].addChild(item)
        self.tree.expandAll()
        self.tree.setVisible(len(result) > 1)
        first = next((i for i, entry in enumerate(result) if entry.kind != "key"), 0)
        self.tree.setCurrentItem(items[first])
        expired = sum(entry.validity() == "expired" for entry in result)
        self.show_banner(safe_tr("Expired certificates: %d", expired) if expired and len(result) > 1 else "")

    def _on_current_item(self, item: Optional[QTreeWidgetItem], _previous: Optional[QTreeWidgetItem]) -> None:
        if item is None or not self._result:
            return
        entry: CertificateEntry = self._result[item.data(0, Qt.ItemDataRole.UserRole)]
        self.cards.set_card(0, entry.title, self._facts(entry), self._badges(entry))
        self.cards.verticalScrollBar().setValue(0)

    @staticmethod
    def _badges(entry: CertificateEntry) -> list[Badge]:
        badges = []
        state = entry.validity()
        if state == "expired":
            badges.append(Badge(tr("Expired"), "error"))
        elif state == "future":
            badges.append(Badge(tr("Not yet valid"), "warn"))
        elif state == "expiring":
            badges.append(Badge(safe_tr("Expires in %d days", entry.days_left()), "warn"))
        elif state == "valid":
            badges.append(Badge(tr("Valid"), "ok"))
        if entry.is_authority:
            badges.append(Badge(tr("Certificate authority")))
        if entry.self_signed:
            badges.append(Badge(tr("Self-signed")))
        return badges

    @staticmethod
    def _facts(entry: CertificateEntry) -> list[Fact]:
        kinds = {"request": tr("Certificate request"), "certificate": "X.509 v" + entry.version}
        if entry.kind == "key":
            return [Fact(tr("Details"), tr("The key itself is not shown."))]
        return [
            Fact(tr("Problem"), entry.problem),
            Fact(tr("Type"), kinds.get(entry.kind, "")),
            Fact(tr("Issued To"), entry.subject, copyable=True),
            Fact(tr("Issuer"), entry.issuer, copyable=True),
            Fact(tr("Valid from"), local_date(entry.not_before)),
            Fact(tr("Valid until"), local_date(entry.not_after)),
            Fact(tr("Alternative names"), "\n".join(entry.names), copyable=True),
            Fact(tr("Public key"), entry.key),
            Fact(tr("Signature algorithm"), entry.signature),
            Fact(tr("Usage"), ", ".join(entry.usages)),
            Fact(tr("Serial number"), entry.serial, mono=True, copyable=True),
            Fact("SHA-256", entry.sha256, mono=True, copyable=True),
            Fact("SHA-1", entry.sha1, mono=True, copyable=True),
        ]

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.tree.setStyleSheet(
            f"QTreeWidget {{ background: {pal.header_bg}; color: {pal.body_fg}; border: none; "
            f"border-bottom: 1px solid {pal.header_border}; }}"
            f"QTreeWidget::item:selected {{ background: {pal.accent}; color: {pal.on_accent}; }}")
        self.cards.apply_palette(pal)

    def focus_content(self) -> None:
        (self.tree if self.tree.isVisible() else self.cards).setFocus()

    def retranslate_ui(self) -> None:
        self.unlock_button.setText(tr("Unlock…"))
        self.tree.setAccessibleName(tr("Certificates"))
        super().retranslate_ui()
