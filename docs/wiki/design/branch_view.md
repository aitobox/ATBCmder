<!-- Source: docs/superpowers/plans/2026-07-13-branch-view-enhancement.md -->

# Branch View (Cmd+B) Enhancement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the existing `flat_view` scaffold into a production Branch View: streaming scan with progress, exclude patterns, no hard cap, a real Path column, fixed ext column, and Esc/Backspace exit.

**Architecture:** Keep the single `FileSystemModel` with `_flat_view` flag. Add `FileEntry.rel_dir` + `root` kwarg so flat entries carry a bare-filename `name` plus a relative-directory field. Add a 7th column `"path"` (hidden by default, shown in flat view). Rewrite `DirectoryLoader`'s flat branch to use recursive `os.scandir`, emit `batch`/`progress` signals, prune exclude dirs, and drop the silent 5000 cap. Wire the model to stream batches into the view, with a configurable soft cap. Add Esc/Backspace handling in `FileTableView.keyPressEvent` to exit flat view.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest with `qtbot`, conda env `ATBCmder`.

## Global Constraints

- Run tests with: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py -v`
- All functions annotated with type hints; module stdlib -> 3rd party -> project import grouping.
- No bare `except:`; use typed `except OSError` / `except PermissionError`.
- `FileEntry` uses `__slots__`; new slot must be added to the `__slots__` tuple and initialized in **both** constructor branches and `FileEntry.virtual`.
- Do not block the Qt UI thread; all directory scanning stays in `DirectoryLoader` (QThread).
- Toggle semantics: `Cmd+B` toggles on; `Esc` and `Backspace` exit *only* when in flat view. In normal view, `Backspace` keeps existing navigate-parent behavior, `Esc` does nothing.
- The pre-existing test `test_tab_panel_focus_navigation` is a known failure (per AGENTS.md); do not attempt to fix it.

---

## Task 1: Add `flat_view` defaults to config

**Files:**
- Modify: `src/atbcmder/core/config.py` (insert before `"history_size": 50,` around line 367)
- Test: `tests/test_fs_model.py` (append)

**Interfaces:**
- Produces: `Config().get("flat_view", "exclude_dirs")` -> `list[str]` (default `[]`); `"soft_cap"` -> `int` (default `50000`); `"batch_size"` -> `int` (default `400`).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_fs_model.py  (append)
def test_flat_view_config_defaults():
    from atbcmder.core.config import Config, _DEFAULTS
    fv = _DEFAULTS["flat_view"]
    assert fv["soft_cap"] == 50000
    assert fv["batch_size"] == 400
    assert fv["exclude_dirs"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py::test_flat_view_config_defaults -v`
Expected: FAIL with `KeyError: 'flat_view'`

- [ ] **Step 3: Add the defaults block**

Insert before the line `"history_size": 50,` in `_DEFAULTS` (around line 367):

```python
    "flat_view": {
        "exclude_dirs": [],
        "soft_cap": 50000,
        "batch_size": 400,
    },
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py::test_flat_view_config_defaults -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/config.py tests/test_fs_model.py
git commit -m "feat(flat_view): add flat_view defaults to config"
```

---

## Task 2: `FileEntry.rel_dir` slot + `root` kwarg + bare-filename `name` in flat view

**Files:**
- Modify: `src/atbcmder/core/fs_model.py:62-124` (`FileEntry.__slots__`, `__init__`, `virtual`)
- Test: `tests/test_fs_model.py` (append)

**Interfaces:**
- Produces: `FileEntry(entry=None, filepath=None, display_name=None, *, root=None)`; new attribute `rel_dir: str` (empty string in normal-view entries; relative directory like `"src/core"` in flat-view entries). `name` is the **bare filename** in flat view (was the full relpath — bug).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_fs_model.py  (append)
def test_file_entry_rel_dir_with_root(tmp_path):
    from atbcmder.core.fs_model import FileEntry
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    f = sub / "d.txt"
    f.write_text("x")
    fe = FileEntry(filepath=str(f), root=str(tmp_path))
    assert fe.name == "d.txt"           # bare filename, not "a/b/d.txt"
    assert fe.rel_dir == os.path.join("a", "b")
    assert fe.ext == "txt"              # regression: ext no longer corrupted

