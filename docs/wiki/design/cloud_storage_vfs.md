# Cloud Storage Virtual File System (VFS) Architecture Design

This document details the architectural design, security framework, credential persistence, POSIX impedance bridging, and fault-tolerant streaming mechanisms for ATBCmder's Cloud Storage Virtual File System (VFS) subsystem, with primary focus on Google Drive and Dropbox integrations.

---

## 1. Executive Summary & Core Objectives

Modern desktop file managers must bridge local filesystem operations with remote, object-based cloud storage providers without sacrificing responsiveness, security, or the traditional two-panel keyboard-driven paradigm.

```
                    ATBCmder Dual-Pane Commander
                                 │
                 ┌───────────────┴───────────────┐
                 ▼                               ▼
       Local Filesystem / TCC          Virtual File System (VFS)
  (/Volumes, ~, Sandbox Container)      (vfs://...)
                                                 │
                                 ┌───────────────┴───────────────┐
                                 ▼                               ▼
                         Legacy Network                  Cloud Storage
                     (sftp, ftp, smb, dav)             (gdrive, dropbox)
```

### Core Design Principles

1. **POSIX Path Transparency (`vfs://` URI)**:
   Present cloud accounts as navigable hierarchical paths (`vfs://gdrive://user@domain.com/MyFolder/file.txt`), enabling full parity with standard Commander operations (F3 View, F4 Edit, F5 Copy, F6 Move, F7 New Folder, F8 Delete, quick search, tabs, and hotlist bookmarks).
2. **Zero Plaintext Credential Exposure**:
   Neither API keys, OAuth Client Secrets, nor refresh tokens are stored in unencrypted XML/JSON application configuration files. All sensitive tokens are consolidated into the macOS System Keychain backed by Apple's Secure Enclave.
3. **Non-Destructive Error Isolation**:
   Transient network failures, API rate limits, or OAuth token expirations must never cause UI panels to blank out or discard cached entries. UI state remains stable while presenting actionable diagnostics and re-authentication pathways.
4. **Graph-to-Hierarchy Impedance Bridging**:
   Google Drive represents files as an arbitrary object graph identified by opaque 33-character alphanumeric IDs with support for duplicate filenames in the same parent. The VFS layer provides a bidirectional path-to-ID cache and deterministic name disambiguation to deliver a seamless POSIX hierarchical tree.
5. **High-Performance Streaming I/O**:
   Support large file transfers (>150 MB) through chunked upload sessions and streaming HTTP downloads without exhausting system RAM or requiring disk-backed scratch files.

---

## 2. High-Level System Architecture & Component Model

The cloud storage subsystem is partitioned into four distinct layers:

```mermaid
graph TD
    subgraph "UI & Presentation Layer"
        UI_Panel["FilePanel / FileSystemModel"]
        UI_Dlg["NetworkConnectionDialog / ConnectionManagerDialog"]
        UI_Worker["QThread Background Worker / Progress Dialog"]
    end

    subgraph "VFS Abstraction Layer"
        VFS_Mgr["VFSManager (Singleton Registry)"]
        Cloud_Adapter["CloudVFSAdapter (fsspec.AbstractFileSystem)"]
        Session_Cache["VFSSessionCache (Thread-safe Pool)"]
    end

    subgraph "Cloud Drivers & Authentication"
        Auth_Mgr["CloudAuthManager (OAuth2 Loopback & Token Lifecycle)"]
        GDrive_Drv["GDriveVFS (google-api-python-client)"]
        Dropbox_Drv["DropboxVFS (dropbox SDK)"]
    end

    subgraph "Operating System & Storage Backends"
        Keychain["macOS System Keychain (ATBCmder_VFS)"]
        Browser["System Default Browser (OAuth Consent)"]
        Google_API["Google Drive REST API v3"]
        Dropbox_API["Dropbox v2 RPC & Content APIs"]
    end

    UI_Panel --> VFS_Mgr
    UI_Dlg --> Auth_Mgr
    VFS_Mgr --> Cloud_Adapter
    Cloud_Adapter --> Session_Cache
    Session_Cache --> GDrive_Drv
    Session_Cache --> Dropbox_Drv
    GDrive_Drv --> Auth_Mgr
    Dropbox_Drv --> Auth_Mgr
    Auth_Mgr --> Keychain
    Auth_Mgr --> Browser
    GDrive_Drv --> Google_API
    Dropbox_Drv --> Dropbox_API
```

### 2.1 URI Specification

Cloud endpoints follow a standardized, URI-escaped syntax:

