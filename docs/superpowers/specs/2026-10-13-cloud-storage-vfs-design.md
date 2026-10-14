# Design Document: Cloud Storage VFS Integration (Google Drive & Dropbox)

## 1. Overview & Goals

This document specifies the architecture, components, and implementation plan for adding native cloud storage virtual filesystem (VFS) support to **ATBCmder**, starting with **Google Drive** and **Dropbox**.

The design is modeled after Double Commander's mature open-source cloud storage architecture ([ivanenko/cloud_storage](https://github.com/ivanenko/cloud_storage)), re-implemented as a pure-Python subsystem using official SDKs (`google-api-python-client` and `dropbox`). It integrates seamlessly with ATBCmder's existing `BaseNetworkVFS`, `ConnectionManager`, `VFSManager`, and dual-panel UI without introducing external system binaries or C++ wrappers.

### Key Goals
- **Zero Binary Dependencies**: Pure Python implementation using standard packages (`google-api-python-client`, `google-auth-oauthlib`, `dropbox`).
- **Seamless Dual-Panel Integration**: Cloud drives behave like local and FTP/SFTP folders in ATBCmder's file panels (`vfs://gdrive://...` and `vfs://dropbox://...`), supporting directory navigation, properties inspection, file view/edit, and streaming copy/move.
- **Desktop OAuth 2.0 Flow**: Browser-based authentication with local loopback callback server (`127.0.0.1:0`), automatic token refresh, and credential storage backed by system keychain (`keyring`).
- **Flexible Credentials**: Out-of-the-box default client credentials plus an optional "Custom Client ID / Secret" setting for advanced users.
- **Robust Cloud Feature Support**:
  - Google Drive: Virtual path to `fileId` bidirectional cache (`PathCache`), Google Docs/Sheets/Slides export to Microsoft Office formats on download, browser web links, and soft-delete (Trash).
  - Dropbox: Native hierarchical paths, cursor-based pagination for large folders, and multi-chunk upload sessions (>150MB).
  - Network resilience: HTTP 429 rate limit backoff (`Retry-After`), progress reporting, and non-blocking background thread operations.

---

## 2. Architecture & Component Structure

```
src/atbcmder/
├── vfs/
│   ├── base_network.py                  # Abstract base class BaseNetworkVFS
│   ├── cloud_auth.py                    # Unified OAuth2 manager & loopback callback server
│   ├── gdrive_vfs.py                    # Google Drive VFS driver (google-api-python-client)
│   ├── dropbox_vfs.py                   # Dropbox VFS driver (dropbox SDK)
│   ├── connection_manager.py            # Saved connections CRUD & keyring token storage
│   ├── registry.py                      # VFS driver registration (gdrive, dropbox)
│   └── vfs_manager.py                   # fsspec routing & session caching
└── ui/
    ├── network_connection_dialog.py     # Network connection dialog with OAuth UI
    └── network_sidebar.py               # Sidebar connection listing
```

### Component Roles

| Component | Responsibility |
| :--- | :--- |
| `cloud_auth.py` | Manages OAuth2 flows for Google Drive and Dropbox; spawns local temporary loopback HTTP server; retrieves authorization code and exchanges for tokens. |
| `gdrive_vfs.py` | Subclasses `BaseNetworkVFS`; interacts with Google Drive API v3; maintains `PathCache`; handles Google Docs format conversion and trash lifecycle. |
| `dropbox_vfs.py` | Subclasses `BaseNetworkVFS`; interacts with Dropbox API v2; manages path mapping, cursor pagination, and chunked upload sessions. |
| `connection_manager.py` | Persists connection profiles in `atbcmder.xml` (without plain text tokens); stores refresh tokens in OS keyring (`ATBCmder_VFS`). |
| `network_connection_dialog.py` | Dynamically adapts form fields when switching to `gdrive` or `dropbox`; displays authorization status and launches the browser login flow. |
| `vfs_manager.py` | Resolves `vfs://gdrive://...` and `vfs://dropbox://...` URIs, caches filesystem instances, and exposes handles to `fs_model.py` and `stream_copy_worker.py`. |

---

## 3. Detailed Specifications

### 3.1 OAuth 2.0 Architecture (`src/atbcmder/vfs/cloud_auth.py`)

#### 3.1.1 Loopback Callback Server
- Spawns a lightweight `http.server.HTTPServer` on `127.0.0.1` binding to an ephemeral OS-assigned port (`port=0`).
- Provides a clean browser confirmation page upon authorization:
  `"Authorization successful! You can close this tab and return to ATBCmder."`
