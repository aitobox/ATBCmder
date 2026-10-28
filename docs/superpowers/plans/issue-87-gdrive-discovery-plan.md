# Google Drive Discovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Restore packaged Google Drive connection when the static discovery document is absent.
**Architecture:** Keep bundled-data discovery first, retry only UnknownApiNameOrVersion online, preserve authorization classification and discard failed service state.
**Tech Stack:** Python 3.12+, PySide6, google-api-python-client, pytest, Nuitka.
**Spec:** docs/superpowers/specs/issue-87-gdrive-discovery-spec.md

## Global Constraints
Source stays in src/atbcmder; all changed functions typed. Preserve four existing package/data includes. Translate all new UI text across 31 languages. No account credentials in artifacts.

## Review Focus
- Missing static data: real SDK builds online and successfully probes/lists.
- Discovery network failure: localized guidance, disconnected/cleared service.
- Revoked credentials after fallback: VFSAuthExpiredError still reaches caller.
- Reconnect after failure/success: old service closed, stale errors/cache cleared.
- Present static data: no discovery HTTP request, only API probe/list.

### Task 1: Driver recovery
**Files:** src/atbcmder/vfs/gdrive_vfs.py; tests/test_gdrive_discovery.py.
**Interfaces:** GDriveVFS.connect() -> bool, close() -> None remain unchanged.
- [x] Add controlled-HTTP tests with real discovery.build/Credentials for static success, missing-doc recovery/probe/list and failed discovery. Add authorization and reconnect cleanup tests.
- [x] Run new tests; record expected RED for missing-doc recovery/clear errors.
- [x] Import UnknownApiNameOrVersion within optional dependency guard; scope fallback only to build; disable disk discovery cache. Localize errors without printing raw SDK data; reset connection state and close resources on failure.
- [x] Run targeted cloud/VFS tests and record GREEN.

### Task 2: Localization and packaged verification
**Files:** scripts/gdrive_translations.py, scripts/glossary_data.py, locale POT/31 PO/MO, tests/test_gdrive_discovery.py; verification doc.
**Interfaces:** curated MESSAGES/TRANSLATIONS imported into CURATED_TRANSLATIONS; no runtime widget interface change.
- [x] Add locale assertions, watch missing messages fail.
- [x] Add curated translations; extract literals with zero warnings and synchronize only issue messages (preserve unrelated Issue #88 backlog), compile catalogs.
- [x] Run full i18n tests, cloud packaging tests, standalone Nuitka smoke and full pytest suite.
- [x] Review scope and failure paths; document evidence/remaining live OAuth release validation and prepare reviewed PR submission. CI-gated merge is tracked in automation state.
