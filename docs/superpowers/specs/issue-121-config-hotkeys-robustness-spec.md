# Issue #121 — Config/hotkeys robustness (spec)

Parent epic: #108 (step 13 of 22). Scope limited to issue #121 acceptance criteria.

## Problems
1. `coerce_types` keeps a non-numeric string when the default is int/float, so
   `auto_refresh.attr_poll_interval <= 1` raises `TypeError` at every launch.
   `Config.__new__` publishes `_instance` before `_load()`, so a load crash leaves
   a half-initialised singleton.
2. `HotkeyManager.load_user_hotkeys` only logs a parse error; the next
   `save_user_hotkeys` overwrites the file with in-memory overrides → custom
   bindings lost.
3. `Config._load` deletes the legacy `hotkeys` block. Before commit 40c01f8d the
   block held real user bindings (`Config().set("hotkeys", ctx, key, cmd)`), so
   deleting without migration loses them.
4. `import_all_from_zip` restores keychain credentials before validating the
   XML files, and copies unparsed XML over the live config.

## Design decisions (autonomous, ≥90% confidence)
- `coerce_types`: an int/float default whose value cannot be converted falls back
  to the default (logged). A dict default receiving a non-dict scalar falls back
  to the default copy. bool handling unchanged.
- `Config.__new__`: build and load the instance, then publish it. If `_load`
  raises unexpectedly, log, fall back to pure defaults (no save, so the user's
  file is untouched) and still publish a fully initialised instance.
- Hotkeys: on parse failure, discard partial overrides, copy the file to
  `atbcmder_hotkeys.xml.bak.<ts>`. If the backup fails, block saving for the
  session (error logged) so the only copy is never overwritten.
- Legacy migration: if `hotkeys` is a `{ctx: {key: cmd}}` dict and
  `atbcmder_hotkeys.xml` does not exist, write those entries as overrides in the
  standalone format (no-op entries are purged by HotkeyManager on next save).
  The block is removed from `atbcmder.xml` only after the migration file is
  written; existing standalone files always win.
- ZIP import: extract → parse every XML (ET) → decode/decrypt credentials →
  only then copy XML files and merge credentials. `credential_backup` gains
  `decode_credentials()` / `merge_credentials()`; `import_credentials()` keeps its
  signature and composes them.
- No new UI strings (errors surface through existing translated dialogs), so no
  locale changes are needed.

## Task list
- [x] Task 1: Tests with corrupt fixtures (config values, hotkey file, legacy block, ZIP)
- [x] Task 2: Numeric/dict coercion fallback + safe singleton init
- [x] Task 3: Corrupt hotkey file backup + save guard
- [x] Task 4: Legacy hotkeys migration into atbcmder_hotkeys.xml
- [x] Task 5: ZIP import validates all XML and credentials before applying
- [ ] Task 6: Full test suite + grill audit