- Implements a configurable timeout (default 300 seconds) and cancellation check.

#### 3.1.2 Provider Authorization Flows
- **Google Drive**:
  - Scope: `https://www.googleapis.com/auth/drive`
  - Flow: `google_auth_oauthlib.flow.InstalledAppFlow` with `access_type='offline'` and `prompt='consent'`.
  - Output: `Credentials` object containing `refresh_token`, `token` (access token), and account email via `drive.about().get(fields='user')`.
- **Dropbox**:
  - Scope: `files.metadata.read`, `files.metadata.write`, `files.content.read`, `files.content.write`, `account_info.read`.
  - Flow: `dropbox.oauth.DropboxOAuth2Flow` with PKCE and `token_access_type='offline'`.
  - Output: `OAuth2Result` containing `refresh_token`, `access_token`, and account email via `users_get_current_account()`.

#### 3.1.3 Credential Storage & Security
- Passwords and tokens are strictly excluded from XML configuration (`atbcmder.xml`).
- Persistent storage uses `keyring.set_password(KEYRING_SERVICE, f"{scheme}:{user_email}:refresh_token", token)`.
- When an API request encounters an expired access token, the driver automatically uses the refresh token to request a new access token without user interruption.
- If the refresh token has been revoked remotely, raises `VFSAuthExpiredError` prompting re-authentication in UI.

---

### 3.2 Google Drive Driver (`src/atbcmder/vfs/gdrive_vfs.py`)

#### 3.2.1 Virtual Path & ID Mapping (`PathCache`)
Because Google Drive organizes items by `fileId` rather than unique hierarchical paths:
- `PathCache` maintains:
  - `_path_to_id: dict[str, str]` (e.g. `"/Documents/file.pdf" -> "1A2B3C..."`)
  - `_id_to_meta: dict[str, dict]` (cached file metadata, mtime, size, mimeType)
  - `_dir_children: dict[str, list[RemoteEntry]]`
- Navigation starts from root (`'root'` alias in Google Drive).
- Invalidation: Calling `mkdir`, `remove`, `rename`, or `upload` invalidates the target and its parent directory cache entries.
- Duplicate resolution: If multiple files share the identical name under the same folder, subsequent occurrences are disambiguated as `filename (1).ext`, `filename (2).ext`.

#### 3.2.2 Google Docs / Sheets / Slides Handling
- Cloud-native documents are identified by MIME types:
  - `application/vnd.google-apps.document` -> exports to `.docx` (`application/vnd.openxmlformats-officedocument.wordprocessingml.document`)
  - `application/vnd.google-apps.spreadsheet` -> exports to `.xlsx` (`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`)
  - `application/vnd.google-apps.presentation` -> exports to `.pptx` (`application/vnd.openxmlformats-officedocument.presentationml.presentation`)
  - `application/vnd.google-apps.drawing` -> exports to `.png` / `.pdf`
- **File List Presentation**: Displayed with their corresponding office extension and marked with metadata flag `is_cloud_doc = True`.
- **Download / Copy**: Automatically calls `drive.files().export(fileId=id, mimeType=export_mime)` to stream standard Office binaries to the destination.
- **Direct Opening**: Double-click or Enter offers opening the `webViewLink` directly in the system's default browser.

#### 3.2.3 File Operations & Trash
- `remove(path)`: By default updates metadata with `body={'trashed': True}` (soft delete to Google Drive Trash). Permanent deletion is available via explicit flag.
- `upload(local_path, remote_path)`: Uses `MediaFileUpload` with `resumable=True` and chunk size 4MB, reporting progress via callback.
- `download(remote_path, local_path)`: Uses `MediaIoBaseDownload` with chunked buffer and cancellation checking.

---

### 3.3 Dropbox Driver (`src/atbcmder/vfs/dropbox_vfs.py`)

#### 3.3.1 Path Handling & Pagination
- Remote paths map directly to Dropbox API v2 POSIX paths (root is `""` or `"/"`).
- `listdir(path)`:
  - Initiates `client.files_list_folder(path)`.
  - Loops while `res.has_more` using `client.files_list_folder_continue(res.cursor)` to retrieve all entries, ensuring complete directory listings for folders with 2,000+ files.
- Converts Dropbox `FileMetadata` and `FolderMetadata` into unified `RemoteEntry` instances.

