# macOS Finder Color Tag i18n Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide localized tooltip text for macOS Finder color tags in the file panel matching the active application language, while preserving custom user tags.

**Architecture:** Encapsulate Finder color tag canonicalization and localization in `macos_color_tags.py` using AST-safe `tr()` calls for the 7 canonical colors (`Red`, `Orange`, `Yellow`, `Green`, `Blue`, `Purple`, `Gray`). Update `fs_model.py` to format tooltips using `localize_tag_name(tag)`. Populate `scripts/glossary_data.py`, extract strings to `atbcmder.pot` with 0 warnings, and synchronize/compile `.po`/`.mo` catalogs across all 31 supported languages.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), gettext / `.mo` binary catalogs, pytest / pytest-qt.

**Spec:** [docs/superpowers/specs/2026-11-02-finder-color-tag-i18n-design.md](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-11-02-finder-color-tag-i18n-design.md)

## Global Constraints

- Python 3.12+ with complete type hints (`-> str:`, `tag_name: str`, etc.).
- String extractor (`scripts/extract_strings.py`) must run with 0 warnings (AST-safe literal `tr(...)` calls only).
- All 31 supported languages must compile valid `.mo` catalogs without syntax or placeholder errors.
- Cross-platform safe: runs on macOS, Linux, and Windows without runtime errors.
- Commits must follow Conventional Commits (e.g. `feat(i18n): ...`, `test(i18n): ...`).

## Review Focus

1. **Tags with embedded newline label index (`\n<number>`)**: `红色\n6` or `Red\n6` must canonicalize to `"Red"` and translate correctly rather than failing lookup.
2. **Custom non-color tags**: User-defined tags like `"Work"`, `"待办"`, or `"Project Alpha"` must be preserved verbatim.
3. **Multi-tag files with mixed standard and custom tags**: `["红色\n6", "Blue", "待办"]` must format as `"Red, Blue, 待办"` in English and `"红色, 蓝色, 待办"` in Chinese.
4. **Empty and untagged files**: Untagged files must return `tr("No tag")` without crashing or returning empty strings.
5. **Runtime dynamic language switching**: When switching language from `zh_CN` to `en`, `localize_tag_name()` returns the newly selected language without restarting the app.

---

### Task 1: Platform-level Finder Color Tag Canonicalization and Translation

**Files:**
- Modify: `src/atbcmder/platform/macos_color_tags.py:40-105`
- Test: `tests/test_macos_color_tags.py`

**Interfaces:**
- Consumes: `atbcmder.core.i18n.tr`, `MACOS_FINDER_TAGS`, `TAG_COLOR_CANONICAL`
- Produces:
  - `get_canonical_tag_name(tag_name: str) -> str | None`
  - `localize_tag_name(tag_name: str) -> str`

- [ ] **Step 1: Write the failing tests in `tests/test_macos_color_tags.py`**

Add tests to `tests/test_macos_color_tags.py` testing:
- `get_canonical_tag_name()` with `"Red"`, `"red"`, `"红色"`, `"红色\n6"`, `"rot"`, `"rouge"`, `"CustomTag"`, `""`, and non-string inputs.
- `localize_tag_name()` under English and Simplified Chinese (`zh_CN`), verifying standard colors are translated and custom tags like `"待办"` / `"Work"` pass through unchanged.
- Tags containing newline label numbers (e.g. `"红色\n6"` -> `"Red"` in English, `"红色"` in Chinese).