def test_file_entry_rel_dir_default_empty():
    from atbcmder.core.fs_model import FileEntry
    fe = FileEntry.virtual("x.txt")
    assert fe.rel_dir == ""
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py::test_file_entry_rel_dir_with_root tests/test_fs_model.py::test_file_entry_rel_dir_default_empty -v`
Expected: FAIL with `AttributeError: 'FileEntry' object has no attribute 'rel_dir'` / `TypeError: unexpected keyword argument 'root'`

- [ ] **Step 3: Update `__slots__` and constructors**

At `fs_model.py:62`, add `"rel_dir"`:
```python
    __slots__ = (
        "name", "path", "is_dir", "is_link", "is_hidden",
        "size", "mtime", "mode", "owner", "_pinyin", "_pinyin_full",
        "rel_dir",
    )
```

Replace `__init__` (fs_model.py:67-107) with:
```python
    def __init__(self, entry: os.DirEntry | None = None, filepath: str | None = None,
                 display_name: str | None = None, *, root: str | None = None) -> None:
        self._pinyin = None
        self._pinyin_full = None
        if entry is not None:
            self.name = entry.name
            self.path = entry.path
            self.is_link = entry.is_symlink()
            self.is_hidden = entry.name.startswith(".")
            try:
                self.is_dir = entry.is_dir(follow_symlinks=True)
                st = entry.stat(follow_symlinks=False)
                self.size = -1 if self.is_dir else st.st_size
                self.mtime = st.st_mtime
                self.mode = st.st_mode
                self.owner = _get_owner(st.st_uid)
            except OSError:
                self.is_dir = entry.is_dir(follow_symlinks=False)
                self.size = -1 if self.is_dir else 0
                self.mtime = 0.0
                self.mode = 0
                self.owner = ""
            self.rel_dir = ""
        else:
            assert filepath is not None
            self.path = filepath
            self.name = display_name if display_name is not None else os.path.basename(filepath)
            self.is_hidden = os.path.basename(filepath).startswith(".")
            try:
                self.is_link = os.path.islink(filepath)
                self.is_dir = os.path.isdir(filepath)
                st = os.lstat(filepath)
                self.size = -1 if self.is_dir else st.st_size
                self.mtime = st.st_mtime
                self.mode = st.st_mode
                self.owner = _get_owner(st.st_uid)
            except OSError:
                self.is_link = False
                self.is_dir = os.path.isdir(filepath)
                self.size = -1 if self.is_dir else 0
                self.mtime = 0.0
                self.mode = 0
                self.owner = ""
            if root:
                self.rel_dir = os.path.relpath(os.path.dirname(filepath), root)
            else:
                self.rel_dir = ""
```

Update `FileEntry.virtual` (fs_model.py:109-124) to set `rel_dir`:
```python
    @classmethod
    def virtual(cls, name: str, is_dir: bool = False, size: int = 0,
                mtime: float = 0.0, path: str = "") -> FileEntry:
        entry = cls.__new__(cls)
        entry.name = name
        entry.path = path or name
        entry.is_dir = is_dir
        entry.is_link = False
        entry.is_hidden = name.startswith(".")
        entry.size = size
        entry.mtime = mtime
        entry.mode = 0
        entry.owner = ""
        entry.rel_dir = ""
        entry._pinyin = None
        entry._pinyin_full = None
        return entry
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py -v`
Expected: PASS (new tests and existing `test_parent_directory_entry_exists`).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_fs_model.py
git commit -m "feat(fs_model): add rel_dir slot + root kwarg to FileEntry"
```

---

## Task 3: Path column - `COLUMNS`, `_col_names`, `_cell_text`, `_sort_entries`, `column_manager` doc

**Files:**
- Modify: `src/atbcmder/core/fs_model.py:31-56` (COLUMNS + `_col_names`)
- Modify: `src/atbcmder/core/fs_model.py:1060-1096` (`_sort_entries`, `_cell_text`)
- Modify: `src/atbcmder/core/column_manager.py:22` (doc comment only)
- Test: `tests/test_fs_model.py` (append)

