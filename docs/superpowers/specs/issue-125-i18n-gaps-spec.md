# Issue #125 — i18n gaps: missing retranslate_ui, unsafe tr() % formatting, untranslated strings

Parent epic: #108 (Step 17 of 22). Scope limited to audit items 36–38.

## 1. Live re-translation (`retranslate_ui`)
Live language switches are broadcast by `MainWindow` → `core.retranslate.retranslate_all()`,
which walks every top-level widget and calls `retranslate_ui()` on each. That walker *is*
the subscription, so dialogs only need a correct `retranslate_ui`; no per-dialog
`on_language_changed` (that would double-fire). Each dialog now creates widgets without
text and calls `retranslate_ui()` at the end of construction; state-dependent text is
re-derived from stored state:

| Dialog | State re-rendered |
|---|---|
| `ExternalAppDialog` / `NoExternalAppDialog` | chosen app, "(no extension)", post-browse "Open with" button |
| `PermissionOnboardingDialog` | sandbox/target description, FDA granted (at open vs. live), granted ✓ buttons |
| `PdfPropertiesDialog` | row labels, file size, page size, security value, tab titles |
| `CheckUpdateDialog` / `DownloadProgressDialog` | checking / up-to-date / available / error; downloading vs installing |
| `DiffViewerDialog` | toolbar, hunk indicator, binary summary panes, title |
| `OverwriteConfirmDialog`, `SyncPerformDialog`, `SyncErrorsDialog` | all static + count labels |
| `FontPanel` | "Styles: …" info line |

## 2. `tr(...) % x` → `safe_tr`
- `scripts/convert_tr_percent_to_safe_tr.py` (AST-based, conservative) rewrote 258 sites
  in 54 files. It only converts literal msgids whose placeholder count matches the args.
- `safe_tr` now accepts a single mapping for `%(name)s` messages; the 3 editor save/encoding
  error dialogs use it. `fs_model` status line and `text_panel` (which used Qt's
  `self.tr`, i.e. **no catalog at all**) converted too.
- Remaining tracked sites (asserted by `test_no_new_unsafe_tr_percent_formatting`):
  `worker/io_engine.py` (5, stdlib gettext in the worker process — needs language plumbing)
  and `ui/multi_rename.py` (1, `ntr()` plural; no `safe_ntr` yet).

## 3. Untranslated strings
`sync_dirs_dlg.py` stale-path errors shown in the sync error list (15 messages,
including a restructured "…; item preserved at %s" pair), `core/differ.py` size/
truncation markers, `font_panel.py` "Styles:". Log-only English (`log_operation`) left as is.
18 new msgids translated in all 31 locales (`scripts/update_issue125_i18n.py`).

## Task list
- [x] retranslate_ui for the 5 listed dialogs + 3 sync secondary dialogs
- [x] Convert close/error paths and all mechanically-safe sites to safe_tr; track remainder
- [x] Wrap listed f-strings in tr()/safe_tr with translations for all locales
- [x] Tests switch language and assert widget text updates
- [x] Full test suite passes
