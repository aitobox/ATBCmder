# Cloud Storage VFS (Google Drive & Dropbox) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement native Google Drive and Dropbox virtual filesystem (VFS) drivers in ATBCmder, supporting desktop OAuth2 browser authorization, dual-panel browsing, and cross-filesystem streaming file transfers.

**Architecture:** Port Double Commander's cloud architecture (`ivanenko/cloud_storage`) using pure-Python official SDKs (`google-api-python-client` and `dropbox`). Build `CloudAuthManager` with local loopback callback server (`127.0.0.1:0`), `GDriveVFS` with `PathCache` bidirectional mapping and Google Docs export, `DropboxVFS` with chunked upload sessions and cursor pagination, and adapt `NetworkConnectionDialog` with dynamic form switching and keyring credential storage.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), `google-api-python-client`, `google-auth-oauthlib`, `dropbox`, `keyring`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-10-13-cloud-storage-vfs-design.md`

## Global Constraints

- Pure Python with type annotations (`-> None`, etc.) everywhere; zero C++ or external binary dependencies.
- Passwords and tokens must NEVER be stored in plain text in `atbcmder.xml`; use system `keyring` service `ATBCmder_VFS`.
- UI must remain non-blocking during all network and authorization operations (run I/O in worker threads).
- Cross-platform path compatibility: VFS paths follow standard `vfs://gdrive://{account}/{path}` and `vfs://dropbox://{account}/{path}` syntax.
- All user-facing strings must use `tr()` for internationalization.

## Review Focus

1. **Google Drive path collision**: Multiple files sharing the exact same name under the same Google Drive folder must be disambiguated with indexed names (`name (1).ext`) in directory listings.
2. **Google Docs export**: Cloud-native documents (`application/vnd.google-apps.*`) must be converted to standard Office formats (`.docx`, `.xlsx`, `.pptx`) on download rather than failing or returning 0 bytes.
3. **Large file chunked upload in Dropbox**: Files exceeding 150MB must use upload sessions (`files_upload_session_start` / `append_v2` / `finish`) in 8MB chunks without memory exhaustion.
4. **Token expiration & revocation**: Expired access tokens must refresh silently; revoked refresh tokens must raise `VFSAuthExpiredError` with clear UI messaging instead of unhandled HTTP 400 crashes.
5. **Worker interruption**: Transfer loops and loopback server must respect thread cancellation (`isInterruptionRequested()`) within 1 second.

---

### Task 1: Environment & Dependency Setup

**Files:**
- Modify: `pyproject.toml:40-45`
- Test: Environment import verification

**Interfaces:**
- Produces: Installed packages `googleapiclient`, `google_auth_oauthlib`, `dropbox`.

- [ ] **Step 1: Write test to verify dependencies can be imported**

```python
# tests/test_cloud_deps.py
def test_cloud_dependencies_importable():
    import googleapiclient.discovery
    import google_auth_oauthlib.flow
    import dropbox
    assert googleapiclient.discovery is not None
    assert google_auth_oauthlib.flow is not None
    assert dropbox is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n ATBCmder python -m pytest tests/test_cloud_deps.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Update `pyproject.toml` and install dependencies**

Add `google-api-python-client>=2.100.0`, `google-auth-oauthlib>=1.1.0`, and `dropbox>=11.36.0` to `dependencies` in `pyproject.toml`.
Run: `conda run -n ATBCmder pip install google-api-python-client google-auth-oauthlib dropbox`

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder python -m pytest tests/test_cloud_deps.py -v`
Expected: PASS

- [ ] **Step 5: Clean up temporary test file and commit**

```bash
rm tests/test_cloud_deps.py
git add pyproject.toml
git commit -m "build: add cloud storage dependencies (google-api-python-client, dropbox)"
```

---

### Task 2: Core OAuth2 Manager & Loopback Callback Server (`cloud_auth.py`)

**Files:**
- Create: `src/atbcmder/vfs/cloud_auth.py`
- Create: `tests/test_cloud_auth.py`