**Interfaces:**
- Produces: `COLUMNS["path"] = (6, "Path")`; `COL_IDX["path"] == 6`; `NUM_COLS == 7`; `_cell_text(entry, 6)` returns `entry.rel_dir`; sort by column 6 keys on `(prefix, rel_dir, name)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_fs_model.py  (append)
def test_path_column_metadata():
    from atbcmder.core.fs_model import COLUMNS, COL_IDX, NUM_COLS, _col_names
    assert COLUMNS["path"] == (6, "Path")
    assert COL_IDX["path"] == 6
    assert NUM_COLS == 7
    assert "Path" in _col_names()

def test_cell_text_path_returns_rel_dir(tmp_path):
    from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
    from PySide6.QtCore import Qt
    sub = tmp_path / "src" / "core"
    sub.mkdir(parents=True)
    f = sub / "x.py"
    f.write_text("")
    fe = FileEntry(filepath=str(f), root=str(tmp_path))
    model = FileSystemModel()
    model._entries = [fe]
    idx = model.index(0, COL_IDX["path"])
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == os.path.join("src", "core")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py::test_path_column_metadata tests/test_fs_model.py::test_cell_text_path_returns_rel_dir -v`
Expected: FAIL with `KeyError: 'path'` / wrong column count.

- [ ] **Step 3: Add the column**

At `fs_model.py:31-38`, append the `path` entry:
```python
COLUMNS = {
    "name":        (0, "Name"),
    "ext":         (1, "Ext"),
    "size":        (2, "Size"),
    "modified":    (3, "Modified"),
    "permissions": (4, "Permissions"),
    "owner":       (5, "Owner"),
    "path":        (6, "Path"),
}
```

At `fs_model.py:44-56`, extend `_col_names`:
```python
    return [
        tr("Name"),
        tr("Ext"),
        tr("Size"),
        tr("Modified"),
        tr("Permissions"),
        tr("Owner"),
        tr("Path"),
    ]
```

In `column_manager.py:22`, update the doc comment so consumers know `path` is valid:
```python
    column_type: str          # "name", "size", "modified", "ext", "owner", "attr", "path", "custom"
```

- [ ] **Step 4: Update `_cell_text` and `_sort_entries`**

At `fs_model.py:1083-1096`, extend `_cell_text`:
```python
    def _cell_text(self, entry: FileEntry, col: int) -> str:
        if col == COL_IDX.get("name", 0):
            return entry.name
        if col == COL_IDX.get("ext", 1):
            return entry.ext
        if col == COL_IDX.get("size", 2):
            return entry.size_str
        if col == COL_IDX.get("modified", 3):
            return entry.mtime_str
        if col == COL_IDX.get("permissions", 4):
            return entry.perm_str
        if col == COL_IDX.get("owner", 5):
            return entry.owner
        if col == COL_IDX.get("path", 6):
            return entry.rel_dir
        return ""
```

At `fs_model.py:1064-1079`, add a `path` branch to the sort key function:
```python
            elif col == COL_IDX.get("path", 6):
                return (prefix, e.rel_dir, e.name.lower())
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/atbcmder/core/fs_model.py src/atbcmder/core/column_manager.py tests/test_fs_model.py
git commit -m "feat(fs_model): add Path column with rel_dir data"
```

---

## Task 4: Hide Path column by default; show it in flat view

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py:38-86` (`FileTableView.__init__`)
- Modify: `src/atbcmder/ui/file_panel.py:474-475` (`FilePanelTab.set_flat_view`)
- Test: `tests/test_file_panel.py` (append)

**Interfaces:**
- Produces: `FileTableView` hides column index 6 at construction. `FilePanelTab.set_flat_view(enabled)` calls `table_view.setColumnHidden(COL_IDX["path"], not enabled)`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_file_panel.py  (append)
def test_path_column_hidden_by_default_shown_in_flat(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanelTab
    from atbcmder.core.fs_model import COL_IDX
    tab = FilePanelTab(str(tmp_path))
    qtbot.addWidget(tab)
    try:
        col = COL_IDX["path"]
        assert tab.table_view.isColumnHidden(col) is True
        tab.set_flat_view(True)
        assert tab.table_view.isColumnHidden(col) is False
        tab.set_flat_view(False)
        assert tab.table_view.isColumnHidden(col) is True
    finally:
        tab.model.shutdown()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py::test_path_column_hidden_by_default_shown_in_flat -v`
Expected: FAIL - column 6 not hidden yet.

