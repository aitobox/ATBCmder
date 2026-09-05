# Office Document & Spreadsheet Preview Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide responsive, memory-safe preview support for common office documents and spreadsheets (`.csv`, `.tsv`, `.xlsx`, `.xls`, `.docx`, `.doc`, `.rtf`, `.odt`, `.pptx`, `.ppt`) in ATBCmder's F3 viewer (`UniversalViewerDialog`) and Quick View panel (`QuickViewPanel`).

**Architecture:** Domain-specific viewer panels (`SpreadsheetPanel`, `DocumentPanel`, `PresentationPanel`) adhering to `BaseViewerPanel`. Spreadsheets use a virtual `QAbstractTableModel` with lazy batch streaming (`canFetchMore` / `fetchMore`) and multi-sheet tabs. Documents and presentations use `QTextBrowser` with structured typography and slide cards.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), `openpyxl`, `python-docx`, `python-pptx`, standard library `csv`, macOS `textutil` CLI fallback.

**Spec:** `docs/superpowers/specs/2026-09-05-office-document-preview-design.md`

## Global Constraints

- Python 3.12+ with complete type hints on all functions and methods.
- i18n is mandatory: wrap all user-facing strings in `tr(...)` and implement `retranslate_ui()`.
- Error handling: no bare `except:`; catch specific IO/Zip/Encoding exceptions and gracefully render warning banners.
- Large file safety: Never load unbounded rows into memory at once; use virtual lazy loading with 500 rows per batch.
- Qt thread safety: All UI widgets must remain responsive; background workers or generators must not freeze event loop.

---

### Task 1: SpreadsheetPanel & VirtualSpreadsheetModel

**Files:**
- Create: `src/atbcmder/ui/universal_viewer/spreadsheet_panel.py`
- Test: `tests/test_universal_viewer_spreadsheet.py`

**Interfaces:**
- Consumes: `BaseViewerPanel` from `src.atbcmder.ui.universal_viewer.base_panel`
- Produces: `SpreadsheetPanel(BaseViewerPanel)`, `VirtualSpreadsheetModel(QAbstractTableModel)`
  - `SpreadsheetPanel.SUPPORTED_EXTENSIONS = frozenset({".csv", ".tsv", ".xlsx", ".xls"})`
  - `SpreadsheetPanel.load(filepath: str) -> None`
  - `SpreadsheetPanel.cleanup() -> None`
  - `SpreadsheetPanel.copy_selection_to_clipboard() -> None`

- [ ] **Step 1: Write the failing tests for VirtualSpreadsheetModel and CSV / XLSX extraction**

```python
# tests/test_universal_viewer_spreadsheet.py
import os
import csv
import pytest
from PySide6.QtCore import Qt
from atbcmder.ui.universal_viewer.spreadsheet_panel import (
    VirtualSpreadsheetModel,
    SpreadsheetPanel,
)

def test_virtual_spreadsheet_model_lazy_loading(qapp):
    # Generate 1500 rows of test data generator
    def row_gen():
        for i in range(1500):
            yield [f"R{i}C0", f"R{i}C1", str(i * 10)]

    model = VirtualSpreadsheetModel(row_gen(), batch_size=500)
    assert model.rowCount() == 500
    assert model.columnCount() == 3
    assert model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole) == "R0C0"
    assert model.canFetchMore() is True

    model.fetchMore()
    assert model.rowCount() == 1000
    assert model.canFetchMore() is True

    model.fetchMore()
    assert model.rowCount() == 1500
    assert model.canFetchMore() is False

def test_csv_sniff_and_load(tmp_path, qapp):
    csv_file = tmp_path / "sample.csv"
    with open(csv_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Name", "Age", "City"])
        writer.writerow(["Alice", "30", "Beijing"])
        writer.writerow(["Bob", "25", "Shanghai"])

    panel = SpreadsheetPanel()
    panel.load(str(csv_file))
    assert panel.is_loaded is True
    model = panel.table_view.model()
    assert model.rowCount() == 3
    assert model.columnCount() == 3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_universal_viewer_spreadsheet.py -v`
Expected: FAIL (ModuleNotFoundError / cannot import name)

- [ ] **Step 3: Implement SpreadsheetPanel & VirtualSpreadsheetModel**

