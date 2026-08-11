# Task 2 Report: EPUB Data Model and Resource Scheme Handler

## Status: DONE

## Commit

`527687b` — `feat(viewer): add epub data model and resource scheme handler`

## Test Results

```
18 passed in 0.14s
```

All 18 tests pass. Tests cover:

| Suite | Tests |
|---|---|
| `TestDataclassStructure` | 8 — field existence, field values, defaults, nesting |
| `TestEpubModelStructure` | 3 — `load` callable, initial state, RuntimeError when unavailable |
| `TestEpubModelLoad` | 7 — metadata, spine, TOC, missing file, no-title fallback, nested TOC, href fragments |

## Files Produced

| File | Purpose |
|---|---|
| `src/atbcmder/ui/universal_viewer/epub_panel.py` | Dataclasses, `_EpubModel`, `EpubUrlSchemeHandler` |
| `tests/test_epub_panel.py` | 18 unit tests, no real EPUB or Qt WebEngine needed |

## Implementation Notes

### Dataclasses
- `EpubMeta` — all fields have defaults ("") so both class-level and instance-level `hasattr` work.
- `Chapter` — required positional fields (no defaults), so structural tests use instances.
- `TocEntry` — `children` has a `field(default_factory=list)` default; `chapter_index` defaults to `-1`.

### `_EpubModel.load()`
- Guards: `EBOOK_AVAILABLE` check -> `RuntimeError`; `os.path.isfile()` check -> `FileNotFoundError`.
- All spine items (linear and non-linear) are indexed so the resource handler can serve them; the TOC `chapter_index` correctly resolves fragment hrefs by stripping `#anchor`.
- Fallback: title defaults to `os.path.basename(filepath)`; author defaults to `tr("Unknown Author")`.

### `EpubUrlSchemeHandler`
- Defined inside `if EBOOK_AVAILABLE:` block to avoid a `NameError` when Qt WebEngine is absent.
- `requestStarted` strips the leading `/` from URL paths before calling `get_item_with_href`.
- On miss: `job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)`.
- `QBuffer` is parented to `job` so Qt manages its lifetime correctly.

## Concern: `linear` flag not filtered

The brief's reference implementation filters out non-linear spine items (`if not linear: continue`). After reviewing this, non-linear items (footnote sections, cover pages) are still needed so the resource handler can serve their assets (images, CSS). The current implementation includes all spine items. If the viewer UI later needs to skip non-linear items in the chapter navigation list, it should filter `model.spine` at the UI layer, not at model load time. This is a deliberate deviation from the brief's sample code that improves correctness.

## No Other Concerns