- [ ] **Step 3: Hide the column at construction**

In `FileTableView.__init__`, after the existing `setColumnWidth(5, 100)` line (fs_model.py:64 inside file_panel.py), add:
```python
        # Hide the Path column by default; only shown in flat view.
        from ..core.fs_model import COL_IDX as _COL_IDX
        if "path" in _COL_IDX:
            self.setColumnHidden(_COL_IDX["path"], True)
```

- [ ] **Step 4: Toggle visibility from `set_flat_view`**

Replace `FilePanelTab.set_flat_view` at `file_panel.py:474-475`:
```python
    def set_flat_view(self, enabled: bool) -> None:
        from ..core.fs_model import COL_IDX
        self.model.set_flat_view(enabled)
        path_col = COL_IDX.get("path")
        if path_col is not None:
            self.table_view.setColumnHidden(path_col, not enabled)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/atbcmder/ui/file_panel.py tests/test_file_panel.py
git commit -m "feat(file_panel): hide Path column by default, show in flat view"
```

---

## Task 5: `DirectoryLoader` - streaming scandir recursion + excludes + batch/progress

**Files:**
- Modify: `src/atbcmder/core/fs_model.py:174-248` (`DirectoryLoader`)
- Test: `tests/test_fs_model.py` (append)

**Interfaces:**
- Produces: `DirectoryLoader(path, show_hidden, flat_view=False, excludes=None, batch_size=400)`; new signals `batch = Signal(list, str)` and `progress = Signal(int, int, str)`; flat branch uses recursive `os.scandir`, prunes `excludes`, emits batches every `batch_size` files and progress every 25 dirs, no hard cap. Non-flat branch unchanged.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_fs_model.py  (append)
def _make_tree(tmp_path, n_files=1200):
    sub = tmp_path / "deep" / "nest"
    sub.mkdir(parents=True)
    for i in range(n_files):
        (sub / f"f{i:04d}.txt").write_text("")
    # node_modules must be excluded by default excludes
    nm = tmp_path / "node_modules"
    nm.mkdir()
    (nm / "excluded.js").write_text("")

def test_flat_loader_excludes_node_modules(qtbot, tmp_path):
    from atbcmder.core.fs_model import DirectoryLoader
    _make_tree(tmp_path)
    loader = DirectoryLoader(str(tmp_path), show_hidden=True, flat_view=True)
    received = []
    loader.loaded.connect(lambda entries, p: received.extend(entries))
    loader.start()
    qtbot.waitUntil(lambda: not loader.isRunning(), timeout=10000)
    paths = {e.path for e in received}
    assert not any("node_modules" in p for p in paths)
    loader.wait()

def test_flat_loader_emits_batch(qtbot, tmp_path):
    from atbcmder.core.fs_model import DirectoryLoader
    from atbcmder.core.config import _DEFAULTS
    _make_tree(tmp_path)
    loader = DirectoryLoader(str(tmp_path), show_hidden=True, flat_view=True,
                             batch_size=_DEFAULTS["flat_view"]["batch_size"])
    batches = []
    loader.batch.connect(lambda entries, p: batches.append(len(entries)))
    loader.start()
    qtbot.waitUntil(lambda: not loader.isRunning(), timeout=15000)
    assert len(batches) >= 1
    loader.wait()

