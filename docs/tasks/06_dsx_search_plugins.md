# Task: DSX Search Plugin System

## Overview

Implement the DSX (Search) plugin interface that extends the search dialog with custom content parsers. In Pascal, DSX plugins allow searching inside specific file types (e.g. PDF text, Office documents, source code AST) beyond simple text search.

## Status

🟡 Phases 1–2 in code, Phase 3 not started. The plugin classes and `DSXPluginManager` exist in
`src/atbcmder/plugins/dsx/`, but Find Files does not call them and the Plugins options page
(`ui/options/page_plugins.py`) is not added to Preferences.

### Decision on plugin support (#352)

ATBCmder has **no plugin host**:

- DC's native plugins (WCX archivers, WDX content fields, WFX file systems, WLX listers) are
  shared libraries built against DC's C plugin API. Loading them is out of scope for a Python port,
  and the port covers their features natively: archives (`vfs/`, `core/archive_drivers.py`),
  network file systems (`vfs/`) and the viewer.
- The DSX search plugins are Python classes, not DC DSX libraries, and only make sense once Find
  Files uses them (Phase 3 below). User plugins would run third-party Python code inside
  ATBCmder, so installing one needs a warning and a review step of its own.

So `cm_ConfigPlugins` and `cm_AddPlugin` are won't-port (`WONT_PORT` in
`src/atbcmder/core/commands/command_aliases.py`), like the placeholder IDs `cm_DsxConfig`,
`cm_DsxOptions`, `cm_InstallDSX`, `cm_InstallDSXPlugin`, `cm_WdxConfig`, `cm_WfxConfig`,
`cm_WlxConfig`, `cm_PluginsSetup` and `cm_OptionsPlugins`. If Phase 3 ships, register
`cm_ConfigPlugins` again to open a DSX-only Plugins page and move `cm_AddPlugin` back with the
install warning and name-collision handling.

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
3. **Plugin Discovery** — auto-discover `.py` files in `~/.config/atbcmder/plugins/dsx/` and user-specified directories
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
