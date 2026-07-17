# Design: System Language Follow Option

## Overview

Add a "System Language" option to the Language settings page that automatically
follows the OS locale. This is the default for new installations. The existing
auto-detection infrastructure in `main.py` and `i18n.py` is already in place;
this design connects it to the UI.

## Goals

- New users get the right language out of the box without manual configuration.
- Existing users are unaffected (their `po_file` config value is preserved).
- When the system language is not supported, the settings page shows an inline
  hint instead of failing silently.

## Non-Goals

- No migration of existing `po_file = "en"` configs.
- No startup dialog or status-bar notification for unsupported languages.

---

## Architecture

### Existing Infrastructure (unchanged)

- `main.py` → `_resolve_language()`: already returns `None` when `po_file` is
  `"auto"`, `""`, or `None`.
- `i18n.setup(language=None)`: already calls `locale.getlocale()` to
  auto-detect the system language and falls back to English when unsupported.

### New / Modified Pieces

#### 1. `src/atbcmder/core/config.py`

Change the `DEFAULTS` entry:

```python
# Before
"language": {"po_file": "en", "help_lang": "en"},

# After
"language": {"po_file": "auto", "help_lang": "en"},
```

Only affects fresh installs where no `atbcmder.xml` yet exists.

#### 2. `src/atbcmder/core/i18n.py`

Add one public helper:

```python
def detect_system_language() -> str:
    """Return the raw system locale language code, e.g. 'zh_CN' or 'en'."""
    import locale as _locale_mod
    try:
        lang_code, _ = _locale_mod.getlocale()
        return lang_code or "en"
    except Exception:
        return "en"
```

This avoids importing `locale` directly in the UI layer and provides a
single, testable entry point.

#### 3. `src/atbcmder/ui/options/page_language.py`

**Combo box structure** (built in `load_settings`):

```
Index 0  │ System Language          (item data = "auto", selectable)
Index 1  │ ── (separator) ──        (not selectable, greyed out)
Index 2  │ en
Index 3  │ zh_CN
Index 4  │ zh_TW
  …      │ …
```

The separator is implemented as a `QStandardItem` with
`setEnabled(False)` and `setSelectable(False)` on the underlying
`QStandardItemModel`.

**Inline hint label (`_lang_hint`)**:

- Hidden by default.
- Shown/updated whenever the selected item changes to/from index 0.
- Logic:

  ```
  if selected == "System Language":
      sys_lang = detect_system_language()
      if sys_lang in list_available_languages():
          show blue label: "Detected system language: {sys_lang}"
      else:
          show orange label: "Your system language ({sys_lang}) is not
                              supported — displaying in English"
  else:
      hide label
  ```

**`load_settings()`**:

```python
current = cfg.get("language", "po_file", default="auto")
if current in ("auto", "", None):
    self._lang_combo.setCurrentIndex(0)   # System Language
else:
    idx = self._lang_combo.findData(current)
    if idx >= 0:
        self._lang_combo.setCurrentIndex(idx)
```

Each language item stores the language code as `item data`; the
separator stores `None`; the System Language item stores `"auto"`.

**`save_settings()`**:

```python
data = self._lang_combo.currentData()
cfg.set("language", "po_file", data if data else "auto")
```

**`reset_defaults()`**: sets combo to index 0 ("System Language" / `"auto"`).

#### 4. Translations (zh_CN / zh_TW `.po` files)

New strings to add:

| msgid | zh_CN | zh_TW |
|-------|-------|-------|
| `System Language` | `系统语言` | `系統語言` |
| `Detected system language: %s` | `检测到系统语言：%s` | `偵測到系統語言：%s` |
| `Your system language (%s) is not supported — displaying in English` | `您的系统语言（%s）暂不支持，已回退至英文显示` | `您的系統語言（%s）尚未支援，已改以英文顯示` |

---

## Data Flow

```
startup
  └── Config.get("language", "po_file") → "auto"
  └── _resolve_language() → None
  └── i18n.setup(language=None) → locale.getlocale() → "zh_CN"
  └── _apply_language("zh_CN") → loads zh_CN translation

settings page opened
  └── load_settings() → po_file = "auto" → select index 0
  └── _on_combo_changed(0) → detect_system_language() → "zh_CN"
                           → "zh_CN" in available → show blue hint

user picks "zh_TW" explicitly
  └── save_settings() → cfg.set("language", "po_file", "zh_TW")
  └── change_language("zh_TW") → retranslate UI live
```

---

## Error Handling

- `detect_system_language()` has a broad `except` that returns `"en"` —
  locale detection is platform-specific and can fail on some macOS setups.
- If the combo model cast fails (unlikely), the separator insertion is
  skipped gracefully, leaving a normal non-interactive item.

---

## Testing

- Unit test `detect_system_language()` with monkeypatched `locale.getlocale`.
- Unit test `load_settings` with `po_file = "auto"` selects index 0.
- Unit test `save_settings` with index 0 selected saves `"auto"`.
- Manual: launch app fresh (no XML), confirm system language is applied.
- Manual: set unsupported language as system locale (via env `LANG=ar_SA.UTF-8`),
  open settings, confirm orange hint appears.
