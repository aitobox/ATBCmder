"""
DSX plugin: PDF text extraction.
Uses ``pypdf`` or ``pdfplumber`` if available.
"""

from __future__ import annotations

from typing import Iterator


class PDFPlugin:
    """DSX plugin for PDF text extraction."""

    def name(self) -> str:
        return "PDF"

    def description(self) -> str:
        return "Extract text content from PDF files"

    def can_handle(self, filepath: str) -> bool:
        return filepath.lower().endswith(".pdf")

    def extract_content(self, filepath: str) -> Iterator[str]:
        try:
            from pypdf import PdfReader  # type: ignore[import-untyped]
        except ImportError:
            try:
                from pdfminer.high_level import extract_text  # type: ignore[import-untyped]
                text = extract_text(filepath)
                yield text
                return
            except ImportError:
                return
            except Exception:
                return
        try:
            reader = PdfReader(filepath)
            for page in reader.pages:
                yield page.extract_text() or ""
        except Exception:
            return

    def get_metadata(self, filepath: str) -> dict[str, str]:
        return {"format": "PDF"}