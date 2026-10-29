# Clipboard Collision Naming Implementation Plan

> **For agentic workers:** Use executing-plans; track verified work below.

**Goal:** Make local clipboard copy collisions produce safely named copies.
**Architecture:** Pure planning callback, modal name dialog, explicit destination
mapping on the existing QThread copy worker. Existing dispatch handles moves/VFS.
**Tech Stack:** Python 3.12+, PySide6, pytest, gettext.
**Spec:** docs/superpowers/specs/issue-89-paste-conflicts-spec.md

## Global Constraints
Only cm_PasteFromClipboard copy behavior changes. Preserve source and existing
targets, symlinks, empty directories, cancellation and all 31 translations.

## Review Focus
Duplicate clipboard basenames; invalid custom paths; destination creation races;
dotted folders and dangling symlinks; cancellation after an earlier choice.

### Task 1: Naming and dialog
Files: core/clipboard_copy.py, ui/paste_rename_dialog.py,
tests/test_clipboard_copy.py, tests/test_paste_rename_dialog.py.
Interface: plan_clipboard_copy(sources, dest_dir, resolve) -> dict[str, str] | None;
resolver(source, suggested_name, reserved_paths) -> tuple[str, bool] | None.
- [x] Write tests with literal naming expectations and rejection assertions; observe RED.
- [x] Implement name generation/validation and modal dialog; observe GREEN.

### Task 2: Safe transfer integration
Files: core/file_ops.py, ui/main_window.py, tests/test_clipboard_commands.py.
Interface: CopyMoveWorker(..., destinations: dict[str, str] | None = None).
- [x] Write real disk-copy tests including races and cancellation; observe RED.
- [x] Pass destinations directly to worker and use exclusive creation in mapped mode.
- [x] Route local clipboard copies through planner; retain moves/VFS/F5 behavior.
- [x] Run all clipboard/copy regressions and commit.

### Task 3: Localization and release validation
Files: scripts/glossary_data.py, locale PO/MO/POT, i18n tests.
- [x] Extract new strings with no warnings; add curated translations in 31 locales.
- [ ] Compile and run full i18n checks, targeted and full test suite.
- [x] Audit acceptance criteria, obtain independent review, fix findings.
- [ ] Commit, push, create PR, run CI, merge and synchronize main.
