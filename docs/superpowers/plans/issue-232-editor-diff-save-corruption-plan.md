# Plan: Issue #232 — Editor and diff viewer save corruption

Spec: `docs/superpowers/specs/issue-232-editor-diff-save-corruption-spec.md`

## Chunk 1 — Diff viewer (Tasks 1, 2)
- `src/atbcmder/core/differ.py`: add `TextFileContent` dataclass and `TextDiffer.read_file_info`;
  `read_file_safe` delegates.
- `src/atbcmder/ui/diff_viewer.py`: use `read_file_info`; store `_*_final_newline`, `_*_lossy`;
  OR lossy into the read-only guard; save appends final newline and converts to stored EOL.
- Update `tests/test_diff_viewer.py` mock to patch `read_file_info`.

## Chunk 2 — Editor (Tasks 3–6)
- `src/atbcmder/ui/editor/window.py`: shared `resolve_codec_name`; strict decode with lossy
  read-only mode; size-cap prompt; reload restores encoding on cancel/failure; dirty on
  EOL/save-encoding change.
- `src/atbcmder/ui/editor/status_bar.py`: reopen submenu emits without relabelling.

## Chunk 3 — Tests and i18n (Tasks 7, 8)
- `tests/codereview/20261114_230000/test_issue232_save_integrity.py`.
- `scripts.sync_catalogs`, translate new msgids (zh_CN at least plus all catalogs).
- Verify: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`; `ruff check src`.