**Interfaces:**
- Produces:
  - `class CloudAuthManager`:
    - `get_auth_url(provider: str, custom_client_id: str = "", custom_client_secret: str = "") -> tuple[str, str]` (auth_url, state)
    - `start_loopback_listener(provider: str, state: str, timeout: int = 300) -> dict[str, Any]` (returns tokens and account info)
    - `save_tokens(provider: str, account_id: str, refresh_token: str) -> None`
    - `load_tokens(provider: str, account_id: str) -> Optional[str]`
    - `clear_tokens(provider: str, account_id: str) -> None`
  - `class VFSAuthExpiredError(Exception)`

- [ ] **Step 1: Write failing tests for loopback server & token storage**

Write tests in `tests/test_cloud_auth.py`:
- `test_keyring_token_save_and_load`: Verifies saving and loading refresh token via keyring.
- `test_loopback_callback_parsing`: Tests HTTP callback handling on ephemeral port `127.0.0.1:0`, validating state and extracting code.
- `test_loopback_timeout`: Tests timeout handling when no browser callback arrives.

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n ATBCmder python -m pytest tests/test_cloud_auth.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.vfs.cloud_auth'`

- [ ] **Step 3: Implement `src/atbcmder/vfs/cloud_auth.py`**

Implement `CloudAuthManager` with:
- Ephemeral port loopback server (`http.server.HTTPServer` with `RequestHandler` parsing `/?code=...&state=...`).
- Google OAuth flow configuration using `InstalledAppFlow` and default client credentials.
- Dropbox OAuth PKCE flow using `DropboxOAuth2Flow`.
- Safe storage helpers using `keyring.set_password(KEYRING_SERVICE, ...)`.
- Exception `VFSAuthExpiredError`.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder python -m pytest tests/test_cloud_auth.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/vfs/cloud_auth.py tests/test_cloud_auth.py
git commit -m "feat(vfs): implement CloudAuthManager and loopback OAuth callback server"
```

---

### Task 3: Google Drive VFS Driver (`gdrive_vfs.py`)

**Files:**
- Modify: `src/atbcmder/vfs/gdrive_vfs.py`
- Create: `tests/test_gdrive_vfs.py`

**Interfaces:**
- Consumes: `CloudAuthManager`, `BaseNetworkVFS`, `RemoteEntry`, `VFSURL`
- Produces: `class GDriveVFS(BaseNetworkVFS)` implementing `connect`, `close`, `listdir`, `stat`, `download`, `upload`, `mkdir`, `remove`, `rmdir`, `rename`.

- [ ] **Step 1: Write failing tests for GDriveVFS using Mock Google Drive API**

Write tests in `tests/test_gdrive_vfs.py`:
- `test_gdrive_connect_and_listdir`: Mock `service.files().list()` and verify root directory entries.
- `test_gdrive_path_cache_resolution`: Verify nested paths `/FolderA/file.txt` resolve to child `fileId` via `PathCache`.
- `test_gdrive_duplicate_filenames`: Verify files with identical names are disambiguated as `file (1).txt`.
- `test_gdrive_google_docs_export`: Verify downloading a Google Doc invokes `service.files().export()` to `.docx`.
- `test_gdrive_soft_delete`: Verify `remove()` calls `update(body={'trashed': True})`.
- `test_gdrive_rate_limit_retry`: Verify HTTP 429 triggers exponential backoff retry.

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n ATBCmder python -m pytest tests/test_gdrive_vfs.py -v`
Expected: FAIL because `GDriveVFS` methods currently return `False` / `[]`.

- [ ] **Step 3: Implement `GDriveVFS` in `src/atbcmder/vfs/gdrive_vfs.py`**

Implement:
- `connect()`: Build `googleapiclient.discovery.build('drive', 'v3', credentials=creds)`.
- `PathCache`: Cache mapping `(parent_id, child_name) -> file_id` and metadata.
- `listdir(path)`: Fetch items with `'parent_id' in parents and trashed = false`, handle duplicate names.
- `download(remote_path, local_path, progress_callback)`: Distinguish Google Docs export vs binary `MediaIoBaseDownload`.
- `upload(local_path, remote_path, progress_callback)`: Use `MediaFileUpload` with `resumable=True`.
- `remove`, `rmdir`, `mkdir`, `rename` with local cache invalidation.
- Rate limiting backoff using `_retry()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder python -m pytest tests/test_gdrive_vfs.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/vfs/gdrive_vfs.py tests/test_gdrive_vfs.py
git commit -m "feat(vfs): implement full GDriveVFS driver with PathCache and Google Docs export"
```