```python
def test_get_canonical_tag_name():
    from atbcmder.platform.macos_color_tags import get_canonical_tag_name
    assert get_canonical_tag_name("Red") == "Red"
    assert get_canonical_tag_name("red") == "Red"
    assert get_canonical_tag_name("红色") == "Red"
    assert get_canonical_tag_name("红色\n6") == "Red"
    assert get_canonical_tag_name("Blue\n4") == "Blue"
    assert get_canonical_tag_name("CustomTag") is None
    assert get_canonical_tag_name("") is None


def test_localize_tag_name():
    from atbcmder.platform.macos_color_tags import localize_tag_name
    from atbcmder.core.i18n import change_language

    change_language("en")
    try:
        assert localize_tag_name("红色") == "Red"
        assert localize_tag_name("红色\n6") == "Red"
        assert localize_tag_name("Blue") == "Blue"
        assert localize_tag_name("Work") == "Work"

        change_language("zh_CN")
        assert localize_tag_name("Red") == "红色"
        assert localize_tag_name("红色\n6") == "红色"
        assert localize_tag_name("Work") == "Work"
    finally:
        change_language("en")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_macos_color_tags.py -k "test_get_canonical_tag_name or test_localize_tag_name" -v`
Expected: FAIL with `ImportError: cannot import name 'get_canonical_tag_name'`

- [ ] **Step 3: Implement `get_canonical_tag_name` and `localize_tag_name` in `src/atbcmder/platform/macos_color_tags.py`**

Implement:
```python
def get_canonical_tag_name(tag_name: str) -> str | None:
    """Return the canonical English Finder tag name ('Red', 'Orange', etc.), or None if custom.

    Strips whitespace and legacy newline-delimited label indices (e.g. '红色\\n6' -> 'Red').
    """
    if not tag_name or not isinstance(tag_name, str):
        return None
    cleaned = tag_name.split("\n")[0].strip()
    if cleaned in MACOS_FINDER_TAGS:
        return cleaned
    canon = TAG_COLOR_CANONICAL.get(cleaned) or TAG_COLOR_CANONICAL.get(cleaned.lower())
    if canon and canon in MACOS_FINDER_TAGS:
        return canon
    return None


def localize_tag_name(tag_name: str) -> str:
    """Return the localized display string for a Finder tag in the current UI language.

    Standard Finder colors are localized using explicit `tr(...)` calls.
    Custom user tags with no canonical color match are returned as-is (stripped of newline indices).
    """
    if not tag_name or not isinstance(tag_name, str):
        return ""
    canon = get_canonical_tag_name(tag_name)
    if canon is not None:
        from atbcmder.core.i18n import tr
        if canon == "Red":
            return tr("Red")
        elif canon == "Orange":
            return tr("Orange")
        elif canon == "Yellow":
            return tr("Yellow")
        elif canon == "Green":
            return tr("Green")
        elif canon == "Blue":
            return tr("Blue")
        elif canon == "Purple":
            return tr("Purple")
        elif canon == "Gray":
            return tr("Gray")
    return tag_name.split("\n")[0].strip()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_macos_color_tags.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/platform/macos_color_tags.py tests/test_macos_color_tags.py
git commit -m "feat(platform): add get_canonical_tag_name and localize_tag_name for Finder tags"
```

---

### Task 2: Model Tooltip Localization Integration

**Files:**
- Modify: `src/atbcmder/core/fs_model.py:1299-1310`
- Test: `tests/test_color_label_column.py`

**Interfaces:**
- Consumes: `atbcmder.platform.macos_color_tags.localize_tag_name`
- Produces: `FileSystemModel.data(index, Qt.ItemDataRole.ToolTipRole)` returning localized tag names.

- [ ] **Step 1: Write the failing tests in `tests/test_color_label_column.py`**

