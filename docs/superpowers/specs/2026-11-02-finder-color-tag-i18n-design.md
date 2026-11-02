# Design: macOS Finder Color Tag i18n & Tooltip Localization

**Date**: 2026-11-02  
**Status**: Pending Review  
**Topic**: Finder color tag tooltip localization in file panel

---

## 1. Intent & The Why
When macOS Finder color tags are displayed in the file panel ("Tag" column), hovering over a tag dot shows the tag name in a tooltip. When files were tagged under a Chinese macOS environment (or other non-English macOS locale), macOS writes localized tag names like `"红色"` or `"Red\n6"`. Currently, the model displays raw tag names directly, causing Chinese tooltips like `"红色"` to appear even when ATBCmder is set to English or another language. The intent is to provide full, idiomatic i18n localization for Finder color tag tooltips matching the active application language.

---

## 2. Goals, Non-Goals, and Anti-Goals

- **Goals**:
  - Automatically canonicalize standard Finder color tag names from any system locale or legacy label format.
  - Localize the 7 canonical Finder colors (`Red`, `Orange`, `Yellow`, `Green`, `Blue`, `Purple`, `Gray`) into the current ATBCmder UI language.
  - Preserve custom, non-standard user-defined tags as-is (e.g. `"Work"`, `"待办"`).
  - Format multiple tags as a clean, comma-separated list of localized standard colors and raw custom tags (e.g., `Red, Blue, 待办`).
  - Add the 7 color strings to ATBCmder translation catalogs across all 31 supported languages with 0 AST extraction warnings.
  - Maintain comprehensive unit test coverage.

- **Non-Goals**:
  - Modifying the underlying tag storage on disk or altering how `get_color_tags()` reads raw attributes from macOS.
  - Changing column header or display styling (anti-aliased colored dots remain as-is).
  - Adding tag writing or tag assignment menus (remains in backlog).

- **Anti-Goals**:
  - Translating arbitrary custom user tags (e.g. attempting to translate a project name or user note).
  - Hardcoding translations directly inside `fs_model.py` or polluting generic model layers with macOS-specific string mapping.

---

## 3. Constraints
- AST extractor (`scripts/extract_strings.py`) must pass with 0 warnings (direct literal `tr(...)` calls required).
- All 31 supported languages must have compiled `.mo` files with valid translations.
- Compatible with dynamic runtime language switching in ATBCmder.
- App Store sandbox and cross-platform compatibility (macOS/Linux/Windows).

---

## 4. Approaches Considered

1. **Approach 1: Encapsulate in `macos_color_tags.py` with `get_canonical_tag_name()` and `localize_tag_name()` (Selected)**
   - *Description*: Platform module canonicalizes tag names, provides `localize_tag_name(tag) -> str` using `tr()`, and `fs_model.py` calls it in `ToolTipRole`.
   - *Trade-offs*: Clean separation of concerns, high reusability, AST extraction compliant, easy to unit test.
   - *Selection*: Chosen by human partner.

2. **Approach 2: Ad-hoc inline mapping in `fs_model.py`**
   - *Description*: Directly parse and call `tr()` inside `FileSystemModel.data()`.
   - *Trade-offs*: High coupling, poor reusability, leaks macOS tag nuances into the filesystem model. Rejected.

3. **Approach 3: Normalize to English canonical names at fetch time in `get_color_tags()`**
   - *Description*: Make `get_color_tags()` return canonical English names instead of raw system strings.
   - *Trade-offs*: Destructive to raw metadata, breaks existing tests and future bidirectional tag sync. Rejected.

---

## 5. Implementation Details

1. **Platform Layer (`src/atbcmder/platform/macos_color_tags.py`)**:
   - `get_canonical_tag_name(tag_name: str) -> str | None`:
     - Clean tag name (strip whitespace, strip newline label index `\n<number>`).
     - Check `MACOS_FINDER_TAGS` and `TAG_COLOR_CANONICAL`.
     - Return canonical English name (`"Red"`, `"Orange"`, `"Yellow"`, `"Green"`, `"Blue"`, `"Purple"`, `"Gray"`) or `None` if custom.
   - `localize_tag_name(tag_name: str) -> str`:
     - Calls `get_canonical_tag_name(tag_name)`.
     - If canonical, maps to explicit literal `tr()` calls:
       ```python
       if canon == "Red": return tr("Red")
       elif canon == "Orange": return tr("Orange")
       elif canon == "Yellow": return tr("Yellow")
       elif canon == "Green": return tr("Green")
       elif canon == "Blue": return tr("Blue")
       elif canon == "Purple": return tr("Purple")
       elif canon == "Gray": return tr("Gray")
       ```
     - If not canonical (custom user tag), returns original `tag_name.strip()`.

2. **Model Layer (`src/atbcmder/core/fs_model.py`)**:
   - In `data()` under `Qt.ItemDataRole.ToolTipRole and col == COL_IDX.get("color_tag", 7)`:
     ```python
     if tags:
         from atbcmder.platform.macos_color_tags import localize_tag_name
         return ", ".join(localize_tag_name(t) for t in tags)
     return tr("No tag")
     ```

3. **i18n & Translation Catalogs**:
   - Add high-quality curated translations for the 7 color names in `scripts/glossary_data.py`.
   - Run `extract_strings` (verify 0 warnings).
   - Sync and compile `.po`/`.mo` files for all 31 languages via `scripts.sync_all_translations`.

4. **Testing (`tests/test_macos_color_tags.py` & `tests/test_color_label_column.py`)**:
   - Unit test `get_canonical_tag_name` with various inputs (`"红色"`, `"红色\n6"`, `"Red"`, `"rot"`, `"CustomTag"`).
   - Unit test `localize_tag_name` under different language switches (`en`, `zh_CN`, `zh_TW`, etc.).
   - Unit test `FileSystemModel.data()` tooltip role returning localized tag strings in English and Chinese.

---

## 6. What's Left to the Builder
- Precise translation entries for Tier-1 languages in `scripts/glossary_data.py`.
- Execution of string extraction, translation catalog sync, and `.mo` compilation scripts.
- Running full verification test suites.