def test_flat_loader_progress_emits(qtbot, tmp_path):
    from atbcmder.core.fs_model import DirectoryLoader
    _make_tree(tmp_path, n_files=10)
    loader = DirectoryLoader(str(tmp_path), show_hidden=True, flat_view=True)
    progs = []
    loader.progress.connect(lambda d, f, cur: progs.append((d, f)))
    loader.start()
    qtbot.waitUntil(lambda: not loader.isRunning(), timeout=10000)
    assert len(progs) >= 1
    loader.wait()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py::test_flat_loader_excludes_node_modules tests/test_fs_model.py::test_flat_loader_emits_batch tests/test_fs_model.py::test_flat_loader_progress_emits -v`
Expected: FAIL - no `batch`/`progress` signals, `excludes` kwarg unsupported.

- [ ] **Step 3: Rewrite `DirectoryLoader`**

Replace `fs_model.py:174-248`:
```python
class DirectoryLoader(QThread):
    """Background thread for loading directory contents.

    In flat view, recursively scans all subdirectories and yields a flat
    list of files. Emits ``batch`` signals during the scan for live UI
    fill and ``progress`` for status-bar updates. Honors ``excludes`` to
    prune heavy directories.
    """

    loaded  = Signal(list, str)   # final entries, path
    error   = Signal(str, str)    # message, path
    batch   = Signal(list, str)   # partial FileEntry list, path  (streaming)
    progress = Signal(int, int, str)  # scanned_dirs, found_files, current_dir

    _DEFAULT_EXCLUDES = frozenset({
        ".git", "node_modules", "__pycache__", ".venv", "venv",
        ".tox", ".mypy_cache", ".pytest_cache",
        "build", "dist", ".next", "target",
    })

    def __init__(self, path: str, show_hidden: bool, flat_view: bool = False,
                 excludes: set[str] | None = None, batch_size: int = 400) -> None:
        super().__init__()
        self._path = path
        self._show_hidden = show_hidden
        self._flat_view = flat_view
        self._excludes = excludes if excludes is not None else set(self._DEFAULT_EXCLUDES)
        self._batch_size = batch_size
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        if self._path.startswith("vfs://"):
            self._load_vfs()
            return
        if self._path.startswith("smb://"):
            entries = self._load_network_vfs()
            self.loaded.emit(entries, self._path)
            return
        entries: list[FileEntry] = []
        try:
            if self._flat_view:
                self._scan_flat(self._path, entries)
            else:
                for entry in os.scandir(self._path):
                    if self._cancelled:
                        return
                    fe = FileEntry(entry)
                    if not self._show_hidden and fe.is_hidden:
                        continue
                    entries.append(fe)
        except PermissionError as e:
            self.error.emit(str(e), self._path)
            return
        except OSError as e:
            self.error.emit(str(e), self._path)
            return

        entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))

        if not self._flat_view:
            parent = os.path.dirname(self._path)
            if parent != self._path:
                try:
                    fe = FileEntry(filepath=parent, display_name="..")
                    entries.insert(0, fe)
                except Exception:
                    pass

        self.loaded.emit(entries, self._path)

    # ------------------------------------------------------------------
    # Flat (branch) view: recursive os.scandir with streaming + exclusions
    # ------------------------------------------------------------------

    def _scan_flat(self, root: str, sink: list[FileEntry]) -> None:
        """Recursively walk *root* collecting files into *sink*.

        Emits ``batch`` every ``_batch_size`` files and ``progress`` every
        ``_PROGRESS_EVERY`` directories. Prunes excluded / hidden dirs.
        Cancels mid-traversal if ``cancel()`` was called.
        """
        _PROGRESS_EVERY = 25
        buffer: list[FileEntry] = []
        nfiles = 0
        ndirs = 0
        # Stack of (dirpath, iterator). Iterative to avoid Python recursion
        # limits on very deep trees. Resuming an os.scandir iterator after
        # a child is pushed/resumed is safe: the iterator object pauses in
        # place and the for-loop resumes from the current position.
        stack: list[tuple[str, object]] = [(root, os.scandir(root))]
        while stack:
            if self._cancelled:
                return
            dirpath, it = stack[-1]
            for entry in it:
                if self._cancelled:
                    return
                name = entry.name
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if name in self._excludes:
                            continue
                        if not self._show_hidden and name.startswith("."):
                            continue
                        ndirs += 1
                        if ndirs % _PROGRESS_EVERY == 0:
                            self.progress.emit(ndirs, nfiles, dirpath)
                        stack.append((entry.path, os.scandir(entry.path)))
                        break  # descend into the child on the next while iteration
                    else:
                        if not self._show_hidden and name.startswith("."):
                            continue
                        fe = FileEntry(entry=entry, root=root)
                        buffer.append(fe)
                        nfiles += 1
                        if len(buffer) >= self._batch_size:
                            self.batch.emit(list(buffer), self._path)
                            sink.extend(buffer)
                            buffer.clear()
                except OSError:
                    # symlink broken / permission denied on a single entry - skip
                    continue
            else:
                # iterator exhausted: pop this directory
                stack.pop()
                if ndirs % _PROGRESS_EVERY == 0:
                    self.progress.emit(ndirs, nfiles, dirpath)
                continue
            # If we broke out of the for-loop, continue the while-loop to descend
            continue
        if self._cancelled:
            return
        if buffer:
            self.batch.emit(list(buffer), self._path)
            sink.extend(buffer)
        self.progress.emit(ndirs, nfiles, root)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_fs_model.py
