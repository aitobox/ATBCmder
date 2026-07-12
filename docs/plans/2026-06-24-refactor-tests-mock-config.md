# Refactor Tests to Mock Config.get Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor unit tests to mock `Config.get` and prevent the `MainWindow` and `DirectoryLoader` from loading the user's home folder, thereby avoiding thread hangs.

**Architecture:** Use `unittest.mock.patch` to mock `Config.get` using a custom `mock_get` helper that returns `temp_dir` for paths. In `test_navigation_commands.py`, additionally mock `os.path.expanduser` so that the `"~"` path behaves as `temp_dir`.

**Tech Stack:** Python 3.12, PySide6, pytest-qt, unittest.mock

## Global Constraints
- Do not run commands on `master` branch without user consent.
- Maintain documentation integrity.
- All test modifications must be verified through the pytest runner.

---

### Task 1: Refactor `tests/test_navigation_commands.py`

**Files:**
- Modify: `tests/test_navigation_commands.py`

- [ ] **Step 1: Edit test file to include mock patches**

Update `test_navigation_commands.py` to patch `Config.get` and `os.path.expanduser` so that they return the temporary directory for any path requests.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBDoubleCMD/bin/python -m pytest tests/test_navigation_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_navigation_commands.py
git commit -m "test: mock Config.get and os.path.expanduser in navigation commands test"
```

### Task 2: Refactor `tests/test_sorting_commands.py`

**Files:**
- Modify: `tests/test_sorting_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_sorting_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBDoubleCMD/bin/python -m pytest tests/test_sorting_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_sorting_commands.py
git commit -m "test: mock Config.get in sorting commands test"
```

### Task 3: Refactor `tests/test_selection_commands.py`

**Files:**
- Modify: `tests/test_selection_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_selection_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBDoubleCMD/bin/python -m pytest tests/test_selection_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_selection_commands.py
git commit -m "test: mock Config.get in selection commands test"
```

### Task 4: Refactor `tests/test_tab_commands.py`

**Files:**
- Modify: `tests/test_tab_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_tab_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBDoubleCMD/bin/python -m pytest tests/test_tab_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_tab_commands.py
git commit -m "test: mock Config.get in tab commands test"
```

### Task 5: Refactor `tests/test_clipboard_commands.py`

**Files:**
- Modify: `tests/test_clipboard_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_clipboard_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBDoubleCMD/bin/python -m pytest tests/test_clipboard_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_clipboard_commands.py
git commit -m "test: mock Config.get in clipboard commands test"
```

### Task 6: Refactor `tests/test_panel_commands.py`

**Files:**
- Modify: `tests/test_panel_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_panel_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBDoubleCMD/bin/python -m pytest tests/test_panel_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_panel_commands.py
git commit -m "test: mock Config.get in panel commands test"
```

### Task 7: Comprehensive Verification

- [ ] **Step 1: Run all 13 command tests**

Run:
```bash
PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBDoubleCMD/bin/python -m pytest \
  tests/test_navigation_commands.py \
  tests/test_sorting_commands.py \
  tests/test_selection_commands.py \
  tests/test_tab_commands.py \
  tests/test_clipboard_commands.py \
  tests/test_view_commands.py \
  tests/test_panel_commands.py \
  tests/test_system_commands.py \
  tests/test_file_ops_extensions.py \
  tests/test_cmdline_commands.py \
  tests/test_history_commands.py \
  tests/test_layout_commands.py \
  tests/test_misc_commands.py \
  -v
```
Expected: All 13 tests pass without timing out or hanging.
