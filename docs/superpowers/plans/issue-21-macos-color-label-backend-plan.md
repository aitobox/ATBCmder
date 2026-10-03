# Plan: macOS Color Label Backend (Read-Only)
*Issue #21 — Branch: agent/issue-21-macos-color-label-backend*

## Task List

### Task 1: Write failing tests (TDD — red phase)
**File**: `tests/test_macos_color_tags.py`
- Test `get_color_tags` with mocked NSWorkspace returning ["Red"] → expect `["Red"]`
- Test `get_color_tags` with mocked NSWorkspace returning None → expect `[]`
- Test `get_color_tags` with simulated ImportError (no PyObjC) → expect `[]`
- Test `get_color_tags` on VFS path `"vfs://foo/bar"` → expect `[]` (no system call)
- Test `get_color_tags` non-macOS (mock `sys.platform = "linux"`) → expect `[]`
- Test `get_primary_tag` with tags → first tag returned
- Test `get_primary_tag` with no tags → `None`
- Test `MACOS_FINDER_TAGS` has 7 entries, all RGB tuples
- Test `MACOS_FINDER_TAG_ORDER` has 7 entries in correct Finder order

**Run**: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_macos_color_tags.py -v`
Expected: All FAIL (module doesn't exist yet)

### Task 2: Implement `src/atbcmder/platform/macos_color_tags.py`
Create the module with:
- Module docstring
- `MACOS_FINDER_TAGS: dict[str, tuple[int, int, int]]`
- `MACOS_FINDER_TAG_ORDER: list[str]`
- `get_color_tags(path: str) -> list[str]`
- `get_primary_tag(path: str) -> str | None`

**Run tests**: Expected all PASS

### Task 3: Update `src/atbcmder/platform/__init__.py`
Add exports for the new module's public symbols.

**Run tests**: Expected all still PASS

### Task 4: Run full test suite — zero regressions
```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -v
```
Expected: All pass, no regressions.

### Task 5: Commit
```bash
git add src/atbcmder/platform/macos_color_tags.py
git add src/atbcmder/platform/__init__.py
git add tests/test_macos_color_tags.py
git add docs/superpowers/
git commit -m "feat(platform): add macOS color label read backend via NSWorkspace (closes #21)"
```