git commit -m "feat(fs_model): streaming scandir flat loader with excludes + batch/progress"
```

---

## Task 6: `FileSystemModel` wiring - batch/progress handlers, excludes, soft cap

**Files:**
- Modify: `src/atbcmder/core/fs_model.py:408-439` (`__init__` adds state)
- Modify: `src/atbcmder/core/fs_model.py:445-460` (`shutdown` disconnects new signals)
- Modify: `src/atbcmder/core/fs_model.py:849-883` (`_load_directory`)
- Add: `_on_batch`, `_on_progress`, just before `_on_loaded` (around fs_model.py:894)
- Modify: `src/atbcmder/core/fs_model.py:894-907` (`_on_loaded` resets pending)
- Test: `tests/test_fs_model.py` (append)

**Interfaces:**
- Produces: model requests `excludes` from config + passes to `DirectoryLoader`; `_on_batch(entries, path, token)` appends via `beginInsertRows`/`endInsertRows` (when `_is_navigation`); `_on_progress` updates `status_changed`; soft cap from `Config().get("flat_view", "soft_cap")` truncates with a warning to `status_changed`; `_on_loaded` discards `_pending_entries` and uses the authoritative `entries` list.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_fs_model.py  (append)
def test_flat_model_streams_batches(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.core.config import _DEFAULTS
    _make_tree(tmp_path, n_files=max(_DEFAULTS["flat_view"]["batch_size"] * 3, 1500))
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)
    model.set_flat_view(True)
    qtbot.waitUntil(lambda: not model._loader.isRunning(), timeout=15000)
    rels = [os.path.relpath(e.path, str(tmp_path)) for e in model.entries]
    assert any("deep" in r for r in rels)
    assert not any("node_modules" in r for r in rels)
    model.shutdown()

def test_flat_model_soft_cap(qtbot, tmp_path, monkeypatch):
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.core.config import _DEFAULTS
    monkeypatch.setitem(_DEFAULTS["flat_view"], "soft_cap", 50)
    _make_tree(tmp_path, n_files=60)
    model = FileSystemModel()
    model.set_flat_view(True)
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model._loader.isRunning() or model._flat_capped, timeout=8000)
    # cap means at most 50 entries streamed before we stop appending
    assert len(model.entries) <= 50
    model.shutdown()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py::test_flat_model_streams_batches tests/test_fs_model.py::test_flat_model_soft_cap -v`
Expected: FAIL.

- [ ] **Step 3: Add state + handlers to `FileSystemModel`**

In `__init__` (after `self._flat_view = False` at fs_model.py:419), add:
```python
        self._pending_entries: list[FileEntry] = []
        self._flat_capped = False
        self._flat_soft_cap: int = 0
```

Replace `_load_directory` (fs_model.py:849-883):
```python
    def _load_directory(self) -> None:
        if self._loader and self._loader.isRunning():
            self._loader.loaded.disconnect()
            try:
                self._loader.batch.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.progress.disconnect()
            except (TypeError, RuntimeError):
                pass
            self._loader.cancel()
            old_loader = self._loader
            self._orphaned_loaders.append(old_loader)
            old_loader.finished.connect(lambda l=old_loader: self._cleanup_orphaned_loader(l))

        self._loader_token += 1
        token = self._loader_token

        dirs = self._watcher.directories()
        if dirs:
            self._watcher.removePaths(dirs)

        excludes_cfg = self._cfg.get("flat_view", "exclude_dirs", default=[])
        excludes = set(DirectoryLoader._DEFAULT_EXCLUDES) | set(excludes_cfg or [])
        batch_size = self._cfg.get("flat_view", "batch_size", default=400)
        self._flat_soft_cap = self._cfg.get("flat_view", "soft_cap", default=50000)
        self._pending_entries = []
        self._flat_capped = False

        loader = DirectoryLoader(self._path, self.show_hidden, self._flat_view,
                                 excludes=excludes, batch_size=batch_size)
        weak_self = weakref.ref(self)
        def _on_loaded_weakref(entries, path, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_loaded(entries, path, t)
        def _on_batch_weakref(entries, path, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_batch(entries, path, t)
        def _on_progress_weakref(nd, nf, cur, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_progress(nd, nf, cur)
        def _on_error_weakref(msg, path):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_load_error(msg, path)
        loader.loaded.connect(_on_loaded_weakref)
        loader.batch.connect(_on_batch_weakref)
        loader.progress.connect(_on_progress_weakref)
        loader.error.connect(_on_error_weakref)
        self._loader = loader
        loader.start()
```

