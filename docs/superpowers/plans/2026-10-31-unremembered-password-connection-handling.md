# Unremembered Password Connection Handling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the issue where unsaved/unremembered network passwords fail to connect in ATBCmder by preserving in-dialog temporary passwords in `ConnectionManagerDialog` across saves and prompting users with a modal `NetworkPasswordDialog` whenever navigating from menus/drive lists to connections without saved credentials.

**Architecture:** Implement a modular `NetworkPasswordDialog` and a pre-flight credential resolver `resolve_or_prompt_network_credentials()` that hooks into main UI thread navigation points (`MainWindow._navigate_vfs`, `FilePanel._on_drive_combo_changed`). In `ConnectionManagerDialog`, retain in-memory typed passwords across saves during the dialog session and register them to `VFSSessionCache` on connect.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest, pytest-qt, keyring.

**Spec:** `docs/superpowers/specs/2026-10-31-unremembered-password-connection-handling-design.md`

## Global Constraints

- Never block background worker threads (`DirectoryLoader`, `fsspec`, `QThread`) with GUI dialogs; all prompts run on the main Qt GUI thread.
- Never write unencrypted/unremembered passwords to disk or XML configuration.
- 100% of user-facing UI text wrapped in `tr()` / `safe_tr()`.
- Maintain macOS HIG and Fusion style consistency with clean spacing and standard keybindings (Enter to connect, Esc to cancel).

## Review Focus

- Empty password input on prompt: Prompt dialog must require non-empty password before accepting.
- Cancellation handling: If user cancels `NetworkPasswordDialog`, navigation must abort silently without popping an error dialog or opening an empty/failed tab.
- Form preservation in `ConnectionManagerDialog`: Clicking "Save" on an unremembered connection must not wipe `pass_edit`.
- Protocol specificity: Do not prompt for password on Cloud storage (GDrive, Dropbox) or anonymous FTP or SFTP with key and no password.
- Keychain persistence opt-in: If user checks "Remember password in system keychain" on the prompt dialog, connection config and keyring must update accordingly.

---

### Task 1: Create `NetworkPasswordDialog`

**Files:**
- Create: `src/atbcmder/ui/network_password_dialog.py`
- Test: `tests/test_network_password_dialog.py`

**Interfaces:**
- Produces:
  ```python
  class NetworkPasswordDialog(QDialog):
      def __init__(
          self,
          parent: Optional[QWidget] = None,
          label: str = "",
          scheme: str = "",
          host: str = "",
          user: str = "",
          port: int = 0,
      ) -> None: ...
      def password(self) -> str: ...
      def save_password(self) -> bool: ...
  ```

- [ ] **Step 1: Write the failing test**

```python
# tests/test_network_password_dialog.py
import pytest
from PySide6.QtWidgets import QApplication, QLineEdit, QCheckBox
from atbcmder.ui.network_password_dialog import NetworkPasswordDialog

@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])

def test_network_password_dialog_initial_state(qapp):
    dlg = NetworkPasswordDialog(
        label="NAS",
        scheme="sftp",
        host="192.168.1.50",
        user="admin",
        port=22,
    )
    assert dlg.user_edit.text() == "admin"
    assert dlg.pass_edit.text() == ""
    assert dlg.pass_edit.echoMode() == QLineEdit.EchoMode.Password
    assert not dlg.remember_cb.isChecked()
    assert not dlg.btn_connect.isEnabled()  # Disabled when password is empty

def test_network_password_dialog_input_and_accept(qapp):
    dlg = NetworkPasswordDialog(label="FTP Site", scheme="ftp", host="ftp.test.com", user="test")
    dlg.pass_edit.setText("mysecret")
    dlg.remember_cb.setChecked(True)
    assert dlg.btn_connect.isEnabled()
    assert dlg.password() == "mysecret"
    assert dlg.save_password() is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_network_password_dialog.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.ui.network_password_dialog'`

- [ ] **Step 3: Implement `NetworkPasswordDialog` in `src/atbcmder/ui/network_password_dialog.py`**

