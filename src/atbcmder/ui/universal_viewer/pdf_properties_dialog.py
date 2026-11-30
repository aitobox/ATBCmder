"""Dialog for viewing PDF document properties and metadata."""
from __future__ import annotations

import logging
import os
from typing import Callable, Optional
from PySide6.QtCore import QDate, QDateTime, Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTabWidget, QWidget, QFormLayout,
    QLineEdit
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space

try:
    from PySide6.QtPdf import QPdfDocument
    QTPDF_AVAILABLE = True
except ImportError:
    QTPDF_AVAILABLE = False

logger = logging.getLogger(__name__)


def _format_size(size_bytes: int) -> str:
    """Format bytes into a human-readable string."""
    if size_bytes < 1024:
        return safe_tr("%d B", size_bytes)
    elif size_bytes < 1024 * 1024:
        return safe_tr("%.1f KB (%s bytes)", size_bytes / 1024, f"{size_bytes:,}")
    elif size_bytes < 1024 * 1024 * 1024:
        return safe_tr("%.2f MB (%s bytes)", size_bytes / (1024 * 1024), f"{size_bytes:,}")
    else:
        return safe_tr("%.2f GB (%s bytes)", size_bytes / (1024 * 1024 * 1024), f"{size_bytes:,}")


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
        self.setModal(True)
        self.resize(520, 420)

        self.doc = doc
        self.filepath = filepath
        # (label widget, label text factory, value widget, value factory or None)
        self._rows: list[tuple[QLabel, Callable[[], str], QLineEdit, Optional[Callable[[], str]]]] = []

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*insets("xl"))
        main_layout.setSpacing(space("lg"))

        self._tabs = QTabWidget(self)

        # Tab 1: Description / Metadata
        tab_desc = QWidget()
        form_desc = QFormLayout(tab_desc)
        form_desc.setContentsMargins(*insets("lg"))
        form_desc.setSpacing(space("md"))

        title = self._get_meta(QPdfDocument.MetaDataField.Title) if (QTPDF_AVAILABLE and doc) else ""
        author = self._get_meta(QPdfDocument.MetaDataField.Author) if (QTPDF_AVAILABLE and doc) else ""
        subject = self._get_meta(QPdfDocument.MetaDataField.Subject) if (QTPDF_AVAILABLE and doc) else ""
        keywords = self._get_meta(QPdfDocument.MetaDataField.Keywords) if (QTPDF_AVAILABLE and doc) else ""
        creator = self._get_meta(QPdfDocument.MetaDataField.Creator) if (QTPDF_AVAILABLE and doc) else ""
        producer = self._get_meta(QPdfDocument.MetaDataField.Producer) if (QTPDF_AVAILABLE and doc) else ""
        created = self._get_meta(QPdfDocument.MetaDataField.CreationDate) if (QTPDF_AVAILABLE and doc) else ""
        modified = self._get_meta(QPdfDocument.MetaDataField.ModificationDate) if (QTPDF_AVAILABLE and doc) else ""

        self._add_readonly_row(form_desc, lambda: tr("Title:"), title or "—")
        self._add_readonly_row(form_desc, lambda: tr("Author:"), author or "—")
        self._add_readonly_row(form_desc, lambda: tr("Subject:"), subject or "—")
        self._add_readonly_row(form_desc, lambda: tr("Keywords:"), keywords or "—")
        self._add_readonly_row(form_desc, lambda: tr("Creator:"), creator or "—")
        self._add_readonly_row(form_desc, lambda: tr("Producer:"), producer or "—")
        self._add_readonly_row(form_desc, lambda: tr("Created:"), str(created) if created else "—")
        self._add_readonly_row(form_desc, lambda: tr("Modified:"), str(modified) if modified else "—")

        self._tabs.addTab(tab_desc, "")

        # Tab 2: Document / File Details
        tab_details = QWidget()
        form_details = QFormLayout(tab_details)
        form_details.setContentsMargins(*insets("lg"))
        form_details.setSpacing(space("md"))

        filename = os.path.basename(filepath)
        size_bytes: Optional[int] = None
        if os.path.exists(filepath):
            try:
                size_bytes = os.path.getsize(filepath)
            except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                pass

        page_count = doc.pageCount() if doc else 0
        page_point_size = None
        if doc and page_count > 0:
            try:
                page_point_size = doc.pagePointSize(0)
            except Exception as exc:  # Page size shows as a dash.
                logger.debug("Failed to read PDF page point size: %s", exc)

        def _size_text() -> str:
            return _format_size(size_bytes) if size_bytes is not None else "—"

        def _page_size_text() -> str:
            if page_point_size is None:
                return "—"
            try:
                return _format_page_size(page_point_size)
            except Exception:  # Page size shows as a dash.
                return "—"

        protected = bool(doc and doc.password())

        self._add_readonly_row(form_details, lambda: tr("File Name:"), filename)
        self._add_readonly_row(form_details, lambda: tr("Location:"), filepath)
        self._add_readonly_row(form_details, lambda: tr("File Size:"), _size_text)
        self._add_readonly_row(form_details, lambda: tr("Page Count:"), str(page_count))
        self._add_readonly_row(form_details, lambda: tr("Page Size (Page 1):"), _page_size_text)
        self._add_readonly_row(
            form_details,
            lambda: tr("Security:"),
            lambda: tr("Password Protected") if protected else tr("None"),
        )

        self._tabs.addTab(tab_details, "")

        main_layout.addWidget(self._tabs)

        # Close button
        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self._close_btn = QPushButton(self)
        self._close_btn.setDefault(True)
        self._close_btn.clicked.connect(self.accept)
        btn_box.addWidget(self._close_btn)
        main_layout.addLayout(btn_box)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        self.setWindowTitle(tr("Document Properties"))
        self._tabs.setTabText(0, tr("Description"))
        self._tabs.setTabText(1, tr("Details"))
        for label, label_fn, line, value_fn in self._rows:
            label.setText(label_fn())
            if value_fn is not None:
                line.setText(value_fn())
                line.setCursorPosition(0)
        self._close_btn.setText(tr("Close"))

    def _get_meta(self, field) -> str:
        if not self.doc:
            return ""
        try:
            val = self.doc.metaData(field)
            if val is None:
                return ""
            if isinstance(val, (QDateTime, QDate)):
                return val.toString(Qt.DateFormat.ISODate) if val.isValid() else ""
            return str(val)
        except Exception:  # Field shows as blank.
            return ""

    def _add_readonly_row(
        self,
        form: QFormLayout,
        label_fn: Callable[[], str],
        value: str | Callable[[], str],
    ) -> None:
        """Add a label/read-only value row; callables are re-evaluated on retranslate."""
        line = QLineEdit(self)
        value_fn = value if callable(value) else None
        line.setText(value_fn() if value_fn else value)
        line.setReadOnly(True)
        line.setCursorPosition(0)
        line.setStyleSheet("background-color: transparent; border: none;")
        label = QLabel(label_fn())
        form.addRow(label, line)
        self._rows.append((label, label_fn, line, value_fn))
