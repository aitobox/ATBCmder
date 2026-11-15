# Plan: Issue #234 — Smaller robustness items

Spec: `docs/superpowers/specs/issue-234-smaller-robustness-items-spec.md`.
Tests: `tests/codereview/20261114_120000/test_issue_234_robustness.py`.

Each task is TDD: write the test, see it fail, implement, see it pass.

1. SMB: test that `_cleanup_temp_dir` leaves a non-empty dir intact (rmtree would delete) and removes an empty one.
2. LLM keys: test `keys_stored_in_plaintext` when the keyring store fails; test the export ZIP's `atbllm.xml` has empty API keys without credentials and keeps them with credentials.
3. Licence: test frozen + missing dylib → UNKNOWN/0; unfrozen keeps TRIAL_ACTIVE/90.
4. CSV: test `sniff_encoding` on a UTF-8 sample cut mid-character → `utf-8`.
5. JPEG: test the EXIF/ICC splice keeps the segments and resets orientation; test that an overwrite keeps the EXIF.
6. textutil: test `_run_textutil` returns None on timeout; test that a stale generation result is ignored.
7. Sync catalogs, translate new strings, run the full suite and ruff.