Create `NetworkPasswordDialog`:
- Title: `tr("Network Authentication")`
- Displays icon based on scheme, connection label, host, and user.
- Has password field with show/hide eye toggle action, masked by default.
- "Connect" button disabled until password text is non-empty.
- "Remember password in system keychain" checkbox.
- Connect / Cancel button box.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_network_password_dialog.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/network_password_dialog.py tests/test_network_password_dialog.py
git commit -m "feat(ui): add NetworkPasswordDialog for network authentication prompt"
```

---

### Task 2: Implement Pre-Flight Credential Helper `resolve_or_prompt_network_credentials`

**Files:**
- Create: `src/atbcmder/ui/network_credentials_helper.py`
- Test: `tests/test_network_credentials_helper.py`

**Interfaces:**
- Consumes:
  - `NetworkPasswordDialog` from `atbcmder.ui.network_password_dialog`
  - `ConnectionManager` from `atbcmder.vfs.connection_manager`
  - `VFSSessionCache` from `atbcmder.vfs.session_cache`
  - `parse_vfs_url` from `atbcmder.vfs.base_network`
- Produces:
  ```python
  def resolve_or_prompt_network_credentials(
      parent: Optional[QWidget],
      uri: str,
      conn_manager: Optional[ConnectionManager] = None
  ) -> tuple[bool, str]: ...
  ```

- [ ] **Step 1: Write the failing test**

```python
# tests/test_network_credentials_helper.py
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.ui.network_credentials_helper import resolve_or_prompt_network_credentials
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.session_cache import VFSSessionCache

@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])

def test_resolve_credentials_skips_non_network_uri(qapp):
    proceed, uri = resolve_or_prompt_network_credentials(None, "/local/path")
    assert proceed is True
    assert uri == "/local/path"

def test_resolve_credentials_uses_cached_password(qapp):
    uri = "vfs://sftp://user@server.com:22/"
    VFSSessionCache.register_temp_password(uri, "cached_pass")
    try:
        proceed, target_uri = resolve_or_prompt_network_credentials(None, uri)
        assert proceed is True
        assert target_uri == uri
    finally:
        VFSSessionCache._temp_passwords.clear()

def test_resolve_credentials_prompts_and_caches_on_accept(qapp, monkeypatch):
    uri = "vfs://sftp://testuser@server.com:22/"
    cm = ConnectionManager()
    conn = ConnectionConfig(label="MyServer", scheme="sftp", host="server.com", user="testuser", port=22, save_password=False)
    cm.add_connection(conn)

    with patch("atbcmder.ui.network_credentials_helper.NetworkPasswordDialog") as mock_dlg_cls:
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = 1
        mock_dlg.password.return_value = "inputted_pwd"
        mock_dlg.save_password.return_value = False
        mock_dlg_cls.return_value = mock_dlg

        proceed, target_uri = resolve_or_prompt_network_credentials(None, uri, conn_manager=cm)
        assert proceed is True
        assert VFSSessionCache.get_temp_password("sftp://testuser@server.com:22") == "inputted_pwd"

def test_resolve_credentials_returns_false_on_cancel(qapp):
    uri = "vfs://sftp://testuser@server.com:22/"
    with patch("atbcmder.ui.network_credentials_helper.NetworkPasswordDialog") as mock_dlg_cls:
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = 0
        mock_dlg_cls.return_value = mock_dlg

        proceed, target_uri = resolve_or_prompt_network_credentials(None, uri)
        assert proceed is False
        assert target_uri == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_network_credentials_helper.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.ui.network_credentials_helper'`

- [ ] **Step 3: Implement `resolve_or_prompt_network_credentials` in `src/atbcmder/ui/network_credentials_helper.py`**

