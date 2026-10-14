# Issue #54: Auto-Save Connection Config on Connect Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Automatically persist new and updated connection configurations in `ConnectionManagerDialog` when the user clicks the "Connect" button before establishing the connection.

**Architecture:** Refactor `ConnectionManagerDialog` to extract `_save_current_config(self, show_message: bool = False) -> bool`, call it from both `_on_save` (with message) and `_on_connect` (without message), aborting connection navigation if validation or label conflict occurs. Add comprehensive unit tests in `tests/test_connection_manager_dialog.py`.

**Tech Stack:** Python 3.12+, PySide6, pytest

**Spec:** `docs/superpowers/specs/issue-54-auto-save-connection-config-on-connect-spec.md`

## Global Constraints
- Strictly maintain existing public signatures and behavior for `ConnectionManagerDialog`.
- Ensure all user-facing strings are wrapped with `tr(...)`.
- Non-intrusive save UX: "Connect" must not pop up a redundant modal "Saved" information box.
- All existing tests in the suite must pass without regressions.

---

### Task 1: Add Unit Tests in `tests/test_connection_manager_dialog.py`

**Files:**
- Create: `tests/test_connection_manager_dialog.py`

**Interfaces:**
- Consumes: `atbcmder.ui.connection_manager_dialog.ConnectionManagerDialog`, `atbcmder.vfs.connection_manager.ConnectionConfig`
- Produces: Test suite validating `_on_connect` auto-saves connections to `ConnectionManager`.

- [ ] **Step 1: Write the failing test cases**

```python
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication, QMessageBox
from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
from atbcmder.vfs.connection_manager import ConnectionConfig

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app

@pytest.fixture
def mock_vfs_config():
    with patch("atbcmder.vfs.connection_manager.VFSConfig") as mock_cfg_cls:
        mock_cfg = MagicMock()
        mock_cfg_cls.return_value = mock_cfg
        mock_cfg.get_connections.return_value = []
        yield mock_cfg

def test_on_connect_auto_saves_new_connection(qapp, mock_vfs_config):
    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.label_edit.setText("ProdServer")
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("prod.example.com")
    dlg._edit.port_edit.setText("2222")
    dlg._edit.user_edit.setText("deployer")
    dlg._edit.path_edit.setText("/var/www")

    with patch.object(dlg, "accept") as mock_accept:
        dlg._on_connect()
        assert mock_accept.called

    saved = dlg._cm.get_connection("ProdServer")
    assert saved is not None
    assert saved.host == "prod.example.com"
    assert saved.port == 2222
    assert saved.user == "deployer"
    assert saved.remote_path == "/var/www"
    assert dlg.connect_uri == saved.uri

def test_on_connect_auto_saves_updated_connection(qapp, mock_vfs_config):
    initial = ConnectionConfig(
        label="StagingServer",
        scheme="ftp",
        host="staging.example.com",
        port=21,
        user="test",
        remote_path="/"
    )
    dlg = ConnectionManagerDialog()
    dlg._cm.add_connection(initial)
    dlg._populate_list(select_label="StagingServer")

    dlg._edit.host_edit.setText("staging-v2.example.com")
    dlg._edit.path_edit.setText("/releases")

    with patch.object(dlg, "accept") as mock_accept:
        dlg._on_connect()
        assert mock_accept.called

    updated = dlg._cm.get_connection("StagingServer")
    assert updated is not None
    assert updated.host == "staging-v2.example.com"
    assert updated.remote_path == "/releases"

def test_on_connect_aborts_on_validation_failure(qapp, mock_vfs_config, monkeypatch):
    warn_boxes = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warn_boxes.append((title, text)))

    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("")  # Missing required host

    with patch.object(dlg, "accept") as mock_accept:
        dlg._on_connect()
        assert not mock_accept.called

    assert len(warn_boxes) == 1
    assert "Host is required" in warn_boxes[0][1]

def test_on_connect_aborts_on_duplicate_label(qapp, mock_vfs_config, monkeypatch):
    warn_boxes = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warn_boxes.append((title, text)))

    existing = ConnectionConfig(
        label="ExistingConn",
        scheme="sftp",
        host="host1.com",
        user="user1"
    )
    dlg = ConnectionManagerDialog()
    dlg._cm.add_connection(existing)

    dlg._on_new()
    dlg._edit.label_edit.setText("ExistingConn")
    dlg._edit.host_edit.setText("host2.com")

    with patch.object(dlg, "accept") as mock_accept:
        dlg._on_connect()
        assert not mock_accept.called

    assert len(warn_boxes) == 1
    assert "already exists" in warn_boxes[0][1]
```

- [ ] **Step 2: Run tests to verify failure**

Run: `PYTHONPATH=src pytest tests/test_connection_manager_dialog.py -v`
Expected: FAIL on `test_on_connect_auto_saves_new_connection` because `dlg._cm.get_connection("ProdServer")` is `None`.

---

### Task 2: Implement Auto-Save in `ConnectionManagerDialog`

**Files:**
- Modify: `src/atbcmder/ui/connection_manager_dialog.py:771-845`

**Interfaces:**
- Consumes: `_edit.build()`, `_validate_config()`, `_cm.add_connection()`, `_cm.update_connection()`
- Produces: `_save_current_config(self, show_message: bool = False) -> bool`, updated `_on_save`, updated `_on_connect`.

- [ ] **Step 1: Implement `_save_current_config` and update `_on_save` and `_on_connect`**

In `src/atbcmder/ui/connection_manager_dialog.py`:
Replace lines 771-845 with `_save_current_config(self, show_message: bool = False) -> bool`, delegate `_on_save` to `_save_current_config(show_message=True)`, and in `_on_connect` call `if not self._save_current_config(show_message=False): return`.

- [ ] **Step 2: Run tests to verify pass**

Run: `PYTHONPATH=src pytest tests/test_connection_manager_dialog.py -v`
Expected: PASS (4 passed)

- [ ] **Step 3: Run the full test suite**

Run: `PYTHONPATH=src pytest tests/`
Expected: All tests pass.

- [ ] **Step 4: Commit changes**

```bash
git add src/atbcmder/ui/connection_manager_dialog.py tests/test_connection_manager_dialog.py docs/superpowers/
git commit -m "fix(vfs): auto-save connection config on connect in ConnectionManagerDialog (fixes #54)"
```
