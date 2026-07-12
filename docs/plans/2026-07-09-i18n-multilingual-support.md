# i18n Multilingual Support Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Complete i18n wiring on top of the existing `core/i18n.py` framework: wrap all ~296 user-visible strings, wire gettext into startup, mine translations from the upstream 30 Pascal `.po` files, and implement live reload.

**Architecture:** `core/i18n.py` upgraded with `change_language()` + `language_changed` subscriber mechanism (pure-Python, no Qt deps). `retranslate.py` provides `retranslate_all()` walking top-level widgets calling `retranslate_ui()` where defined. `main.py` calls `i18n.setup()` at startup and registers a subscriber that triggers `retranslate_all()`. Three scripts under `scripts/`: `extract_strings.py` (scans `tr()`/`ntr()` → `.pot`), `mine_translations.py` (filters upstream `language/doublecmd.<lang>.po` by our msgid set → `locale/<lang>/LC_MESSAGES/atbcmder.po`), `compile_mo.py` (compiles `.mo`).

**Tech Stack:** Python 3.12 stdlib `gettext`/`locale`; PySide6; `msgfmt` (gettext tool, bundled on macOS/Linux) or babel fallback; simple regex `.po` parser (no external dep).

**Languages (30, matching upstream `language/`):**
be, bg, ca, cs, da, de, el, es, fr, hr, hu, it, ja, ko, nb, nl, nn, pl, pt, pt_BR, ro, ru, sk, sl, sr, sr@latin, tr, uk, zh_CN, zh_TW

---

## Phase 0 · Framework upgrade

### Task 0.1 — i18n.py: add change_language() + subscriber mechanism
- Modify: `src/atbcmder/core/i18n.py`, `src/atbcmder/tests/test_i18n.py`
- Add `_subscribers: list[Callable[[str], None]]`, `on_language_changed(cb) -> unsubscribe`, refactor `setup()` to `_apply_language(lang)`, add `change_language(lang)` (no-op if same lang, else apply + notify subscribers)
- Tests: `test_change_language_swaps_translation`, `test_change_language_same_lang_no_op`

### Task 0.2 — main.py: call i18n.setup() at startup per config
- Modify: `src/atbcmder/main.py`
- Read `cfg.get("language", "po_file", default=None)`, call `i18n.setup(language=lang)`
- Test: small `_resolve_language(cfg)` helper testable without Qt

## Phase 1 · Live reload infrastructure

### Task 1.1 — Create core/retranslate.py
- Create: `src/atbcmder/core/retranslate.py`, `src/atbcmder/tests/test_retranslate.py`
- `retranslate_all()` walks `QApplication.topLevelWidgets()` recursively calling `retranslate_ui()` where defined

### Task 1.2 — MainWindow registers retranslate subscriber
- Modify: `src/atbcmder/ui/main_window.py`
- `i18n.on_language_changed(lambda _l: retranslate_all())`

## Phase 2 · Wrap strings in core UI files

Template per file:
1. grep for strings at: `setWindowTitle|setText\(|setStatusTip|setToolTip|addAction\("|QLabel\("|QPushButton\("|QMessageBox|QMenu\("`
2. Add `from atbcmder.core.i18n import tr` (and `ntr` if needed)
3. Wrap every user-visible string with `tr("...")`
4. Add `retranslate_ui()` method that re-applies labels/titles/tips
5. Run file's existing tests; commit

### Task 2.1 — ui/main_window.py (~60 strings; retranslate_ui rebuilds menu action text/tooltip/window title)
### Task 2.2 — ui/file_panel.py (~40 strings; retranslate column headers, tab text)
### Task 2.3 — ui/dialogs.py (~30 strings)
### Task 2.4 — ui/viewer.py (~15)
### Task 2.5 — ui/editor.py (~15)
### Task 2.6 — ui/search_dlg.py (~25)
### Task 2.7 — ui/sync_dirs_dlg.py (~30; best upstream match rate)
### Task 2.8 — ui/split_link_dlg.py (~15)
### Task 2.9 — ui/checksum_dlg.py (~10)
### Task 2.10 — ui/multi_rename.py (~25)
### Task 2.11 — ui/properties_dlg.py (~20)
### Task 2.12 — ui/archive_dlg.py (~15)
### Task 2.13 — ui/terminal_widget.py (few)

## Phase 3 · Wrap strings in options pages

### Task 3.1 — ui/options/options_dialog.py (page titles, left tree labels; retranslate_ui resets tree)
### Task 3.2 — page_editor.py
### Task 3.3 — page_fileview.py
### Task 3.4 — page_hotkeys.py
### Task 3.5 — page_hotlist.py
### Task 3.6 — page_language.py (also wrap page_title, group, labels, note text → tr("Live reload: changes apply immediately."))
### Task 3.7 — page_packer.py
### Task 3.8 — page_plugins.py
### Task 3.9 — page_viewer.py