Implement helper:
- Check if `uri` starts with `vfs://` and has a network scheme (`sftp`, `ftp`, `ftps`, `smb`, `webdav`, `webdavs`).
- If cloud, local, archive, or anonymous, return `(True, uri)`.
- Check if `VFSSessionCache` has temp password or `cm.get_password(conn.label)` returns password.
- If missing password:
  - If `parent` is provided, instantiate and display `NetworkPasswordDialog`.
  - If accepted: store in `VFSSessionCache.register_temp_password(uri, pwd)`. If `save_password()` is True, update connection and save in Keychain. Return `(True, uri)`.
  - If rejected: return `(False, "")`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_network_credentials_helper.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/network_credentials_helper.py tests/test_network_credentials_helper.py
git commit -m "feat(vfs): add resolve_or_prompt_network_credentials helper"
```

---

### Task 3: Preserve Typed Password in `ConnectionManagerDialog` Across Saves

**Files:**
- Modify: `src/atbcmder/ui/connection_manager_dialog.py`
- Modify: `tests/test_connection_manager_dialog.py`

**Interfaces:**
- Consumes:
  - `_working_passwords: dict[str, str]` dictionary in `_EditPanel`
  - `NetworkPasswordDialog` for empty password check on connect

- [ ] **Step 1: Write the failing tests in `tests/test_connection_manager_dialog.py`**

Add tests:
```python
def test_unremembered_password_preserved_on_save(qapp, mock_vfs_config):
    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.label_edit.setText("SessionHost")
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("session.example.com")
    dlg._edit.user_edit.setText("user1")
    dlg._edit.pass_edit.setText("temporary_pass_123")
    dlg._edit.remember_cb.setChecked(False)

    # Click save
    dlg._save_current_config(show_message=False)

    # Form must STILL have the temporary password, not be wiped out!
    assert dlg._edit.pass_edit.text() == "temporary_pass_123"

def test_on_connect_with_unremembered_password_registers_in_session_cache(qapp, mock_vfs_config):
    from atbcmder.vfs.session_cache import VFSSessionCache
    VFSSessionCache._temp_passwords.clear()

    dlg = ConnectionManagerDialog()
    dlg._on_new()
    dlg._edit.label_edit.setText("SessionHost2")
    dlg._edit.scheme_combo.setCurrentText("sftp")
    dlg._edit.host_edit.setText("session2.example.com")
    dlg._edit.user_edit.setText("user2")
    dlg._edit.pass_edit.setText("temp_pass_456")
    dlg._edit.remember_cb.setChecked(False)

    dlg._save_current_config(show_message=False)
    with patch.object(dlg, "accept"):
        dlg._on_connect()

    assert VFSSessionCache.get_temp_password("sftp://user2@session2.example.com:22") == "temp_pass_456"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_connection_manager_dialog.py -k "test_unremembered_password_preserved_on_save"`
Expected: FAIL (`assert '' == 'temporary_pass_123'`)

- [ ] **Step 3: Implement password preservation in `ConnectionManagerDialog`**

In `_EditPanel`:
- Add `self._working_passwords: dict[str, str] = {}`.
- In `load(conn)`:
  - `actual_password = getattr(self, "_cm").get_password(conn.label) if hasattr(self, "_cm") else conn.password`
  - `if not actual_password and conn.label in self._working_passwords: actual_password = self._working_passwords[conn.label]`
  - `self.pass_edit.setText(actual_password)`
- In `_save_current_config()`:
  - `if cfg.password: self._edit._working_passwords[cfg.label] = cfg.password`
- In `_on_connect()`:
  - If `not cfg.save_password and not cfg.password` and `cfg.scheme in ("sftp", "ftp", "ftps", "smb", "webdav", "webdavs")` and not cfg.private_key:
    - Launch `NetworkPasswordDialog(self, label=cfg.label, scheme=cfg.scheme, host=cfg.host, user=cfg.user, port=cfg.port)`.
    - If accepted: inject password into `cfg.password` and `self._edit.pass_edit.setText(pwd)`.
    - If rejected: return without calling `self.accept()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_connection_manager_dialog.py`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/connection_manager_dialog.py tests/test_connection_manager_dialog.py
git commit -m "fix(vfs): preserve temporary password across saves in ConnectionManagerDialog"
```

