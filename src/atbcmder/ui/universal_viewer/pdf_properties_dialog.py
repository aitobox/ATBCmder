"""Dialog for viewing PDF document properties and metadata."""
from __future__ import annotations

import os
from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTabWidget, QWidget, QFormLayout,
    QLineEdit, QTextEdit
)
from PySide6.QtCore import Qt

from atbcmder.core.i18n import tr

try:
    from PySide6.QtPdf import QPdfDocument
    QTPDF_AVAILABLE = True
except ImportError:
    QTPDF_AVAILABLE = False


def _format_size(size_bytes: int) -> str:
    """Format bytes into a human-readable string."""
    if size_bytes < 1024:
        return tr("%d B") % size_bytes
    elif size_bytes < 1024 * 1024:
        return tr("%.1f KB (%s bytes)") % (size_bytes / 1024, f"{size_bytes:,}")
    elif size_bytes < 1024 * 1024 * 1024:
        return tr("%.2f MB (%s bytes)") % (size_bytes / (1024 * 1024), f"{size_bytes:,}")
    else:
        return tr("%.2f GB (%s bytes)") % (size_bytes / (1024 * 1024 * 1024), f"{size_bytes:,}")


def _format_page_size(point_size) -> str:
    """Convert QSizeF (points: 1/72 inch) to pt, mm, and inches."""
    if not point_size or point_size.width() <= 0 or point_size.height() <= 0:
        return tr("Unknown")
    w_pt, h_pt = point_size.width(), point_size.height()
    w_mm, h_mm = w_pt * 25.4 / 72.0, h_pt * 25.4 / 72.0
    w_in, h_in = w_pt / 72.0, h_pt / 72.0

    # Common standard detection
    std_name = ""
    # A4: 595.28 x 841.89 pt
    if abs(w_pt - 595.3) < 5 and abs(h_pt - 841.9) < 5:
        std_name = f" ({tr('A4')})"
    elif abs(w_pt - 841.9) < 5 and abs(h_pt - 595.3) < 5:
        std_name = f" ({tr('A4 Landscape')})"
    # Letter: 612 x 792 pt
    elif abs(w_pt - 612) < 5 and abs(h_pt - 792) < 5:
        std_name = f" ({tr('Letter')})"
    elif abs(w_pt - 792) < 5 and abs(h_pt - 612) < 5:
        std_name = f" ({tr('Letter Landscape')})"

    return f"{w_mm:.1f} × {h_mm:.1f} mm / {w_in:.2f} × {h_in:.2f} in{std_name} ({int(w_pt)} × {int(h_pt)} pt)"


class PdfPropertiesDialog(QDialog):
    """Dialog displaying detailed metadata and technical attributes of a PDF file."""

    def __init__(
        self,
        doc: Optional[QPdfDocument],
        filepath: str,
        parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Document Properties"))
        self.setModal(True)
        self.resize(520, 420)

        self.doc = doc
        self.filepath = filepath

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        tabs = QTabWidget(self)

        # Tab 1: Description / Metadata
        tab_desc = QWidget()
        form_desc = QFormLayout(tab_desc)
        form_desc.setContentsMargins(12, 12, 12, 12)
        form_desc.setSpacing(8)

        title = self._get_meta(QPdfDocument.MetaDataField.Title) if (QTPDF_AVAILABLE and doc) else ""
        author = self._get_meta(QPdfDocument.MetaDataField.Author) if (QTPDF_AVAILABLE and doc) else ""
        subject = self._get_meta(QPdfDocument.MetaDataField.Subject) if (QTPDF_AVAILABLE and doc) else ""
        keywords = self._get_meta(QPdfDocument.MetaDataField.Keywords) if (QTPDF_AVAILABLE and doc) else ""
        creator = self._get_meta(QPdfDocument.MetaDataField.Creator) if (QTPDF_AVAILABLE and doc) else ""
        producer = self._get_meta(QPdfDocument.MetaDataField.Producer) if (QTPDF_AVAILABLE and doc) else ""
        created = self._get_meta(QPdfDocument.MetaDataField.CreationDate) if (QTPDF_AVAILABLE and doc) else ""
        modified = self._get_meta(QPdfDocument.MetaDataField.ModificationDate) if (QTPDF_AVAILABLE and doc) else ""

        self._add_readonly_row(form_desc, tr("Title:"), title or "—")
        self._add_readonly_row(form_desc, tr("Author:"), author or "—")
        self._add_readonly_row(form_desc, tr("Subject:"), subject or "—")
        self._add_readonly_row(form_desc, tr("Keywords:"), keywords or "—")
        self._add_readonly_row(form_desc, tr("Creator:"), creator or "—")
        self._add_readonly_row(form_desc, tr("Producer:"), producer or "—")
        self._add_readonly_row(form_desc, tr("Created:"), str(created) if created else "—")
        self._add_readonly_row(form_desc, tr("Modified:"), str(modified) if modified else "—")

        tabs.addTab(tab_desc, tr("Description"))

        # Tab 2: Document / File Details
        tab_details = QWidget()
        form_details = QFormLayout(tab_details)
        form_details.setContentsMargins(12, 12, 12, 12)
        form_details.setSpacing(8)

        filename = os.path.basename(filepath)
        size_str = "—"
        if os.path.exists(filepath):
            try:
                size_bytes = os.path.getsize(filepath)
                size_str = _format_size(size_bytes)
            except OSError:
                pass

        page_count = doc.pageCount() if doc else 0
        page_size_str = "—"
        if doc and page_count > 0:
            try:
                page_size_str = _format_page_size(doc.pagePointSize(0))
            except Exception:
                pass

        self._add_readonly_row(form_details, tr("File Name:"), filename)
        self._add_readonly_row(form_details, tr("Location:"), filepath)
        self._add_readonly_row(form_details, tr("File Size:"), size_str)
        self._add_readonly_row(form_details, tr("Page Count:"), str(page_count))
        self._add_readonly_row(form_details, tr("Page Size (Page 1):"), page_size_str)
        self._add_readonly_row(form_details, tr("Security:"), tr("Password Protected") if (doc and doc.password()) else tr("None"))

        tabs.addTab(tab_details, tr("Details"))

        main_layout.addWidget(tabs)

        # Close button
        btn_box = QHBoxLayout()
        btn_box.addStretch()
        close_btn = QPushButton(tr("Close"), self)
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        btn_box.addWidget(close_btn)
        main_layout.addLayout(btn_box)

    def _get_meta(self, field) -> str:
        if not self.doc:
            return ""
        try:
            val = self.doc.metaData(field)
            return str(val) if val is not None else ""
        except Exception:
            return ""

    def _add_readonly_row(self, form: QFormLayout, label_text: str, value: str) -> None:
        line = QLineEdit(self)
        line.setText(value)
        line.setReadOnly(True)
        line.setCursorPosition(0)
        line.setStyleSheet("background-color: transparent; border: none;")
        form.addRow(QLabel(label_text), line)