## Phase 4 · Extraction script

### Task 4.1 — scripts/extract_strings.py
- Create `src/atbcmder/scripts/extract_strings.py`, `src/atbcmder/tests/test_extract_strings.py`
- Regex-parse `tr(...)` and `ntr(s, p, n)` string literals (single/double quote, concatenated literals, escapes)
- Output `.pot` to `src/atbcmder/locale/atbcmder.pot`
- Test: parse a sample .py, assert extracted entries
- Run once to generate base `.pot`; commit

## Phase 5 · Mining script + 30 languages

### Task 5.1 — scripts/mine_translations.py
- Create `src/atbcmder/scripts/mine_translations.py`, `src/atbcmder/tests/test_mine_translations.py`
- Simple `.po` parser (multi-line msgid/msgstr concatenation)
- Build `{msgid: msgstr}` from `language/doublecmd.<lang>.po`; filter by our `.pot` msgid set; write `locale/<lang>/LC_MESSAGES/atbcmder.po`
- Test: small upstream .po + pot, assert only matching entries written
- Run once: process all 30 upstream files; commit
- Print coverage stats (hit / total / %)

### Task 5.2 — scripts/compile_mo.py
- Create `src/atbcmder/scripts/compile_mo.py`, `src/atbcmder/tests/test_compile_mo.py`
- Use stdlib `msgfmt` if available else babel.messages.mofile else minimal self-compiled
- Test: compile tiny .po, load via gettext.translation, assert translated text
- Run once over `locale/`; commit `.mo` files

### Task 5.3 — tests/test_i18n_real_mo.py
- Load real zh_CN `.mo`, assert `tr("Open") == "打开"` (or a known upstream-translated string that we also wrap)
- Commit

## Phase 6 · LanguagePage live reload

### Task 6.1 — page_language.py: switch → change_language → retranslate
- Modify `src/atbcmder/ui/options/page_language.py`
- `_lang_combo.currentTextChanged` → if differs from current: save config, call `i18n.change_language(lang)`, signal triggers retranslate_all via MainWindow subscriber
- Update `_note` text to `tr("Live reload: changes apply immediately.")`
- Test: mock `i18n.change_language` in test_options_pages

## Phase 7 · Regression + smoke tests

### Task 7.1 — Full test suite green
```bash
PYTHONPATH=. conda run -n ATBDoubleCMD python -m pytest src/atbcmder/tests/ -v
```

### Task 7.2 — tests/test_all_translations_load.py
- Iterate `locale/<lang>/LC_MESSAGES/atbcmder.mo`; load via gettext; assert each is GNUTranslations (not NullTranslations)
- Commit

### Task 7.3 — Manual acceptance checklist (doc only)
- zh_CN, de, fr, ja, ru all render Chinese/German/French/Japanese/Russian
- Toggle back to en restores English, no encoding glitches
- Missing msgid falls back to English silently

## Phase 8 · Tooling + docs

### Task 8.1 — scripts/build_translations.py
- One-command driver: extract → mine → compile. Commit.

### Task 8.2 — docs/i18n.md
- How to mark strings (`tr()`), build flow, add new language, contributor translation guide. Commit.

### Task 8.3 — (Optional) .gitignore
- Decision: commit `.mo` files (preferred — no compile step for users; ~1.5MB total)

---

## Dependencies & Risks
- stdlib `gettext`/`locale`, PySide6, `msgfmt` or babel
- `&` mnemonics preserved inside `tr("&File")`
- Pascal `%d` format placeholders vs Python f-strings: if literal mismatch, msgstr stays empty (English fallback); report coverage; fix later
- Scripts go under `scripts/` (has `__init__.py`)

## Files Affected
**Modified:** `core/i18n.py`, `main.py`, `ui/main_window.py`, `ui/file_panel.py`, `ui/dialogs.py`, `ui/viewer.py`, `ui/editor.py`, `ui/search_dlg.py`, `ui/sync_dirs_dlg.py`, `ui/split_link_dlg.py`, `ui/checksum_dlg.py`, `ui/multi_rename.py`, `ui/properties_dlg.py`, `ui/archive_dlg.py`, `ui/terminal_widget.py`, `ui/options/options_dialog.py` + 8 page_*.py, `tests/test_i18n.py`, `tests/test_options_pages.py`
**Created:** `core/retranslate.py`, `scripts/extract_strings.py`, `scripts/mine_translations.py`, `scripts/compile_mo.py`, `scripts/build_translations.py`, `locale/atbcmder.pot`, `locale/<30 langs>/LC_MESSAGES/atbcmder.po`+`.mo`, `tests/test_retranslate.py`, `tests/test_extract_strings.py`, `tests/test_mine_translations.py`, `tests/test_compile_mo.py`, `tests/test_i18n_real_mo.py`, `tests/test_all_translations_load.py`, `docs/i18n.md`