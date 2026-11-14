# Plan: Issue #205 — Ruff CI gate and lint debt

1. pyproject `[tool.ruff]` + `.github/workflows/test.yml` lint step.
   Verify: `ruff check src` uses config (`ruff check --show-settings` shows select).
2. F821/F811: edit the 10 files listed by `ruff check src --select F821,F811`.
   Verify: selection reports 0; `python -c "import <module>"` for each touched module.
3. B023/F841: `core/stream_copy_worker.py:588`, `ui/archive_dlg.py:304`, F841 list.
   Verify: selection reports 0.
4. F401: `ruff check src --select F401 --fix` on non-shim modules; `# noqa: F401`
   on `__init__.py` re-exports and modules whose names are imported/patched elsewhere
   (grep `from atbcmder.<mod> import <name>` and `"atbcmder.<mod>.<name>"`).
   Verify: `ruff check src` → 0; `python -m compileall -q src`; import all modules.
5. S110 triage file-by-file in core/ and vfs/. Verify: every remaining S110 site
   carries a justification comment; pytest for touched modules.
6. Test `tests/codereview/20261113_ruff_gate/test_ruff_gate.py` runs ruff (skip if
   ruff not installed). Full suite:
   `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
