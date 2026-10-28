# Cloud dependency packaging implementation plan

> **For agentic workers:** Use `executing-plans` inline, task by task, followed by a fresh whole-branch review.

**Goal:** Bundle functioning Dropbox SDK dependencies in all existing Nuitka builds.

**Architecture:** Explicit includes plus one interpreter-local preflight script; preserve current build commands and VFS contracts.

**Tech Stack:** Python 3.12+, Bash, Nuitka, pytest, gettext.

**Spec:** `docs/superpowers/specs/issue-86-dropbox-bundle-spec.md`.

## Global constraints

- Keep macOS AppKit linker flags, signing and architecture behavior.
- Use the same interpreter for pip, verification and Nuitka.
- No real account credentials in tests or logs.
- Localize the new message across every existing catalog.

## Review focus

Missing transitive runtime; failed pip; successful pip with still-broken imports; interpreter path quoting; healthy offline builds. Each is exercised by preflight unit tests or script integration assertions.

## Task 1: Build dependency contract

Files: create `scripts/check_cloud_dependencies.py`, `tests/test_cloud_packaging.py`; modify the four `scripts/build_app*.sh` / `scripts/ci/build_target.sh` entry points.

Interface: `missing_dependencies() -> list[str]`, `main(argv: list[str] | None = None) -> int`; CLI defaults to check-only and supports `--install`.

- [x] Write tests for all four package includes/no Stone exclusion and preflight failure/success/install/recheck behavior.
- [x] Run `PYTHONPATH=src:. conda run -n ATBCmder pytest tests/test_cloud_packaging.py -q` and confirm failure.
- [x] Implement imports and interpreter-local pip/recheck; integrate before compilation in all entry points.
- [x] Rerun tests and Bash syntax checks; commit with reference to #86.

## Task 2: Installation error localization

Files: `src/atbcmder/vfs/dropbox_vfs.py`, `tests/test_dropbox_vfs.py`, glossary, POT and all existing PO/MO catalogs.

Interface: preserve `DropboxVFS.connect() -> bool` and `last_error`; unavailable SDK returns False before authorization.

- [x] Add a failing test asserting localized reinstall/update guidance and no `pip install` instruction.
- [x] Replace message with direct `tr()` literal; append curated translations and targeted catalog entries.
- [x] Compile catalogs and verify all locales resolve the new string; run VFS/build/i18n tests.
- [x] Commit verified changes.

## Task 3: Verification and delivery

- [ ] Run full pytest and cloud import preflight; investigate failures against baseline.
- [ ] Build/run a focused Nuitka standalone cloud smoke app and record what it proves.
- [ ] Review the whole branch, address actionable findings and record verification limits.
- [ ] Push branch, create/attach labeled PR, inspect CI and merge to main when eligible.