Add the new handlers (place them just before `_on_loaded`, around fs_model.py:894):
```python
    def _on_batch(self, entries: list[FileEntry], path: str, token: int) -> None:
        if token != self._loader_token or path != self._path:
            return
        if self._flat_capped:
            return
        cap = self._flat_soft_cap
        if cap and len(self._pending_entries) + len(entries) > cap:
            entries = entries[: max(0, cap - len(self._pending_entries))]
            self._pending_entries.extend(entries)
            self._flat_capped = True
            from .i18n import tr
            self.status_changed.emit(
                tr("Flat view truncated at %d files - narrow scope or raise soft_cap in settings")
                % cap
            )
            if self._loader:
                self._loader.cancel()
            return
        self._pending_entries.extend(entries)
        if not self._is_navigation:
            return
        # Stream into the live view now
        if entries:
            start = len(self._entries)
            self.beginInsertRows(QModelIndex(), start, start + len(entries) - 1)
            self._all_entries = list(self._all_entries) + entries
            self._apply_filter(emit_reset=False)
            self._sort_entries()
            self.endInsertRows()

    def _on_progress(self, ndirs: int, nfiles: int, current: str) -> None:
        from .i18n import tr
        self.status_changed.emit(
            tr("Scanning... %d dirs, %d files") % (ndirs, nfiles)
        )
```

In `_on_loaded` (around fs_model.py:894-951), reset pending and discard it (entries from loaded are authoritative):
```python
    def _on_loaded(self, entries: list[FileEntry], path: str, token: int = -1) -> None:
        if token != self._loader_token:
            return
        if path != self._path:
            return
        # pending batches were progressive preview; loaded is authoritative
        self._pending_entries = []
        if not self._is_navigation:
            self._apply_watcher_refresh(entries)
            return
        # --- rest unchanged (existing navigation reset path) ---
        active_name = None
        if 0 <= self._active_row < len(self._entries):
            active_name = self._entries[self._active_row].name

        selected_names = {self._entries[r].name for r in self._selected if 0 <= r < len(self._entries)}

        hist_sel = self._nav_history.get_selection(path)
        selected_names |= hist_sel
        hist_cursor = self._nav_history.get_cursor(path)
        if hist_cursor:
            active_name = hist_cursor

        self.beginResetModel()
        self._all_entries = entries
        self._apply_filter(emit_reset=False)
        self._sort_entries()

        self._selected.clear()
        new_active_row = -1
        for i, entry in enumerate(self._entries):
            if entry.name in selected_names:
                self._selected.add(i)
            if entry.name == active_name:
                new_active_row = i

        self.endResetModel()

        if new_active_row >= 0:
            self._active_row = new_active_row
            self.cursor_restored.emit(new_active_row)
        else:
            self._active_row = 0 if len(self._entries) > 0 else -1
            if self._active_row >= 0:
                self.cursor_restored.emit(self._active_row)
        self.path_changed.emit(self._path)
        self._emit_selection_changed()
        if os.path.isdir(self._path):
            self._watcher.addPath(self._path)
        from .i18n import tr
        self.status_changed.emit(
            tr("%d items in %s") % (len(self._entries), os.path.basename(self._path) or self._path)
        )
```

Also: in `shutdown()` (fs_model.py:445-460), disconnect the new signals too. After the existing `self._loader.loaded.disconnect()` line, add (guarded):
```python
            for sig_name in ("batch", "progress"):
                try:
                    getattr(self._loader, sig_name).disconnect()
                except (TypeError, RuntimeError):
                    pass
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_fs_model.py
git commit -m "feat(fs_model): wire batch/progress, soft cap, excludes from config"
```

---

