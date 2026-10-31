# Design Document: Unremembered Password Connection Handling & Password Prompt Dialog

## 1. Intent and Why
When a user creates or configures a network connection (SFTP, FTP, FTPS, SMB, WebDAV) without checking "Remember password (stored in system keychain)", they expect two distinct behaviors:
1. **Within "Manage Connections" (`ConnectionManagerDialog`)**:
   - The password typed into the password field must remain valid in memory during the editing session.
   - Clicking "Save" must not wipe the typed password out of the input field.
   - Clicking "Connect" must use the typed password to establish the connection for that session.
2. **Outside "Manage Connections" (from Menu, Drive list, or Panel)**:
   - When the user clicks or navigates to a saved connection whose password is not remembered in Keychain and is not already cached in the active session, ATBCmder must not fail silently with an empty password.
   - Instead, ATBCmder must pop up a clean, modal `NetworkPasswordDialog` prompting the user to enter their password before connecting.

## 2. Requirements & Scope
### 2.1 Goals
- **G1: In-Dialog State Preservation**: Preserve typed password in `ConnectionManagerDialog` during `_save_current_config()` so that clicking "Save" followed by "Connect" (or connecting directly) succeeds with the entered password.
- **G2: Standalone Password Prompt Dialog (`NetworkPasswordDialog`)**: Provide a native, HIG-compliant dialog showing the connection label, protocol, host, and username, prompting for the password with a show/hide toggle and an optional "Remember password in system keychain" checkbox.
- **G3: Pre-Flight Navigation Prompt**: Hook into `MainWindow._navigate_vfs()` and `FilePanel._on_drive_combo_changed()` so that navigating to any saved connection without stored credentials prompts the user.
- **G4: Session Cache Registration**: If the user provides the password, cache it in `VFSSessionCache` for the active session (and persist to Keychain only if the user explicitly checks "Remember password").
- **G5: Clean Cancellation**: If the user clicks "Cancel" on the password prompt, cancel navigation cleanly without opening a dead tab or showing an error alert.
- **G6: Complete i18n & Test Coverage**: Ensure all UI strings are localized with `tr()`, and add comprehensive unit tests.

### 2.2 Non-Goals
- Modifying Cloud OAuth flows (Google Drive, Dropbox) which use token-based browser authorization.
- Modifying SFTP private-key authentication when a key file is supplied and no password is required.

### 2.3 Anti-Goals
- Never block background worker threads (`DirectoryLoader`, `fsspec`) with GUI dialogs; all user interaction must take place on the Qt main GUI thread before background workers are spawned.
- Never write unencrypted/unremembered passwords to disk or XML files.

## 3. Approaches Considered & Decision
- **Approach A: Unified Pre-Flight Navigation Check + Dialog State Preservation (Chosen)**
  Perform credential checks on the main GUI thread prior to creating tabs or starting directory loaders. In `ConnectionManagerDialog`, preserve the live password in the form across saves.
  *Decision*: User approved Approach A.
- **Approach B: Worker Thread Blocking Queued Signal (Rejected)**
  Suspending worker threads to wait on GUI prompts is prone to deadlocks, timeouts, and does not integrate cleanly with third-party fsspec drivers.

## 4. Architecture & Detailed Design

### 4.1 `NetworkPasswordDialog` (`src/atbcmder/ui/network_password_dialog.py`)
A modal dialog inheriting from `QDialog`:
- **UI Elements**:
  - Header: Protocol icon + Connection label + description ("Enter password for user@host").
  - Form layout:
    - Username field (read-only or editable if user was blank).
    - Password field: `QLineEdit` with `EchoMode.Password`, clear button, and an eye toggle action to reveal/mask password.
    - Checkbox: `QCheckBox(tr("Remember password in system keychain"))` (unchecked by default).
  - Dialog Button Box: "Connect" (Default button, `AcceptRole`) and "Cancel" (`RejectRole`).
- **Methods**:
  - `password() -> str`
  - `save_password() -> bool`

