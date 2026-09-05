# Design Document: Office Document & Spreadsheet Preview (F3 / Quick View)

## Overview

This specification details the architecture and implementation for previewing common Office documents and spreadsheets in ATBCmder's F3 viewer (`UniversalViewerDialog`) and Quick View panel (`QuickViewPanel`).

Supported file formats:
- **Spreadsheets & Tabular Data**: `.csv`, `.tsv`, `.xlsx`, `.xls`
- **Word Documents**: `.docx`, `.doc`, `.rtf`, `.odt`
- **Presentations**: `.pptx`, `.ppt`

The implementation adheres to the following core design principles:
1. **Domain-Specific Viewer Panels**: Clean separation of responsibilities among `SpreadsheetPanel`, `DocumentPanel`, and `PresentationPanel`.
2. **Instant Responsiveness & Memory Safety**: Tabular data utilizes a virtual table model (`QAbstractTableModel`) with lazy batch fetching (`canFetchMore` / `fetchMore`) and stream processing (`openpyxl` read_only mode / generator streams) to handle large files seamlessly.
3. **Adaptive Parsing & Graceful Fallback**: High-fidelity parsing for modern OOXML formats (`python-docx`, `openpyxl`, `python-pptx`); native CLI acceleration (`textutil`) on macOS for legacy `.doc`; robust text extraction and non-crashing informational alerts when optional legacy libraries are absent.
4. **Consistency & Dual Integration**: Seamless interoperability between independent F3 viewer windows and the Ctrl+Q dual-panel Quick View container.

---

## Architecture & System Design

```
+-------------------------------------------------------------------------+
|                  UniversalViewerDialog / QuickViewPanel                 |
+------------------------------------+------------------------------------+
                                     |
                          Extension Dispatcher
                                     |
       +-----------------------------+-----------------------------+
       |                             |                             |
       v                             v                             v
 [.csv, .xlsx, .xls]        [.docx, .doc, .rtf]               [.pptx, .ppt]
+----------------------+   +---------------------+   +---------------------+
|   SpreadsheetPanel   |   |    DocumentPanel    |   |  PresentationPanel  |
|  (QTableView + Tabs) |   |    (QTextBrowser)   |   |   (Slide Card Flow) |
+----------------------+   +---------------------+   +---------------------+
```

### 1. Spreadsheet Panel (`src/atbcmder/ui/universal_viewer/spreadsheet_panel.py`)

#### `SpreadsheetPanel(BaseViewerPanel)`
- **Role**: Host widget containing sheet navigation (`QTabBar`) at the bottom and a data grid (`QTableView`) as central view.
- **Extensions**: `.csv`, `.tsv`, `.xlsx`, `.xls`
- **Key Features**:
  - Multi-sheet switching for Excel workbooks via `QTabBar`.
  - Column width auto-sizing for the first visible page with manual resize support.
  - Cell selection copying (`Ctrl+C` / `Cmd+C`) formatted as TSV for pasting into spreadsheets.
  - Search integration supporting search and highlight of matching cell values.

#### `VirtualSpreadsheetModel(QAbstractTableModel)`
- **Role**: Virtual data model implementing Qt's lazy evaluation protocol.
- **Batch Size**: `500` rows per chunk.
- **Methods**:
  - `rowCount(parent)`: Returns `len(self._loaded_rows)`.
  - `columnCount(parent)`: Returns the maximum column count detected across loaded rows.
  - `data(index, role)`: Returns cell text for `Qt.ItemDataRole.DisplayRole`; aligns numeric data right and text data left for `Qt.ItemDataRole.TextAlignmentRole`.
  - `canFetchMore(parent)`: Returns `True` if the backend generator or file iterator has remaining rows.
  - `fetchMore(parent)`: Calls `beginInsertRows()`, retrieves the next batch of rows from the data source, appends them to `self._loaded_rows`, and calls `endInsertRows()`.

#### Data Extractors
- **CSV / TSV**:
  - Encoding sniffer: attempts `utf-8-sig`, `utf-8`, `gb18030` (for Chinese legacy files), and `latin1`.
  - Delimiter sniffer: samples initial 8KB using `csv.Sniffer(delimiters=',;\t|')`, falling back to `,` (or `\t` for `.tsv`).
- **XLSX**:
  - Utilizes `openpyxl.load_workbook(filepath, read_only=True, data_only=True)` to stream row tuples without full in-memory DOM parsing.
  - Formula evaluation results (`data_only=True`) are rendered directly.
- **XLS**:
  - Dynamically imports `xlrd` if available.
  - If `xlrd` is unavailable, displays an informative banner and provides extracted readable text strings rather than raising an unhandled exception.

---

### 2. Document Panel (`src/atbcmder/ui/universal_viewer/document_panel.py`)

Replaces the 25-line minimal stub with a structured, styled document reading view.