Add `test_color_tag_tooltip_localized()` in `TestColorTagPolish`:
- Check that when a file in `_color_tag_cache` has `["红色\n6", "Blue", "CustomTag"]`:
  - When language is `"en"`, `model.data(idx, Qt.ItemDataRole.ToolTipRole)` returns `"Red, Blue, CustomTag"`.
  - When language is `"zh_CN"`, `model.data(idx, Qt.ItemDataRole.ToolTipRole)` returns `"红色, 蓝色, CustomTag"`.
  - When file has no tag, returns `tr("No tag")`.

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_color_label_column.py -k "test_color_tag_tooltip_localized" -v`
Expected: FAIL (returns `"红色\n6, Blue, CustomTag"` instead of `"Red, Blue, CustomTag"` in English).

- [ ] **Step 3: Update `fs_model.py` ToolTipRole handling**

In `src/atbcmder/core/fs_model.py`:
```python
        if role == Qt.ItemDataRole.ToolTipRole and col == COL_IDX.get("color_tag", 7):
            path = getattr(entry, "path", None) or getattr(entry, "full_path", None)
            tags = self._color_tag_cache.get(path, []) if path else []
            if tags:
                from atbcmder.platform.macos_color_tags import localize_tag_name
                return ", ".join(localize_tag_name(t) for t in tags if t)
            return tr("No tag")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_color_label_column.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_color_label_column.py
git commit -m "feat(fs_model): use localize_tag_name in color_tag column tooltip"
```

---

### Task 3: Translation Catalog Update across 31 Languages & Full Verification

**Files:**
- Modify: `scripts/glossary_data.py`
- Modify: `src/atbcmder/locale/atbcmder.pot`
- Modify: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po`
- Modify: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.mo`

**Interfaces:**
- Consumes: 7 canonical colors (`Red`, `Orange`, `Yellow`, `Green`, `Blue`, `Purple`, `Gray`)
- Produces: Updated and compiled translation catalogs for all 31 supported languages.

- [ ] **Step 1: Add curated translations for the 7 colors in `scripts/glossary_data.py`**

Add accurate desktop terminology for the 7 colors across supported languages:
- `zh_CN`: `{"Red": "红色", "Orange": "橙色", "Yellow": "黄色", "Green": "绿色", "Blue": "蓝色", "Purple": "紫色", "Gray": "灰色"}`
- `zh_TW`: `{"Red": "紅色", "Orange": "橙色", "Yellow": "黃色", "Green": "綠色", "Blue": "藍色", "Purple": "紫色", "Gray": "灰色"}`
- `ja`: `{"Red": "レッド", "Orange": "オレンジ", "Yellow": "イエロー", "Green": "グリーン", "Blue": "ブルー", "Purple": "パープル", "Gray": "グレー"}`
- `de`: `{"Red": "Rot", "Orange": "Orange", "Yellow": "Gelb", "Green": "Grün", "Blue": "Blau", "Purple": "Lila", "Gray": "Grau"}`
- `fr`: `{"Red": "Rouge", "Orange": "Orange", "Yellow": "Jaune", "Green": "Vert", "Blue": "Bleu", "Purple": "Violet", "Gray": "Gris"}`
- `es`: `{"Red": "Rojo", "Orange": "Naranja", "Yellow": "Amarillo", "Green": "Verde", "Blue": "Azul", "Purple": "Morado", "Gray": "Gris"}`
- `ru`: `{"Red": "Красный", "Orange": "Оранжевый", "Yellow": "Желтый", "Green": "Зеленый", "Blue": "Синий", "Purple": "Фиолетовый", "Gray": "Серый"}`

- [ ] **Step 2: Run `extract_strings` to update POT template**

Run:
```bash
PYTHONPATH=src conda run -n ATBCmder python -m scripts.extract_strings \
  --source src/atbcmder \
  --output src/atbcmder/locale/atbcmder.pot
```
Verify: Output must confirm `extract_strings: wrote ... unique msgids` with **0 warnings**.

- [ ] **Step 3: Synchronize and compile all 31 language catalogs**

Run:
```bash
PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_all_translations
```
Verify: All 31 PO and MO files are compiled and saved.

- [ ] **Step 4: Run the full i18n and color tag test suites**

Run:
```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest \
  tests/test_macos_color_tags.py \
  tests/test_color_label_column.py \
  tests/test_i18n.py \
  tests/test_i18n_all_languages.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/glossary_data.py src/atbcmder/locale/
git commit -m "i18n: add Finder color tag translations and compile 31 language catalogs"
```