#### 3.3.2 File Transfer & Upload Sessions
- **Upload**:
  - Small files (`<= 150MB`): Directly uploaded via `client.files_upload`.
  - Large files (`> 150MB`):
    1. `client.files_upload_session_start(chunk)`
    2. Repeated `client.files_upload_session_append_v2(chunk, cursor)` (chunk size: 8MB)
    3. `client.files_upload_session_finish(cursor=..., commit=...)`
  - Periodically checks thread interruption to permit immediate user cancellation.
- **Download**:
  - Uses `client.files_download_to_file(local_path, remote_path)` with streaming chunk verification.

---

### 3.4 UI & Dialog Integration (`src/atbcmder/ui/network_connection_dialog.py`)

#### 3.4.1 Dynamic Form Adaptation
- When user chooses `scheme in ("gdrive", "dropbox")`:
  - Hide: Host, Port, Password, SSH Private Key.
  - Show:
    - **Account**: Readonly `QLineEdit` showing authorized email address.
    - **Authorization Button**: `[🌐 Log in with Browser...]` / `[Re-authorize...]`.
    - **Status Label**: Displays `[Not Authorized]` or `[Authorized as <email>]`.
    - **Advanced Options (Collapsible)**:
      - Checkbox: "Use custom Client ID & Secret"
      - Inputs: `Custom Client ID`, `Custom Client Secret`.
- When user clicks `Log in with Browser...`:
  - Spawns background worker `CloudAuthWorker(QThread)`.
  - Button state changes to `Waiting for browser authorization... [Cancel]`.
  - On successful callback, updates UI fields and automatically enables the "Save" and "Connect" buttons.

#### 3.4.2 URI Format & VFS URL
- URLs generated:
  - `vfs://gdrive://{account_email}/{path}`
  - `vfs://dropbox://{account_email}/{path}`
- Compatible with `parse_vfs_url()` in `base_network.py` and `VFSManager.get_fs()`.

---

## 4. Error Handling & Edge Cases

| Scenario | Handling Strategy |
| :--- | :--- |
| **HTTP 429 / Rate Limit** | Detect HTTP 429 (`HttpError` / `RateLimitError`). Extract `Retry-After` header or use exponential backoff (`2^attempt` seconds) in `_retry()` helper. |
| **Revoked / Expired Token** | Automatically refresh using `refresh_token`. If refresh fails (HTTP 400 `invalid_grant`), raise `VFSAuthExpiredError` and inform the user to re-authorize. |
| **Duplicate Filenames (GDrive)** | Append collision index (`(1)`, `(2)`) in virtual directory listing so both items remain addressable. |
| **Network Interruption / Timeout** | Timeouts default to 30s connect / 60s read. File operations report failure through `FileOpResult(success=False, message=...)`. |
| **UI Responsiveness & Cancellation** | All remote I/O runs in background QThreads. Transfer loops verify `thread.isInterruptionRequested()` every chunk (4MB~8MB). |
| **Google Cloud Docs Download** | Auto-export to standard `.docx` / `.xlsx` / `.pptx` format; double-click opens online editor in browser. |

---

## 5. Testing & Verification Plan

### 5.1 Automated Tests (Pytest)
1. **`tests/test_cloud_auth.py`**:
   - Test loopback server binding and callback request parsing.
   - Test timeout and cancellation behavior.
   - Test keyring token storage and retrieval.
2. **`tests/test_gdrive_vfs.py`**:
   - Mock Google Drive API v3 responses for `files().list()`, `files().get()`, `files().create()`, `files().update()`.
   - Test `PathCache` path resolution, subfolder traversal, and cache invalidation.
   - Test Google Docs export format routing (`.gdoc` -> `.docx`, `.gsheet` -> `.xlsx`).
   - Test soft deletion (`trashed: True`).
3. **`tests/test_dropbox_vfs.py`**:
   - Mock Dropbox API v2 responses for `files_list_folder` with multiple pages (`has_more`).
   - Test upload routing (direct upload for small files vs chunked session for >150MB).
   - Test rate limit backoff retry.
4. **`tests/test_network_connection_dialog_cloud.py`**:
   - Verify UI field visibility changes when switching between FTP/SFTP and GDrive/Dropbox.
   - Verify connection configuration serialization to/from `ConnectionConfig`.

### 5.2 Manual Verification
- Create a test connection in `NetworkConnectionDialog`.
- Complete browser OAuth flow and verify token is safely written to macOS Keychain.
- Browse folders, download and upload files, and verify dual-panel copy between local disk and cloud storage.