#### `DocumentPanel(BaseViewerPanel)`
- **Role**: Rich-text reading viewer utilizing `QTextBrowser`.
- **Extensions**: `.docx`, `.doc`, `.rtf`, `.odt`
- **Parsing Pipelines**:
  - **DOCX**:
    - Uses `python-docx` to iterate elements (paragraphs and tables).
    - Maps paragraph styles: `Title` / `Heading 1`..`Heading 6` -> `<h1>`..`<h6>`, bullet points -> `<ul><li>`, numbered lists -> `<ol><li>`.
    - Converts `docx.table.Table` objects to HTML `<table>` with borders, padding, and alternate row shading.
    - Preserves bold, italic, underline, and color run attributes where practical.
  - **DOC (Legacy Word 97-2003)**:
    - On macOS: executes `subprocess.run(['textutil', '-convert', 'html', '-stdout', filepath])` for high-fidelity conversion.
    - On other platforms or if `textutil` fails: falls back to extracting clean text strings formatted into readable paragraphs.
- **Styling**:
  - Embedded CSS with clean typography, responsive font sizes, legible line heights, margin separation, and styled table borders.

---

### 3. Presentation Panel (`src/atbcmder/ui/universal_viewer/presentation_panel.py`)

#### `PresentationPanel(BaseViewerPanel)`
- **Role**: Slide-by-slide card flow reader utilizing `QTextBrowser`.
- **Extensions**: `.pptx`, `.ppt`
- **Parsing Pipelines**:
  - **PPTX**:
    - Uses `python-pptx` to iterate `prs.slides`.
    - Extracts slide title, shapes text frames, bulleted hierarchies, and embedded tables.
    - Extracts presenter notes from `slide.notes_slide.notes_text_frame.text`.
    - Formats each slide into a `.slide-card` HTML block:
      - Slide number badge (e.g., `Slide 1 / 15`) and slide title header.
      - Body content with bullet points and tables.
      - Collapsible or shaded "Presenter Notes" footer section.
  - **PPT (Legacy PowerPoint 97-2003)**:
    - Extracts text outline and slide text streams with a notice banner.
- **Navigation**:
  - Supports smooth scrolling, `PageUp`/`PageDown` slide jumping, and text search (`Ctrl+F`).

---

### 4. Integration with UniversalViewerDialog & QuickViewPanel

#### `src/atbcmder/ui/universal_viewer/dialog.py`
- Update `_panel_class_for_ext`:
  - Route `.csv`, `.tsv`, `.xlsx`, `.xls` to `SpreadsheetPanel`.
  - Route `.docx`, `.doc`, `.rtf`, `.odt` to `DocumentPanel`.
  - Route `.pptx`, `.ppt` to `PresentationPanel`.
- Update `_update_toolbar_for_panel`:
  - Allow `Ctrl+F` search for `SpreadsheetPanel`, `DocumentPanel`, and `PresentationPanel`.
  - Keep `Text (1)` and `Hex (2)` toolbar actions available for raw inspection.

#### `src/atbcmder/ui/quick_view_panel.py`
- Import and register `SpreadsheetPanel`, `DocumentPanel`, and `PresentationPanel` inside `_create_viewer_panel(ext, filepath)`.

---

## Edge Case & Error Handling

1. **Empty / 0-Byte Files**:
   - `SpreadsheetPanel`: Renders an empty model with an info label "File is empty".
   - `DocumentPanel` / `PresentationPanel`: Displays "Document is empty".
2. **Corrupted Archives (`BadZipFile`, `PackageNotFoundError`)**:
   - Catches corrupted zip/xml errors gracefully.
   - Shows a translated alert banner: "Unable to parse document (file may be damaged or corrupted)" with an option to switch to raw Text/Hex view.
3. **Encrypted / Password-Protected Files**:
   - Catches encryption exceptions and displays "This file is encrypted or password-protected".
4. **Missing Dependencies**:
   - If any optional package is missing, gracefully catches `ImportError` and renders an informative installation guide without application crash.
5. **Internationalization (i18n)**:
   - All user-facing strings (e.g., `Slide %d of %d`, `Sheet: %s`, `Copy`, `Rows: %d`, `Presenter Notes`) are wrapped in `tr(...)` and listen for `on_language_changed`.

---

## Verification & Testing Plan

### Automated Unit Tests (`tests/test_universal_viewer_office.py`)
- **CSV Parsing & Sniffing**:
  - Test comma, semicolon, and tab-delimited files.
  - Test UTF-8 and GBK encodings.
- **VirtualSpreadsheetModel Mechanics**:
  - Verify initial row count equals batch size on large synthetic data.
  - Verify `canFetchMore()` returns `True` and `fetchMore()` increments rows accurately.
- **XLSX Multi-Sheet Loading**:
  - Create a multi-sheet test workbook using `openpyxl`.
  - Verify sheet names, sheet switching, and cell values.
- **DOCX Document Parsing**:
  - Create a synthetic test docx with title, headings, paragraphs, and a table.
  - Verify generated HTML contains expected structural tags (`<h1>`, `<p>`, `<table>`).
- **PPTX Presentation Parsing**:
  - Create a synthetic test pptx with slides, titles, bullet shapes, and presenter notes.
  - Verify generated HTML contains `.slide-card` and presenter notes.
- **Robustness / Edge Cases**:
  - Verify 0-byte file handling across all three panels.
  - Verify corrupted file handling does not crash the viewer.

### Manual Verification
- Launch application via `./scripts/ATBCmder_py.sh` or `PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main`.
- Navigate to sample office documents and press `F3` to confirm standalone viewer behavior.
- Toggle `Ctrl+Q` on the opposite panel to verify Quick View rendering.
