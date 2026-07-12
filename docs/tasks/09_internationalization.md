# Task: i18n / Localization (40+ Languages)

## Overview

Implement full internationalization support — all user-facing strings should be translatable, with a language selection UI and `.po`/`.mo` file workflow. Currently the Python port has hardcoded English strings.

## Status

🟡 MEDIUM Priority | Not Started

## Requirements

### Functional
1. **Translation Framework** — use `gettext` (stdlib) for string lookups
2. **Language Selection** — menu item / dialog to switch language (requires restart or dynamic reload)
3. **Lazy Loading** — load `.mo` files from `src/atbcmder/locale/<lang>/LC_MESSAGES/atbcmder.mo`
4. **String Extraction** — script to extract all `_("...")` / `tr("...")` strings from Python files into `.pot` template
5. **Fallback** — if `.mo` not found for selected language, fall back to English
6. **Plural Support** — `ngettext()` for plural forms (e.g. "%d files selected")
7. **Qt Translation** — if using `QString`, integrate with Qt's `QTranslator` / `.qm` files for Qt dialogs
8. **Encoding** — all languages must render correctly (CJK, RTL, accented characters)

### Non-Functional
- No runtime overhead for default (English) locale
- Lazy loading — only load requested language, not all
- UTF-8 everywhere

## Architecture

```
src/atbcmder/
├── core/
│   └── i18n.py               # gettext setup, language detection, tr() shorthand
├── locale/
│   ├── atbcmder.pot           # Translation template
│   ├── en/
│   │   └── LC_MESSAGES/
│   │       └── atbcmder.po    # English (reference)
│   ├── zh_CN/
│   │   └── LC_MESSAGES/
│   │       └── atbcmder.po    # Chinese
│   ├── de/
│   │   └── LC_MESSAGES/
│   │       └── atbcmder.po    # German
│   └── ... (40+ languages)
├── scripts/
│   └── extract_strings.py    # Scan .py files, generate .pot
└── ui/
    └── language_dialog.py    # Language selection dialog
```

### String Marking Convention

```python
# In Python code:
from core.i18n import tr

# Wrap all user-visible strings:
label = tr("File name:")
message = tr("Are you sure you want to delete %1?").replace("%1", filename)

# Or for Qt strings (if using QObject.tr):
class MyDialog(QDialog):
    def __init__(self):
        self.setWindowTitle(self.tr("Options"))
```

## Implementation Plan

### Phase 1: Framework (1 session)
1. Create `i18n.py` — set up `gettext` with `locale` directory, `tr()` function, locale auto-detection from `$LANG` / system settings
2. Create `extract_strings.py` — use `xgettext` or custom regex to find `tr("...")` calls, generate `.pot`
3. Generate initial `.pot` from all Python files
4. Create English `.po` reference file
5. Wire at startup: detect system locale → load `.mo` → set `QtCore.QLocale`

### Phase 2: String Audit (1-2 sessions)
6. Audit all `.py` files in `src/atbcmder/` — wrap every user-visible string with `tr()`
7. Pay special attention to:
   - Dialog titles, labels, buttons
   - Status bar messages
   - Error messages
   - Menu items and actions
   - Toolbar tooltips
   - Config option labels and help text
8. Generate updated `.pot` with all strings

### Phase 3: Language Dialog (1 session)
9. Create `LanguageDialog` — list of available languages from `locale/` subdirectories
10. Add menu item: Configuration → Language
11. On language change: save to config, show restart required message

### Phase 4: Community Translations (ongoing)
12. Create CONTRIBUTING guide for translators
13. Add CI workflow: validate `.po` files on PR

## Dependencies

- `gettext` (stdlib)
- `babel` (optional, for easy `.po` compilation)

## Files Affected

- `src/atbcmder/core/i18n.py` — new file
- `src/atbcmder/locale/` — new directory with language subdirectories
- `src/atbcmder/scripts/extract_strings.py` — new file
- `src/atbcmder/ui/language_dialog.py` — new file
- `src/atbcmder/ui/main_window.py` — add language menu, wire i18n at startup
- Every `.py` file with user-visible strings — wrap with `tr()`

## Testing

- Unit test `tr()`: verify string lookup works, fallback to original
- Unit test locale detection: mock `$LANG`, verify correct `.mo` loaded
- Check: all `.po` files are valid
- Integration test: switch language, verify dialog titles change