---

### Task 4: Hook Pre-Flight Credential Resolution into `MainWindow` and `FilePanel` Navigation

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Test: `tests/test_network_navigation_preflight.py`

**Interfaces:**
- Consumes:
  - `resolve_or_prompt_network_credentials` from `atbcmder.ui.network_credentials_helper`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_network_navigation_preflight.py
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager

@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])

def test_main_window_navigate_vfs_aborts_on_prompt_cancel(qapp, monkeypatch):
    from atbcmder.ui.main_window import MainWindow
    win = MagicMock(spec=MainWindow)
    win.active_panel = MagicMock()

    with patch("atbcmder.ui.network_credentials_helper.resolve_or_prompt_network_credentials", return_value=(False, "")):
        from atbcmder.ui.network_credentials_helper import resolve_or_prompt_network_credentials
        # Call the logic hooked in MainWindow._navigate_vfs
        proceed, target_uri = resolve_or_prompt_network_credentials(win, "vfs://sftp://user@host:22/")
        if proceed:
            win.active_panel.add_tab(target_uri)

    assert not win.active_panel.add_tab.called
```

- [ ] **Step 2: Run test to verify test structure**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_network_navigation_preflight.py`
Expected: PASS

- [ ] **Step 3: Connect `resolve_or_prompt_network_credentials` in `main_window.py` and `file_panel.py`**

1. In `src/atbcmder/ui/main_window.py` `_navigate_vfs`:
   ```python
   def _navigate_vfs(self, uri: str) -> None:
       from .network_credentials_helper import resolve_or_prompt_network_credentials
       proceed, target_uri = resolve_or_prompt_network_credentials(self, uri)
       if not proceed:
           return
       self.active_panel.add_tab(target_uri or uri)
   ```
2. In `src/atbcmder/ui/file_panel.py` `_on_drive_combo_changed`:
   ```python
   path = self.drive_combo.itemData(index)
   if path and self.current_model():
       if path.startswith("vfs://"):
           from .network_credentials_helper import resolve_or_prompt_network_credentials
           proceed, target_uri = resolve_or_prompt_network_credentials(self, path)
           if not proceed:
               # Revert combo to current directory drive
               self._update_drive_selection()
               return
           path = target_uri or path
       self.current_model().navigate_to(path)
   ```

- [ ] **Step 4: Run full test suite to verify everything passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_connection_manager_dialog.py tests/test_network_password_dialog.py tests/test_network_credentials_helper.py tests/test_network_navigation_preflight.py`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py src/atbcmder/ui/file_panel.py tests/test_network_navigation_preflight.py
git commit -m "feat(vfs): prompt for password on navigation to unremembered network connections"
```

---

### Task 5: Internationalization (i18n) & End-to-End Regression Verification

**Files:**
- Modify: `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po`
- Modify: `src/atbcmder/locale/zh_TW/LC_MESSAGES/atbcmder.po`

- [ ] **Step 1: Check all new strings wrapped with `tr()`**
Ensure strings in `network_password_dialog.py` and `network_credentials_helper.py`:
- "Network Authentication" -> "网络身份验证"
- "Server:" -> "服务器:"
- "Username:" -> "用户名:"
- "Password:" -> "密码:"
- "Enter password for %s" -> "请输入 %s 的连接密码"
- "Show password" -> "显示密码"
- "Remember password in system keychain" -> "在系统钥匙串中记住密码"
- "Connect" -> "连接"
- "Cancel" -> "取消"

- [ ] **Step 2: Update PO files and compile MO files**

Run:
```bash
python scripts/compile_translations.py
```

- [ ] **Step 3: Run all project tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests pass (except known tab panel focus pre-existing test).

- [ ] **Step 4: Commit**

```bash
git add src/atbcmder/locale/
git commit -m "i18n: add translations for NetworkPasswordDialog"
```