Implement `VirtualSpreadsheetModel` and `SpreadsheetPanel` in `src/atbcmder/ui/universal_viewer/spreadsheet_panel.py`:
- Handle CSV auto-sniffing (UTF-8, GB18030, Latin-1 encodings; comma, semicolon, tab, pipe delimiters).
- Stream XLSX using `openpyxl.load_workbook(filepath, read_only=True, data_only=True)`.
- Populate `QTabBar` with sheet names; switch models on tab change.
- Handle selection copy (`Ctrl+C`) as TSV to clipboard.
- Provide graceful banner if `.xls` cannot be loaded or file is corrupted.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_universal_viewer_spreadsheet.py -v`
Expected: PASS

- [ ] **Step 5: Commit Task 1**

```bash
git add src/atbcmder/ui/universal_viewer/spreadsheet_panel.py tests/test_universal_viewer_spreadsheet.py
git commit -m "feat(viewer): add SpreadsheetPanel with virtual lazy loading for CSV and Excel"
```

---

### Task 2: Refactor DocumentPanel for DOCX / DOC / RTF / ODT

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/document_panel.py`
- Test: `tests/test_universal_viewer_document.py`

**Interfaces:**
- Consumes: `BaseViewerPanel` from `src.atbcmder.ui.universal_viewer.base_panel`
- Produces: `DocumentPanel(BaseViewerPanel)`
  - `DocumentPanel.SUPPORTED_EXTENSIONS = frozenset({".docx", ".doc", ".rtf", ".odt"})`
  - `DocumentPanel.load(filepath: str) -> None`
  - `DocumentPanel.search(text: str) -> bool`

- [ ] **Step 1: Write failing test for structured DOCX / DOC document parsing**

```python
# tests/test_universal_viewer_document.py
import docx
import pytest
from atbcmder.ui.universal_viewer.document_panel import DocumentPanel

def test_docx_structured_parsing(tmp_path, qapp):
    doc_path = tmp_path / "test.docx"
    doc = docx.Document()
    doc.add_heading("Document Title", level=0)
    doc.add_heading("Section 1", level=1)
    doc.add_paragraph("This is a paragraph of text.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Header A"
    table.cell(0, 1).text = "Header B"
    table.cell(1, 0).text = "Val 1"
    table.cell(1, 1).text = "Val 2"
    doc.save(str(doc_path))

    panel = DocumentPanel()
    panel.load(str(doc_path))
    assert panel.is_loaded is True
    html = panel.browser.toHtml()
    assert "Document Title" in html
    assert "Section 1" in html
    assert "Header A" in html
    assert "Val 1" in html
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_universal_viewer_document.py -v`
Expected: FAIL (existing DocumentPanel does not parse headings/tables into HTML)

- [ ] **Step 3: Implement enhanced DocumentPanel**

In `src/atbcmder/ui/universal_viewer/document_panel.py`:
- Implement `_parse_docx(filepath)` to extract headings, paragraphs, bullet/numbered lists, and tables formatted into clean HTML.
- Implement `_parse_doc(filepath)`: on macOS, invoke `textutil -convert html -stdout`; fallback to plain text extraction.
- Apply modern CSS styling (`font-family`, line spacing, table borders, zebra striping, padding).
- Catch `BadZipFile` and corrupted file exceptions with a user-friendly error banner.
- Implement `retranslate_ui()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_universal_viewer_document.py -v`
Expected: PASS

- [ ] **Step 5: Commit Task 2**

```bash
git add src/atbcmder/ui/universal_viewer/document_panel.py tests/test_universal_viewer_document.py
git commit -m "feat(viewer): enhance DocumentPanel with structured DOCX and macOS textutil DOC rendering"
```

---

### Task 3: PresentationPanel for PPTX / PPT

**Files:**
- Create: `src/atbcmder/ui/universal_viewer/presentation_panel.py`
- Test: `tests/test_universal_viewer_presentation.py`

**Interfaces:**
- Consumes: `BaseViewerPanel` from `src.atbcmder.ui.universal_viewer.base_panel`
- Produces: `PresentationPanel(BaseViewerPanel)`
  - `PresentationPanel.SUPPORTED_EXTENSIONS = frozenset({".pptx", ".ppt"})`
  - `PresentationPanel.load(filepath: str) -> None`

- [ ] **Step 1: Write failing test for PPTX slide card parsing**

```python
# tests/test_universal_viewer_presentation.py
import pytest
from pptx import Presentation
from pptx.util import Inches
from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel

def test_pptx_slide_cards_parsing(tmp_path, qapp):
    pptx_path = tmp_path / "test.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Slide 1 Title"
    slide.placeholders[1].text = "Subtitle or body content"
    notes_slide = slide.notes_slide
    notes_slide.notes_text_frame.text = "Presenter note for slide 1"
    prs.save(str(pptx_path))

    panel = PresentationPanel()
    panel.load(str(pptx_path))
    assert panel.is_loaded is True
    html = panel.browser.toHtml()
    assert "Slide 1 Title" in html
    assert "Subtitle or body content" in html
    assert "Presenter note for slide 1" in html
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_universal_viewer_presentation.py -v`
Expected: FAIL (ModuleNotFoundError)

