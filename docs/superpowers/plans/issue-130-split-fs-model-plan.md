# Plan — Issue #130, fs_model split

1. Run the baseline: `PYTHONPATH=src pytest tests/ -q` in a clean worktree of `main`.
2. Use a marker-based splitter to move the line ranges verbatim into the 3 new modules.
3. Clean up imports, guided by pyflakes. Expect no undefined names.
4. Add re-exports, update 2 patch targets, add the split guard test.
5. Run the focused suites (model, loaders, icons, VFS, settings), then the full suite. Compare with the baseline.
