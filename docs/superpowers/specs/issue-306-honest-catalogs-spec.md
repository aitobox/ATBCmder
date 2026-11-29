# Issue #306: Honest catalog coverage

Parent Epic: #305. Step 1 of 5. Blocks #307–#310.

## Problem

All 31 catalogs report full coverage, but about 5,000 entries hold the English
msgid copied into `msgstr`. Every catalog also carries 143–210 entries that are
no longer in `atbcmder.pot`, and they still compile into the `.mo` files.

## Design

### 1. Identical-string allow-list (`scripts/i18n_identical.py`)

One module decides when `msgstr == msgid` is legitimate:

- **Rule-based (all locales):** the msgid has no natural-language word once
  placeholders (`%s`, `%(name)s`, `{host}`), digits and punctuation are removed.
  A natural-language word is an alphabetic token of two or more letters that is
  not all caps (`GPU`, `KB`, `PDF`), not CamelCase (`SetExportCommand`, an
  internal command id used as its own description), and not in the set of
  product names and technical terms (`Dropbox`, `WebDAV`, `iCloud`, `macOS`,
  `ATBCmder`, ...). Single letters and short unit tokens such as `ms` and `s`
  are not words.
- **Per-locale (`IDENTICAL_OK[locale]`):** words that really are spelled the
  same in that language (German `Name`, French `Description`). The list starts
  empty. Translation subtasks #307–#310 add to it when they confirm an
  identical translation.

`is_identical_ok(msgid, locale)` combines both. The catalog test and the
clearing script use it.

### 2. Clear copied English (`scripts/clear_identical.py`)

A one-shot script (kept for re-runs) that empties `msgstr` wherever it equals
the msgid and the allow-list does not cover it. Plural entries (`msgstr[n]`)
are not touched: they are excluded from the check. Empty entries fall back to
English at runtime, which is the honest state.

### 3. Obsolete stale entries (`scripts/sync_catalogs.py`)

`sync_catalogs` now marks every active entry whose msgid is not in the
template as obsolete (`#~` prefix on every line), the same way `msgmerge` does.
If a template msgid later reappears and the catalog only has it as an obsolete
entry, the entry is revived with its translation instead of a new, empty entry
being appended.

The old docstring said catalogs keep msgids looked up dynamically. An audit of
the 260 distinct stale msgids found exactly one still used at runtime: the SSH
host-key warning, translated through the `HOST_KEY_MISMATCH_MSG` constant. It
gets a static `tr()` marker so the extractor puts it in the template. The other
259 are removed UI strings (old `&` menu titles, replaced dialogs), log-only
text, XML tag names or the legacy singular entry for an `ntr()` plural.

`compile_mo` already reads entries through `parse_po`, which skips comment
lines, so obsolete entries leave the `.mo` files.

### 4. Wrap remaining literals

| File | Literal | Fix |
|---|---|---|
| `ui/search_dlg.py` | `" KB"` suffix | `" " + tr("KB")`, set in `retranslate_ui` |
| `ui/split_link_dlg.py` | `" MB"` suffix | `" " + tr("MB")`, set in `retranslate_ui` |
| `ui/system_tools/system_status_panel.py` | `"0.0 GB"` placeholders and `f"{x:.1f} GB"` values | `safe_tr("%.1f GB", x)` |
| `ui/options/page_plugins.py` | `DSX`/`WCX`/`WDX`/`WFX`/`WLX` tab names | DC captions: `tr("Search plugins") + " (DSX)"` etc., set in `retranslate_ui` |

### 5. Test (`tests/i18n/test_catalog_honesty.py`)

- Fails when any catalog has an active singular entry with `msgstr == msgid`
  outside the allow-list.
- Fails when a catalog has an active entry missing from the template.
- Unit tests for `is_identical_ok`, obsolete marking and revival.

## Edge cases

- Multi-line msgids/msgstrs: the obsolete writer prefixes every line, including
  continuation lines and `#:` / `#,` comments are dropped as `msgmerge` does.
- Catalog header (`msgid ""`) is never marked obsolete.
- Re-running `sync_catalogs` is idempotent: already-obsolete blocks stay as is.
- Entries with `msgstr == msgid` that are filled later by translation subtasks
  with the same text need a per-locale allow-list entry, or the test fails.

## Task list

- [x] Task 1: Allow-list module and unit tests
- [x] Task 2: Obsolete marking and revival in `sync_catalogs`, with tests
- [x] Task 3: Static marker for `HOST_KEY_MISMATCH_MSG`
- [x] Task 4: Wrap KB/MB suffixes, GB values and plugin tab names
- [x] Task 5: Clear copied English in all catalogs, run `sync_catalogs`
- [x] Task 6: Catalog honesty test; recompile `.mo`; tests/i18n and ruff pass