- [ ] **Step 3: Implement PresentationPanel**

In `src/atbcmder/ui/universal_viewer/presentation_panel.py`:
- Use `python-pptx` to extract slide titles, text blocks, bullet shapes, slide tables, and presenter notes.
- Format slides as distinct cards (`.slide-card`) with slide badges (`Slide X of Y`), bold titles, bullet lists, tables, and shaded notes callout.
- Add search and keyboard navigation support (`PageUp`, `PageDown`).
- Handle `.ppt` fallback outline extraction.
- Implement `retranslate_ui()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_universal_viewer_presentation.py -v`
Expected: PASS

- [ ] **Step 5: Commit Task 3**

```bash
git add src/atbcmder/ui/universal_viewer/presentation_panel.py tests/test_universal_viewer_presentation.py
git commit -m "feat(viewer): add PresentationPanel for slide card view of PPTX and PPT files"
```

---

### Task 4: Integration with UniversalViewerDialog & QuickViewPanel

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/dialog.py:190-255`
- Modify: `src/atbcmder/ui/universal_viewer/__init__.py`
- Modify: `src/atbcmder/ui/quick_view_panel.py:20-360`
- Test: `tests/test_universal_viewer_office_integration.py`

**Interfaces:**
- Routes `.csv`, `.tsv`, `.xlsx`, `.xls` -> `SpreadsheetPanel`
- Routes `.docx`, `.doc`, `.rtf`, `.odt` -> `DocumentPanel`
- Routes `.pptx`, `.ppt` -> `PresentationPanel`

- [ ] **Step 1: Write integration tests verifying panel detection in UniversalViewerDialog & QuickViewContainer**

```python
# tests/test_universal_viewer_office_integration.py
import pytest
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel
from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel
from atbcmder.ui.quick_view_panel import QuickViewContainer

def test_dialog_panel_detection(qapp):
    assert UniversalViewerDialog._panel_class_for_ext(None, ".csv") == SpreadsheetPanel
    assert UniversalViewerDialog._panel_class_for_ext(None, ".xlsx") == SpreadsheetPanel
    assert UniversalViewerDialog._panel_class_for_ext(None, ".docx") == DocumentPanel
    assert UniversalViewerDialog._panel_class_for_ext(None, ".pptx") == PresentationPanel

def test_quick_view_panel_detection(qapp, tmp_path):
    f = tmp_path / "test.csv"
    f.write_text("a,b,c\n1,2,3")
    qc = QuickViewContainer()
    panel = qc._create_viewer_panel(".csv", str(f))
    assert isinstance(panel, SpreadsheetPanel)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_universal_viewer_office_integration.py -v`
Expected: FAIL (assertion differences)

- [ ] **Step 3: Wire new panels into dialog.py, __init__.py, and quick_view_panel.py**

- In `src/atbcmder/ui/universal_viewer/__init__.py`: export `SpreadsheetPanel`, `DocumentPanel`, `PresentationPanel`.
- In `src/atbcmder/ui/universal_viewer/dialog.py`:
  - Update `_panel_class_for_ext` with new panels.
  - Update `_update_toolbar_for_panel` so search and mode toggle are configured properly.
- In `src/atbcmder/ui/quick_view_panel.py`:
  - Register `SpreadsheetPanel`, `DocumentPanel`, `PresentationPanel` in `_create_viewer_panel`.

- [ ] **Step 4: Run full test suite for universal viewer**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_universal_viewer* -v`
Expected: ALL PASS

- [ ] **Step 5: Commit Task 4**

```bash
git add src/atbcmder/ui/universal_viewer/dialog.py src/atbcmder/ui/universal_viewer/__init__.py src/atbcmder/ui/quick_view_panel.py tests/test_universal_viewer_office_integration.py
git commit -m "feat(viewer): wire SpreadsheetPanel, DocumentPanel, and PresentationPanel into F3 and Quick View"
```

---

### Task 5: Final Quality, Edge Cases & Verification

**Files:**
- Test: `tests/test_universal_viewer_office_edge_cases.py`

- [ ] **Step 1: Write test cases for 0-byte, corrupted files, and special characters**
- [ ] **Step 2: Verify all 33+ existing test files pass without regression**
  Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/`
- [ ] **Step 3: Commit Task 5**
  ```bash
  git add tests/test_universal_viewer_office_edge_cases.py
  git commit -m "test(viewer): add edge case tests for corrupted and 0-byte office files"
  ```