### 4.2 Credential Pre-flight Resolver (`src/atbcmder/ui/network_credentials_helper.py`)
A helper function:
```python
def resolve_or_prompt_network_credentials(
    parent: QWidget,
    uri: str,
    conn_manager: Optional[ConnectionManager] = None
) -> tuple[bool, Optional[str]]:
    """
    Check if the URI belongs to a network VFS requiring credentials.
    If credentials are missing from Keychain and VFSSessionCache, prompt the user with NetworkPasswordDialog.
    Returns (proceed: bool, final_uri: Optional[str]).
    """
```
- Inspects `uri` via `parse_vfs_url(uri)`.
- If not a network URI or scheme is local/archive/cloud, returns `(True, uri)`.
- Looks up matching `ConnectionConfig` from `ConnectionManager`.
- Checks if password is already available in `VFSSessionCache` or Keychain.
- If missing, launches `NetworkPasswordDialog(parent, conn)`.
- If user clicks "Connect":
  - Stores password in `VFSSessionCache.register_temp_password(conn.uri, pwd)`.
  - If user checked "Remember password", updates connection via `cm.update_connection` and saves to Keychain.
  - Returns `(True, uri)`.
- If user clicks "Cancel":
  - Returns `(False, None)`.

### 4.3 `ConnectionManagerDialog` Fixes (`src/atbcmder/ui/connection_manager_dialog.py`)
1. **Preserve Typed Password in Form**:
   - In `_EditPanel`: maintain an in-memory `_working_passwords: dict[str, str]` keyed by connection label.
   - When `load(conn)` is called:
     - Check Keychain via `cm.get_password(conn.label)`.
     - If empty, check if `_working_passwords.get(conn.label)` has a typed password for the current dialog session.
     - Set `self.pass_edit.setText(...)` accordingly.
   - In `_save_current_config()`:
     - Record `self.pass_edit.text()` into `_working_passwords[cfg.label]`.
     - Calling `_populate_list()` will reload `load(conn)`, which now restores the typed password from `_working_passwords`.
2. **Prompt if Empty on Connect**:
   - In `_on_connect()`:
     - If `not cfg.save_password and not cfg.password` and scheme in ("sftp", "ftp", "ftps", "smb", "webdav", "webdavs") and not cfg.private_key:
       - Open `NetworkPasswordDialog(self, cfg)`.
       - If accepted, inject entered password into `cfg.password` and proceed.
       - If rejected, return without accepting.

### 4.4 Hooking Navigation Entry Points
1. `MainWindow._navigate_vfs(self, uri: str) -> None`:
   - Call `proceed, target_uri = resolve_or_prompt_network_credentials(self, uri)`.
   - If not `proceed`, simply return.
   - Otherwise, `self.active_panel.add_tab(target_uri or uri)`.
2. `FilePanel._on_drive_combo_changed(self, index: int) -> None`:
   - If `path.startswith("vfs://")` and is a network scheme:
     - Call `proceed, target_uri = resolve_or_prompt_network_credentials(self, path)`.
     - If not `proceed`, revert combo index to current directory drive and return.
     - Otherwise, `self.current_model().navigate_to(target_uri or path)`.

## 5. Testing Strategy
1. **`tests/test_connection_manager_dialog.py`**:
   - `test_unremembered_password_preserved_on_save`: Type password without "Remember", click Save, verify `pass_edit` is NOT cleared.
   - `test_on_connect_with_unremembered_password`: Verify temporary password is registered in `VFSSessionCache`.
   - `test_on_connect_prompts_when_password_empty`: Verify `NetworkPasswordDialog` is triggered when connecting an unremembered connection with blank password.
2. **`tests/test_network_password_dialog.py`**:
   - Verify UI components, echo mode toggle, accept/reject behavior.
3. **`tests/test_network_credentials_helper.py`**:
   - Test pre-flight resolution when password already cached.
   - Test prompt display on missing password and successful session cache registration.
   - Test user cancellation preventing navigation.
