---
name: atbcmder-i18n-workflow
description: Use when adding i18n support to UI widgets, extracting new translatable strings, updating or refining translation catalogs, compiling .mo files, or debugging internationalization and language-switching in ATBCmder
---

# ATBCmder i18n & Localization Workflow

## Overview
Standardized pipeline and engineering rules for internationalization (i18n) in ATBCmder. Covers AST-safe source string markup, curated terminology glossaries, automated translation synchronization across all 31 supported languages, runtime PySide6 widget retranslation, and placeholder safety verification.

---

## When to Use

- Adding new UI components, dialogs, buttons, or tooltips that require translation.
- Extracting new translatable strings into `src/atbcmder/locale/atbcmder.pot`.
- Refining translations, fixing stiff or mixed-language text, or auditing terminology.
- Synchronizing catalogs (`atbcmder.po`) and compiling binary catalogs (`atbcmder.mo`).
- Diagnosing language-switching crashes, missing translations, or format string errors.

---

## Core Engineering Rules

### 1. Source Code String Markup (AST Safety)
The string extractor (`scripts/extract_strings.py`) parses the Python AST directly.

- **Direct Inlined Literals Only**: Always wrap strings directly: `tr("My Text")` or `safe_tr("Copied %s files", count)`.
  ```python
  # ❌ BAD: Extractor only sees an Attribute node, NOT string literal. String will be missed!
  btn.setToolTip(TooltipsFilePanel.BTN_UP)

  # ✅ GOOD: Extractor detects literal directly in AST
  btn.setToolTip(tr("Go to Parent Directory.\n\nShortcut: Backspace"))
  ```
- **Dynamic Suppression**: When translating dynamic lookup values (e.g., from command registries or plugin descriptors), always add `# i18n: dynamic` on the line to keep extraction warnings at 0:
  ```python
  title = tr(action.description)  # i18n: dynamic
  ```
- **Safe Placeholders**: For strings with `%s`, `%d`, etc., use `safe_tr` instead of direct `%` interpolation on `tr()`:
  ```python
  # ❌ RISKY: If a translation catalog has malformed placeholders, % interpolation throws ValueError/TypeError
  text = tr("Processing %s...") % filename

  # ✅ SAFE: Safely falls back to English if placeholder format fails
  text = safe_tr("Processing %s...", filename)
  ```

### 2. Live UI Retranslation Pattern (Qt / PySide6)
ATBCmder supports dynamic runtime language switching without restarting the application.

- **Child Widgets**: Implement `retranslate_ui(self) -> None:` on any widget with translatable UI text:
  ```python
  def retranslate_ui(self) -> None:
      self.search_btn.setText(tr("Search"))
      self.search_btn.setToolTip(tr("Search files and folders"))
  ```
- **Do NOT Subscribe Child Widgets Directly**: Do **not** call `on_language_changed(self.retranslate_ui)` in child widgets.
  - When language switches, `MainWindow` invokes `retranslate_all()`, which automatically traverses all widgets in the application hierarchy and calls `child.retranslate_ui()` recursively.
  - Subscribing child widgets directly causes memory leaks and `RuntimeError: libshiboken: Internal C++ object already deleted` when widgets are destroyed.

---

## Translation Quality & Terminology Standards

### 1. Technical Accuracy First, Then Idiomatic Polish
Translations must reflect professional desktop file manager conventions, not raw literal machine translations:

| English Context | ❌ Stiff / Machine Translation | ✅ Polished & Idiomatic (zh_CN / zh_TW) |
| :--- | :--- | :--- |
| `Activate Tab By Index 1` | `Activate标签页按索引1` | `切换到标签页 1` / `切換至分頁 1` |
| `Synchronize Directories` | `Synchronize目录` | `同步目录` / `同步目錄` |
| `Calculate Space` | `计算Space` | `计算占用空间` / `計算佔用空間` |
| `Horizontal File Panels` | `Horizontal文件面板` | `水平排列双面板` / `水平排列雙面板` |
| `Wrap Text` | `Wrap文本` | `自动换行` / `自動換行` |
| `Show As Hexadecimal` | `显示AsHexadecimal` | `以十六进制模式显示` / `以十六進位模式顯示` |
| `Show Context Menu` | `显示 Context 菜单` | `显示右键上下文菜单` / `顯示右鍵快顯功能表` |
| `Last Difference` | `最后一个Difference` | `末处差异` / `最後一處差異` |

### 2. Tier-1 Language Coverage
Ensure core features and Pascal commands are translated across Tier-1 desktop languages:
- **Simplified Chinese (`zh_CN`)** & **Traditional Chinese (`zh_TW`)**
- **Japanese (`ja`)**, **German (`de`)**, **French (`fr`)**, **Russian (`ru`)**, **Spanish (`es`)**, **Korean (`ko`)**

### 3. Accelerator Keys & Punctuation
- CJK pattern: append hotkey in parentheses: `tr("&About")` $\rightarrow$ `关于(&A)`
- European languages: preserve accelerator inline: `tr("&About")` $\rightarrow$ `&Über`
- Colons and ellipses: preserve trailing `:` and `...` to match source.

---

## Standard CLI Commands

All commands run using the `ATBCmder` conda environment with `PYTHONPATH=src`.

### 1. Extract Strings into POT Template
Run after modifying any UI text or adding new `tr()` calls:
```bash
PYTHONPATH=src conda run -n ATBCmder python -m scripts.extract_strings \
  --source src/atbcmder \
  --output src/atbcmder/locale/atbcmder.pot
```
*Requirement: Must complete with 0 warnings.*

### 2. Curate High-Precision Terms
Add or edit polished translations in `scripts/glossary_data.py` under `CURATED_TRANSLATIONS` for the target languages.

### 3. Synchronize All 31 Language Catalogs
Syncs PO files, fills missing keys, validates placeholders, and compiles `.mo` files:
```bash
# Sync specific language:
PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_all_translations --lang zh_CN

# Sync all 31 supported languages:
PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_all_translations
```

### 4. Compile Binary Catalogs Only
```bash
PYTHONPATH=src conda run -n ATBCmder python scripts/compile_mo.py
```

---

## Verification & Automated Testing

Always run the full i18n test suite before completing any translation or UI task:

```bash
PYTHONPATH=src conda run -n ATBCmder pytest \
  tests/test_i18n_all_languages.py \
  tests/test_image_editor_i18n.py \
  tests/test_i18n.py \
  tests/test_tooltips_text.py \
  tests/test_main_window_i18n.py \
  tests/test_tools_menu_i18n.py -v
```

### Verification Checklist:
- [ ] `extract_strings` runs with 0 warnings.
- [ ] All 31 `.mo` files exist and load cleanly without gettext syntax errors.
- [ ] No English words mixed inside translated strings (e.g. no half-English command names).
- [ ] Format placeholders (`%s`, `%d`) match source counts and pass `safe_tr` verification.
- [ ] Dynamic language switching triggers `retranslate_all()` with zero Shiboken/Qt lifecycle crashes.