---

### Task 4: Dropbox VFS Driver (`dropbox_vfs.py`)

**Files:**
- Create: `src/atbcmder/vfs/dropbox_vfs.py`
- Create: `tests/test_dropbox_vfs.py`

**Interfaces:**
- Consumes: `CloudAuthManager`, `BaseNetworkVFS`, `RemoteEntry`, `VFSURL`
- Produces: `class DropboxVFS(BaseNetworkVFS)` implementing `connect`, `close`, `listdir`, `stat`, `download`, `upload`, `mkdir`, `remove`, `rmdir`, `rename`.

- [ ] **Step 1: Write failing tests for DropboxVFS using Mock Dropbox API**

Write tests in `tests/test_dropbox_vfs.py`:
- `test_dropbox_listdir_pagination`: Mock `files_list_folder` returning `has_more=True` and `files_list_folder_continue`.
- `test_dropbox_download`: Verify `files_download_to_file`.
- `test_dropbox_upload_small_file`: Verify `files_upload` for files <= 150MB.
- `test_dropbox_upload_large_file_session`: Verify `files_upload_session_start`, `append_v2`, and `finish` for files > 150MB.
- `test_dropbox_mkdir_and_delete`: Verify `files_create_folder_v2` and `files_delete_v2`.

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n ATBCmder python -m pytest tests/test_dropbox_vfs.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.vfs.dropbox_vfs'`

- [ ] **Step 3: Implement `src/atbcmder/vfs/dropbox_vfs.py`**

Implement:
- `connect()`: Initialize `dropbox.Dropbox(oauth2_refresh_token=..., app_key=...)`.
- `listdir(path)`: Normalize path (root is `""`), loop over `cursor` while `res.has_more`.
- `stat(path)`: Call `files_get_metadata(path)`.
- `download(remote_path, local_path, progress_callback)`: Stream download to destination.
- `upload(local_path, remote_path, progress_callback)`: Implement threshold check (150MB); use 8MB chunked upload sessions for large files.
- `mkdir(path)`, `remove(path)`, `rmdir(path)`, `rename(old, new)`.
- Catch `dropbox.exceptions.RateLimitError` and perform backoff.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder python -m pytest tests/test_dropbox_vfs.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/vfs/dropbox_vfs.py tests/test_dropbox_vfs.py
git commit -m "feat(vfs): implement DropboxVFS driver with chunked upload sessions"
```

---

### Task 5: VFS Registration, URI Parsing & VFSManager Integration

**Files:**
- Modify: `src/atbcmder/vfs/registry.py:40-74`
- Modify: `src/atbcmder/vfs/base_network.py:124-135`
- Modify: `src/atbcmder/vfs/connection_manager.py:30-55`
- Modify: `src/atbcmder/vfs/vfs_manager.py:270-360`
- Create: `tests/test_cloud_vfs_integration.py`

**Interfaces:**
- Consumes: `GDriveVFS`, `DropboxVFS`
- Produces:
  - Registered schemes `"gdrive"` and `"dropbox"` in `registry.py`.
  - Routing in `vfs_manager.py` parsing `vfs://gdrive://...` and `vfs://dropbox://...`.
  - `ConnectionConfig` support for `gdrive` and `dropbox`.

- [ ] **Step 1: Write failing integration test**