$$\text{vfs://}\langle\text{scheme}\rangle\text{://}[\langle\text{user}\rangle\text{@}]\langle\text{account}\rangle/[\langle\text{path}\rangle]$$

Examples:
- `vfs://gdrive://alice@company.com/Projects/Report.docx`
- `vfs://dropbox://bob@work.org/Documents/Archive.zip`

### 2.2 Component Responsibilities

| Component | Module | Responsibilities |
| :--- | :--- | :--- |
| **`CloudAuthManager`** | [`cloud_auth.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/cloud_auth.py) | Manages OAuth 2.0 PKCE / authorization code flows, ephemeral loopback HTTP callback listener, token exchange, and Keychain credential encryption. |
| **`VFSSessionCache`** | [`session_cache.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/session_cache.py) | Thread-safe connection pooling, double-checked connection creation, temporary credential caching, and eager connection health probing. |
| **`VFSManager`** | [`vfs_manager.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/vfs_manager.py) | Maps incoming VFS URIs to appropriate `fsspec` filesystem adapters; manages archive nesting within cloud mounts. |
| **`CloudVFSAdapter`** | [`vfs_manager.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/vfs_manager.py) | Bridges standard `fsspec.AbstractFileSystem` calls (`ls`, `open`, `info`) to cloud VFS driver methods with error propagation. |
| **`GDriveVFS`** | [`gdrive_vfs.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/gdrive_vfs.py) | Implements POSIX-to-ID path resolution, Google Docs on-the-fly export mapping, duplicate name handling, and storage quota polling. |
| **`DropboxVFS`** | [`dropbox_vfs.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/dropbox_vfs.py) | Implements cursor-based directory pagination, 8 MB chunked session uploads for large files, and rate-limit backoff. |

---

## 3. OAuth 2.0 Authentication & Loopback Subsystem

Desktop applications cannot securely embed client secrets without risking extraction. ATBCmder implements a multi-tier credential resolution strategy paired with a local loopback server conforming to [RFC 8252 (OAuth 2.0 for Native Apps)](https://datatracker.ietf.org/doc/html/rfc8252).

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Dialog as NetworkConnectionDialog
    participant Auth as CloudAuthManager
    participant Loopback as Local HTTP Server (127.0.0.1)
    participant Browser as Default Web Browser
    participant Cloud as Cloud Provider (Google / Dropbox)
    participant Keychain as macOS Keychain

    User->>Dialog: Click "Authorize / Re-authorize"
    Dialog->>Auth: start_oauth_flow(provider, custom_creds)
    Auth->>Loopback: Bind ephemeral or fixed port (e.g. 53682)
    Auth->>Browser: Open Authorization URL (with state & redirect_uri)
    Browser->>Cloud: User logs in & grants consent
    Cloud-->>Browser: Redirect to http://127.0.0.1:port/?code=XYZ&state=ABC
    Browser->>Loopback: GET /?code=XYZ&state=ABC
    Loopback-->>Browser: 200 OK (HTML: "Authorization Successful")
    Loopback->>Auth: Return auth code and verify state
    Auth->>Cloud: POST /token (code exchange)
    Cloud-->>Auth: Return access_token & refresh_token
    Auth->>Cloud: Query user profile (email address)
    Auth->>Keychain: Store refresh_token in VFS_Cloud_Tokens_JSON
    Auth-->>Dialog: Authorization Complete (Account ID / Email)
    Dialog-->>User: Update UI to "Authorized"
```

### 3.1 Ephemeral vs. Fixed Loopback Server

Different cloud providers impose distinct constraints on redirect URIs:

1. **Google Cloud OAuth 2.0 Desktop App**:
   - Allows arbitrary ephemeral ports on loopback: `http://127.0.0.1:<random-port>/` or `http://localhost:<random-port>/`.
   - `CloudAuthManager.create_loopback_server(port=0)` binds to an OS-allocated random port.
2. **Dropbox App Console**:
   - Recommends fixed port binding for desktop redirect URIs (e.g., `http://127.0.0.1:53682/`).
   - `create_loopback_server(port=53682)` probes the fixed port first, iterating through fallback ports (`53682`, `53683`, `53684`) before falling back to ephemeral binding.

### 3.2 Handling Browser Pre-Flight & Noise Requests

Web browsers frequently trigger auxiliary HTTP requests during redirect processing (such as `GET /favicon.ico` or background service worker queries). A single-shot HTTP handler would consume the socket on `/favicon.ico` and drop the actual authorization code.

[`_OAuthCallbackHandler`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/vfs/cloud_auth.py#L145-L205) and `wait_for_callback()` implement a robust request loop:
- Filters out requests where `path` does not match `/` or `/callback`.
- Rejects requests lacking both `code` and `error` parameters with HTTP 404, keeping the socket listening until the legitimate callback arrives or the 300-second deadline expires.
- Validates the CSRF `state` token using constant-time comparison.

### 3.3 Credential Resolution Hierarchy

To facilitate custom developer keys without forcing recompilation, client credentials are dynamically resolved in strict precedence:

```
┌────────────────────────────────────────────────────────┐
│ 1. Direct inputs in Connection Dialog (if not placeholder)│
├────────────────────────────────────────────────────────┤
│ 2. System Keychain saved connection credentials         │
├────────────────────────────────────────────────────────┤
│ 3. Process Environment Variables (e.g. GOOGLE_CLIENT_ID)│
├────────────────────────────────────────────────────────┤
│ 4. Application Configuration (atbcmder.xml)            │
├────────────────────────────────────────────────────────┤
│ 5. Built-in defaults (triggers validation error if     │
│    placeholder detected)                               │
└────────────────────────────────────────────────────────┘
```

`is_placeholder_credential()` inspects the candidate values and prevents bogus authorization requests from hitting cloud endpoints, immediately displaying a localized setup guide to the user instead of cryptic 401 errors.

---

## 4. Keychain Security & Credential Consolidation

Storing sensitive credentials in plain configuration files is unacceptable on modern operating systems. However, scattering individual credentials across hundreds of distinct Keychain items creates a severe user experience defect: **The Keychain Prompt Avalanche**.

### 4.1 Prompt Avalanche Mitigation

macOS Keychain Access Control Lists (ACLs) prompt the user for permission per `(kSecAttrService, kSecAttrAccount)` pair. If each cloud connection created an independent account entry (e.g., `gdrive:user1:refresh_token`, `gdrive:user2:refresh_token`), cold-starting ATBCmder would trigger consecutive system permission dialogues.

ATBCmder resolves this by consolidating all cloud tokens into a **single aggregated JSON record**:

| Attribute | Value | Description |
| :--- | :--- | :--- |
| **`kSecAttrService`** | `ATBCmder_VFS` | Unified VFS security domain |
| **`kSecAttrAccount`** | `VFS_Cloud_Tokens_JSON` | Aggregated JSON dictionary of all OAuth refresh tokens |
| **Format** | `{"provider:account": "refresh_token", ...}` | Serialized UTF-8 JSON payload |

### 4.2 Disaster Recovery & Multi-Tier Migration

To protect existing users upgrading from legacy releases, `CloudAuthManager` implements dual-tier fallback:

```mermaid
graph TD
    A["load_tokens(provider, account)"] --> B{"Read In-Memory Cache?"}
    B -- "Hit" --> RetCache["Return Token"]
    B -- "Miss" --> C{"Read VFS_Cloud_Tokens_JSON from Keychain"}
    C -- "Found Key in JSON" --> D["Cache In-Memory & Return Token"]
    C -- "Key Missing or No Record" --> E{"Probe Legacy Key: provider:account:refresh_token"}
    E -- "Legacy Token Found" --> F["Silent Upgrade: Insert into VFS_Cloud_Tokens_JSON"]
    F --> G["Delete Legacy Key & Return Token"]
    E -- "Not Found" --> H["Record Empty Marker in Cache & Return None"]
```

`_cloud_tokens_lock` (`threading.RLock`) guards all read-modify-write operations, ensuring thread safety across asynchronous background transfer workers.

---

## 5. POSIX Hierarchy Mapping & Provider Drivers

### 5.1 Google Drive (`GDriveVFS`): Graph to Hierarchy Mapping

The Google Drive API v3 is not a filesystem; it is a directed object graph where items are identified by unique IDs, folders can have circular or multi-parent references, and multiple files with identical names can coexist within the same folder.

#### Path Resolution & Bidirectional Caching
`GDriveVFS` maintains three in-memory structures:
- `_path_cache: dict[str, str]`: Maps normalized POSIX paths (e.g. `/Photos/Vacation.jpg`) to Google Drive `fileId` strings.
- `_meta_cache: dict[str, dict]`: Stores file metadata (MIME type, size, modification timestamp, web links).
- `_dir_entries_cache: dict[str, list[RemoteEntry]]`: Caches directory listings for instant UI recall.

When navigating into an unmapped path, `_resolve_id()` recursively walks the path hierarchy, populating the cache incrementally from root (`"root"`).

#### Duplicate Filename Disambiguation
When multiple files share the exact same name within a single folder, `listdir()` disambiguates them deterministically during enumeration:

```python
if display_name in name_counts:
    name_counts[display_name] += 1
    idx = name_counts[display_name]
    base, ext = posixpath.splitext(display_name)
    display_name = f"{base} ({idx}){ext}"
else:
    name_counts[display_name] = 0
```

#### Google Workspace Document Virtual Export
Google Docs, Sheets, and Slides cannot be downloaded via standard binary streams. `GDriveVFS` detects their specialized MIME types and synthesizes standard OpenDocument/Office extensions during listing and downloads:

| Google MIME Type | Export Extension | Export MIME Type |
| :--- | :--- | :--- |
| `application/vnd.google-apps.document` | `.docx` | `...wordprocessingml.document` |
| `application/vnd.google-apps.spreadsheet` | `.xlsx` | `...spreadsheetml.sheet` |
| `application/vnd.google-apps.presentation` | `.pptx` | `...presentationml.presentation` |
| `application/vnd.google-apps.drawing` | `.png` | `image/png` |

Downloads execute via `service.files().export_media()` rather than `get_media()`, converting proprietary web documents into portable desktop office files on the fly.

### 5.2 Dropbox (`DropboxVFS`): Chunked Sessions & Cursor Pagination

Dropbox provides a hierarchical path-based API with strict rate limiting and file size thresholds.

#### Cursor-Based Pagination
Directory listings in large accounts can span thousands of entries. `DropboxVFS.listdir()` uses `files_list_folder()` followed by `files_list_folder_continue()` with cursor propagation until `has_more == False`, preventing truncated file listings.

#### Chunked Upload Pipeline
Dropbox limits single-shot `files_upload()` calls to 150 MB. For files exceeding this boundary, `DropboxVFS` seamlessly switches to the chunked upload session API:

```mermaid
graph TD
    Start["upload(local_path, remote_path)"] --> SizeCheck{"File Size > 150 MB?"}
    SizeCheck -- "No" --> SimpleUpload["Single-call files_upload()"]
    SizeCheck -- "Yes" --> SessionStart["files_upload_session_start(8 MB Chunk)"]
    SessionStart --> Loop{"Remaining Bytes > 8 MB?"}
    Loop -- "Yes" --> Append["files_upload_session_append_v2(8 MB Chunk)"]
    Append --> Progress["Fire on_progress(bytes_sent, total)"]
    Progress --> Loop
    Loop -- "No" --> Finish["files_upload_session_finish(Last Chunk, CommitInfo)"]
    Finish --> Complete["Upload Completed"]
```

---

## 6. Cache Invalidation & Refresh Integrity

### 6.1 The "Blank Panel on Refresh" Defect & Solution

A critical failure mode in earlier versions occurred when users clicked the **Refresh** button on a cloud storage panel: if a transient network hiccup occurred, the file panel was completely wiped blank.

#### Root Cause Analysis
1. User clicked Refresh.
2. `FileSystemModel.refresh()` invoked `CloudVFSAdapter.ls()`.
3. The underlying network driver experienced a temporary timeout or token refresh delay, returning `[]` and setting `driver.last_error`.
4. `CloudVFSAdapter.ls()` previously treated `[]` as a legitimate empty folder and returned an empty list to `FileSystemModel`.
5. `FileSystemModel` cleared all internal entries, displaying a blank window.

#### Non-Destructive Error Propagation Architecture
`CloudVFSAdapter` and `FileSystemModel` were redesigned to enforce explicit exception propagation:

```python
# CloudVFSAdapter.ls()
def ls(self, path: str, detail: bool = True, **kwargs: Any) -> list[Any]:
    entries = self.driver.listdir(path)
    if not entries and getattr(self.driver, "last_error", ""):
        err = self.driver.last_error
        raise OSError(f"Failed to list directory '{path}': {err}")
    ...
```

When an `OSError` is raised, `FileSystemModel` catches the exception, fires the `load_error` signal to display a status bar alert, and **preserves existing panel entries without modification**.

### 6.2 Granular Cache Invalidation

`invalidate_cache(dir_path)` provides scoped cache eviction:
- Invoking refresh on `/Photos` clears only `_dir_entries_cache["/Photos"]` and keys in `_path_cache` prefixed with `/Photos/`.
- Unrelated subtrees remain cached, minimizing cloud API quota consumption.
- File creation, deletion, or renaming operations automatically invalidate the immediate parent folder, ensuring instant UI reflection without full-tree re-indexing.

---

## 7. Concurrency & Threading Model

Cloud I/O operations must never execute on the Qt main GUI thread.

```
┌─────────────────────────────────────────────────────────────┐
│ Qt Main Thread (GUI & Event Loop)                          │
│   ├── User input handling & keyboard shortcuts             │
│   ├── Instant model updates & status bar notifications     │
│   └── Dispatches background tasks                           │
└──────────────────────────────┬──────────────────────────────┘
                               │ QThread.start()
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Background Worker Thread (ConcurrentTransferManager)        │
│   ├── Socket streaming (download / upload)                  │
│   ├── Periodic progress updates: worker.progress.emit(...)  │
│   ├── Chunked session management                            │
│   └── Cancels cleanly via worker.abort_requested            │
└─────────────────────────────────────────────────────────────┘
```

### 7.1 Thread-Safe Session Pooling

`VFSSessionCache` employs double-checked locking around driver creation to prevent race conditions when both left and right file panels navigate to the same cloud account simultaneously:

```python
with self._lock:
    if key in self._sessions and self._sessions[key].is_connected:
        return self._sessions[key]

# Establish connection outside lock to avoid blocking concurrent reads
driver = create_driver(url_obj, **kwargs)
if driver and driver.connect():
    with self._lock:
        if key in self._sessions and self._sessions[key].is_connected:
            driver.close()
            return self._sessions[key]
        self._sessions[key] = driver
        return driver
```

---

## 8. User Experience & Internationalization (i18n)

### 8.1 Step-by-Step Interactive Tooltips

Due to cloud provider restrictions on default third-party app verification, users configuring personal OAuth credentials receive comprehensive, step-by-step guidance directly within dialog tooltips:

```
┌──────────────────────────────────────────────────────────────────┐
│ Google Cloud Console Credentials Setup:                          │
│ 1. Open Google Cloud Console -> APIs & Services -> Credentials   │
│ 2. Ensure Google Drive API is enabled in your project            │
│ 3. Click Create Credentials -> OAuth client ID                   │
│ 4. Choose Application type: Desktop app                          │
│ 5. Copy the generated Client ID and Client Secret into ATBCmder  │
│ 6. Click 'Authorize / Re-authorize' to complete the connection   │
└──────────────────────────────────────────────────────────────────┘
```

### 8.2 Standardized Terminology

All UI elements, tooltips, and log messages adhere to strict locale conventions across Simplified Chinese (`zh_CN`), Traditional Chinese (`zh_TW`), and English:

| English | Simplified Chinese (`zh_CN`) | Traditional Chinese (`zh_TW`) |
| :--- | :--- | :--- |
| **Client ID:** | 客户端ID： | 用戶端ID： |
| **Client Secret:** | 客户端密钥： | 用戶端密鑰： |
| **Authorize / Re-authorize** | 授权 / 重新授权 | 授權 / 重新授權 |
| **Authorization Successful** | 授权成功 | 授權成功 |

---

## 9. Verification & Automated Testing Matrix

The cloud storage VFS implementation is validated through comprehensive unit and integration suites:

| Test Suite | File | Coverage Focus |
| :--- | :--- | :--- |
| **Cloud Dialog & Form Tests** | [`test_network_connection_dialog_cloud.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_network_connection_dialog_cloud.py) | Cloud scheme selection, form field adaptation, placeholder detection, tooltip i18n in `zh_CN`/`zh_TW`. |
| **Google Drive VFS Tests** | [`test_gdrive_vfs.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_gdrive_vfs.py) | Path-to-ID resolution, Google Docs export mapping, cache invalidation, and blank-panel refresh protection. |
| **Cloud Auth Tests** | [`test_cloud_auth.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_cloud_auth.py) | Loopback server binding, state validation, browser noise filtering, token exchange, and Keychain storage. |
| **Stream Copy & Transfer Tests** | [`test_network_transfer.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_network_transfer.py) | Direct memory-buffered stream copying, resumable uploads, and cancellation handling. |
| **VFS Manager Adapter Tests** | [`test_vfs_manager.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/tests/test_vfs_manager.py) | `CloudVFSAdapter` error propagation, cache synchronization, and connection eviction. |

---

## 10. Future Extensibility & Roadmap

1. **OneDrive & NextCloud / ownCloud Driver Integration**:
   Reuse `CloudAuthManager` and `VFSSessionCache` architecture to introduce Microsoft Graph (`vfs://onedrive://`) and WebDAV-extended cloud storage.
2. **Selective Offline Sync Cache**:
   Enable background pinned caching of selected cloud folders onto local SSD storage with bi-directional delta synchronization.
3. **Chunked Resumable Downloads**:
   Extend `network_transfer.py` to support HTTP Range requests for interrupted large downloads.
