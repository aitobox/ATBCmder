# Task: DSX Search Plugin System

## Overview

Implement the DSX (Search) plugin interface that extends the search dialog with custom content parsers. In Pascal, DSX plugins allow searching inside specific file types (e.g. PDF text, Office documents, source code AST) beyond simple text search.

## Status

🟡 MEDIUM Priority | Not Started

## Requirements

### Functional
1. **DSX Plugin Interface** — define a Python protocol/ABC that search plugins implement:
   - `name() -> str` — plugin display name
   - `description() -> str` — description of what it searches
   - `can_handle(filepath: str) -> bool` — whether this plugin can parse the file
   - `extract_content(filepath: str) -> Iterator[str]` — yield searchable text chunks
   - `get_metadata(filepath: str) -> dict` — optional metadata fields for advanced search
2. **Built-in DSX Plugins** — ship with:
   - PDF text extraction (via `pypdf2` / `pdfminer`)
   - Office document text extraction (via `python-docx`, `openpyxl`)
   - Image metadata (via `PIL`)
   - Source code AST (Python, JS — via built-in parsers)
3. **Plugin Discovery** — auto-discover `.py` files in `~/.config/doublecmd/plugins/dsx/` and user-specified directories
4. **Search Dialog Integration** — add "Search plugins" section in search dialog:
   - Checkbox list of available plugins
   - Per-plugin config button (optional)
   - Combined search results from all enabled plugins
5. **Plugin Error Handling** — if a plugin crashes on a file, skip and continue; log the error

## Architecture

```
src/atbcmder/
├── plugins/
│   └── dsx/
│       ├── __init__.py          # Plugin discovery + base class
│       ├── base_dsx.py          # DSX plugin ABC
│       ├── pdf_plugin.py        # PDF text extraction
│       ├── office_plugin.py     # DOCX/XLSX text extraction
│       ├── image_metadata.py    # EXIF/IPTC metadata search
│       └── source_ast.py        # Source code AST search
└── core/
    └── search_engine.py         # Extend to call DSX plugins
```

### Integration Points

- `plugins/dsx/__init__.py` — PluginManager that scans directories, loads `.py` plugins, returns `List[BaseDSXPlugin]`
- `core/search_engine.py` — `SearchEngine.search()` calls each enabled plugin's `extract_content()` for matching files
- `ui/search_dialog.py` — add "DSX Plugins" tab with enable/disable checkboxes

## Implementation Plan

### Phase 1: Foundation (1 session)
1. Define `BaseDSXPlugin` ABC with `name()`, `can_handle()`, `extract_content()`
2. Implement `DSXPluginManager` — scan directories, import plugins, cache
3. Write unit tests for the plugin lifecycle (load, detect, use, error handling)

### Phase 2: Built-in Plugins (1 session)
4. Implement `PDFPlugin` — extract text via `pdfplumber` or `pypdf`
5. Implement `OfficePlugin` — extract text from `.docx` via `python-docx`
6. Implement `ImageMetadataPlugin` — extract EXIF/IPTC/XMP via `PIL`
7. Implement `SourceASTPlugin` — use Python's `ast` module to search source patterns

### Phase 3: Integration (1 session)
8. Modify `SearchEngine` — when `use_plugins=True`, call enabled plugins alongside text search
9. Add DSX plugin tab to search dialog — checkboxes, load/unload
10. Add plugin result markers in search results (show which plugin matched)

## Dependencies

- `pdfplumber` or `pypdf` — PDF text extraction (new dependency)
- `python-docx` — DOCX extraction (new)
- `Pillow` — image metadata (likely already installed)
- `openpyxl` — XLSX extraction (new)

## Files Affected

- `src/atbcmder/plugins/dsx/` — new directory
- `src/atbcmder/plugins/dsx/base_dsx.py` — new
- `src/atbcmder/core/search_engine.py` — integrate plugins
- `src/atbcmder/ui/search_dialog.py` — add DSX tab

## Testing

- Unit test `BaseDSXPlugin` subclasses with sample files
- Unit test `PluginManager` discovery with temp plugin files
- Integration test: search inside a PDF via search dialog
- Error handling test: plugin that raises exception → search continues
