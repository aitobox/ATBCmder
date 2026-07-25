# Uniform File View Background Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Disable alternating row colors in `FileTableView` to ensure a uniform base background across all file items, highlighting a row only when focused (`is_act`) or selected (`is_sel`).

**Architecture:** Update `FileTableView.__init__` in `src/atbcmder/ui/file_panel.py` to set `self.setAlternatingRowColors(False)` and add unit test verification in `tests/test_file_panel.py`.

**Tech Stack:** Python 3.12, PySide6 (Qt6), pytest.

## Global Constraints

- Python 3.12+ type hints everywhere.
- Maintain existing focus and selection highlight behavior in `FileSystemModel`.

---

### Task 1: Disable alternating row colors in FileTableView and update tests

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py:61`
- Test: `tests/test_file_panel.py`

**Interfaces:**
- Consumes: `FileTableView`
- Produces: `FileTableView` with `alternatingRowColors() == False`

- [ ] **Step 1: Write the failing test**

Add `test_file_table_view_alternating_row_colors_disabled` to `tests/test_file_panel.py`:

```python
def test_file_table_view_alternating_row_colors_disabled(qtbot):
    model = FileSystemModel()
    view = FileTableView(model)
    qtbot.addWidget(view)
    assert view.alternatingRowColors() is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py::test_file_table_view_alternating_row_colors_disabled -v`
Expected: FAIL with `AssertionError: assert True is False` (because `alternatingRowColors()` is currently `True`).

- [ ] **Step 3: Implement minimal change in FileTableView**

In `src/atbcmder/ui/file_panel.py`:
Change:
```python
        self.setAlternatingRowColors(True)
```
To:
```python
        self.setAlternatingRowColors(False)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py::test_file_table_view_alternating_row_colors_disabled -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/file_panel.py tests/test_file_panel.py
git commit -m "fix(ui): disable alternating row colors for uniform file view background"
```