Write tests in `tests/test_cloud_vfs_integration.py`:
- `test_driver_registry_contains_cloud_schemes`: Verify `list_schemes()` includes `"gdrive"` and `"dropbox"`.
- `test_vfs_manager_parse_cloud_urls`: Verify `VFSManager.get_instance().parse_url("vfs://gdrive://user@gmail.com/docs")` returns proper scheme and clean path.
- `test_connection_config_cloud_uri`: Verify `ConnectionConfig(scheme="dropbox", user="me@corp.com", remote_path="/work").uri` produces `vfs://dropbox://me@corp.com/work`.

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n ATBCmder python -m pytest tests/test_cloud_vfs_integration.py -v`
Expected: FAIL (schemes missing in registry / url parser)

- [ ] **Step 3: Update registry, base_network, connection_manager, and vfs_manager**

- Register `DropboxVFS` in `src/atbcmder/vfs/registry.py`.
- Add `"dropbox": 443` in `BaseNetworkVFS.DEFAULT_PORTS`.
- Support cloud schemes in `ConnectionConfig` URI generation (`vfs://gdrive://...`).
- In `vfs_manager.py`, parse and route `gdrive` and `dropbox` schemes to their respective driver instances.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder python -m pytest tests/test_cloud_vfs_integration.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/vfs/registry.py src/atbcmder/vfs/base_network.py src/atbcmder/vfs/connection_manager.py src/atbcmder/vfs/vfs_manager.py tests/test_cloud_vfs_integration.py
git commit -m "feat(vfs): register gdrive and dropbox schemes and integrate with VFSManager"
```

---

### Task 6: Network Connection Dialog UI Adaptation (`network_connection_dialog.py`)

**Files:**
- Modify: `src/atbcmder/ui/network_connection_dialog.py`
- Create: `tests/test_network_connection_dialog_cloud.py`

**Interfaces:**
- Consumes: `CloudAuthManager`, `ConnectionConfig`, `ConnectionManager`
- Produces: Updated `NetworkConnectionDialog` supporting Google Drive and Dropbox OAuth login.

- [ ] **Step 1: Write failing UI tests for NetworkConnectionDialog**

Write tests in `tests/test_network_connection_dialog_cloud.py` using `pytest-qt`:
- `test_dialog_scheme_combo_contains_cloud_drives`: Check combo box items include `Google Drive` (`gdrive`) and `Dropbox` (`dropbox`).
- `test_dialog_form_adaptation_on_cloud_scheme`: When switched to `gdrive`, verify host/port/password fields are hidden and OAuth button is visible.
- `test_dialog_load_and_save_cloud_connection`: Verify loading and saving a `ConnectionConfig` with `scheme="gdrive"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n ATBCmder python -m pytest tests/test_network_connection_dialog_cloud.py -v`
Expected: FAIL

- [ ] **Step 3: Implement dynamic UI in `network_connection_dialog.py`**

- Add `"gdrive"` and `"dropbox"` to `self.scheme_combo`.
- Add OAuth UI elements:
  - Account status label `[Not Authorized] / [Authorized as <email>]`.
  - Action button: `[Log in with Browser...]`.
  - Collapsible Advanced Options: `Custom Client ID` and `Custom Client Secret`.
- Connect scheme change event: dynamically toggle visibility of host/port/password vs OAuth sections.
- Implement background `CloudAuthWorker(QThread)` to handle the loopback OAuth flow without freezing the dialog.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder python -m pytest tests/test_network_connection_dialog_cloud.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/network_connection_dialog.py tests/test_network_connection_dialog_cloud.py
git commit -m "feat(ui): add Google Drive and Dropbox OAuth login flow to NetworkConnectionDialog"
```

---

### Task 7: Full Test Suite Verification & Regressions

**Files:**
- Run all unit and integration tests across the repository.

- [ ] **Step 1: Run complete test suite**

Run: `conda run -n ATBCmder python -m pytest tests/ --ignore=tests/codereview`
Expected: All tests pass (including pre-existing test suite).

- [ ] **Step 2: Verify i18n string catalogs**

Check user-facing strings in `cloud_auth.py`, `gdrive_vfs.py`, `dropbox_vfs.py`, and `network_connection_dialog.py` are wrapped in `tr()`.

- [ ] **Step 3: Final clean commit**

```bash
git status
git commit -m "chore: complete cloud storage VFS verification for Google Drive and Dropbox"
```