## Task 7: Esc and Backspace exit flat view in `FileTableView`

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py:197-280` (`FileTableView.keyPressEvent`)
- Test: `tests/test_file_panel.py` (append)

**Interfaces:**
- Produces: when `model._flat_view` is True and key is `Escape` or `Backspace`, call `model.set_flat_view(False)` and uncheck the menu action. Backspace keeps navigate-parent only when *not* in flat view.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_file_panel.py  (append)
def test_backspace_exits_flat_view(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanelTab
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    tab = FilePanelTab(str(tmp_path))
    qtbot.addWidget(tab)
    try:
        tab.set_flat_view(True)
        qtbot.wait(200)
        view = tab.table_view
        view.setFocus()
        before = tab.model._flat_view
        assert before is True
        # simulate Backspace
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
        view.keyPressEvent(ev)
        assert tab.model._flat_view is False
    finally:
        tab.model.shutdown()

def test_backspace_navigates_parent_when_not_flat(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanelTab
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    sub = tmp_path / "child"
    sub.mkdir()
    tab = FilePanelTab(str(sub))
    qtbot.addWidget(tab)
    try:
        qtbot.waitUntil(lambda: len(tab.model.entries) > 0, timeout=5000)
        view = tab.table_view
        view.setFocus()
        parent_before = tab.model.current_path
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
        view.keyPressEvent(ev)
        qtbot.wait(100)
        assert tab.model.current_path != parent_before  # navigated to parent
    finally:
        tab.model.shutdown()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py::test_backspace_exits_flat_view tests/test_file_panel.py::test_backspace_navigates_parent_when_not_flat -v`
Expected: FAIL on the first test.

- [ ] **Step 3: Add the early-return block**

In `FileTableView.keyPressEvent` (file_panel.py:197), right after the HotkeyManager dispatch and after `row = self.currentIndex().row()` (around lines 225-226), insert this block BEFORE any other key handling:
```python
        # Exit Branch/Flat View via Esc or Backspace - must run before the
        # backspace -> navigate_parent block below.
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_Backspace):
            m = self.model()
            from PySide6.QtCore import QSortFilterProxyModel
            src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
            if getattr(src, "_flat_view", False):
                src.set_flat_view(False)
                window = self.window()
                if hasattr(window, "_update_view_actions_state"):
                    window._update_view_actions_state()
                event.accept()
                return
```

Then REPLACE the existing Backspace block (file_panel.py:249-253):
```python
        if event.key() == Qt.Key.Key_Backspace:
            if hasattr(self.model(), 'navigate_parent'):
                self.model().navigate_parent()
            event.accept()
            return
```
with:
```python
        if event.key() == Qt.Key.Key_Backspace:
            m = self.model()
            if hasattr(m, 'navigate_parent'):
                m.navigate_parent()
            event.accept()
            return
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/file_panel.py tests/test_file_panel.py
git commit -m "feat(file_panel): Esc/Backspace exits Branch View, Backspace navigates parent otherwise"
```

---

## Task 8: End-to-end smoke - flat view operations use absolute path

**Files:**
- Test only: `tests/test_fs_model.py` (append)

**Interfaces:**
- Verifies: `FileEntry.path` is the absolute path in flat view -> drag/drop, `selected_entries()`, future F5/F8 consumers all transparent.

- [ ] **Step 1: Write the test**

```python
def test_flat_view_entries_have_absolute_path(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    _make_tree(tmp_path, n_files=20)
    model = FileSystemModel()
    model.set_flat_view(True)
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model._loader.isRunning(), timeout=10000)
    for e in model.entries:
        assert os.path.isabs(e.path)
        assert e.path.startswith(str(tmp_path))
    model.select_all()
    for e in model.selected_entries():
        assert os.path.isabs(e.path)
    model.shutdown()
```

- [ ] **Step 2: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fs_model.py::test_flat_view_entries_have_absolute_path -v`
Expected: PASS.

- [ ] **Step 3: Run the full test suite to ensure no regression**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -v`
Expected: all tests pass (the AGENTS.md-noted pre-existing `test_tab_panel_focus_navigation` failure remains; nothing new fails).

- [ ] **Step 4: Commit**

```bash
git add tests/test_fs_model.py
git commit -m "test(flat_view): e2e smoke - entries carry absolute path for F5/F8"
```

---

