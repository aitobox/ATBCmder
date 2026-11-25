"""
DSX plugin: Office document text extraction (.docx, .xlsx).
"""

from __future__ import annotations

from typing import Iterator


class OfficePlugin:
    """DSX plugin for Office document text extraction."""

    def name(self) -> str:
        return "Office"

    def description(self) -> str:
        return "Extract text from .docx and .xlsx files"

    def can_handle(self, filepath: str) -> bool:
        ext = filepath.lower()
        return ext.endswith(".docx") or ext.endswith(".xlsx")

    def extract_content(self, filepath: str) -> Iterator[str]:
        ext = filepath.lower()
        if ext.endswith(".docx"):
            yield from self._extract_docx(filepath)
        elif ext.endswith(".xlsx"):
            yield from self._extract_xlsx(filepath)

    def _extract_docx(self, filepath: str) -> Iterator[str]:
        try:
            from docx import Document  # type: ignore[import-untyped]
            doc = Document(filepath)
            yield "\n".join(p.text for p in doc.paragraphs)
        except ImportError:
            return
        except Exception:
            return

    def _extract_xlsx(self, filepath: str) -> Iterator[str]:
        try:
            from openpyxl import load_workbook  # type: ignore[import-untyped]
            wb = load_workbook(filepath, read_only=True, data_only=True)
            try:
                for sheet in wb:
                    for row in sheet.iter_rows(values_only=True):
                        yield " ".join(str(c) for c in row if c is not None)
            finally:
                wb.close()
        except ImportError:
            return
        except Exception:
            return