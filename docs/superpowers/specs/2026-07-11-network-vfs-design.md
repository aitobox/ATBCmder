# Network VFS Design Spec

## Overview
Implement virtual filesystem (VFS) drivers for remote network protocols (FTP, SFTP, Samba, WebDAV), allowing users to browse and manipulate files on remote servers directly within the file panels. This includes a UI for managing connections, and a background transfer engine for file operations with progress dialogs.

## Architecture & Approach
We will use a **hybrid strategy** (Scheme C):
- **Samba/SMB**: Leverage macOS native `mount_smbfs` to mount the share as a local path. The UI treats it as a local path after mounting.
- **FTP/SFTP/WebDAV**: Use Python-level VFS drivers (`ftplib`, `paramiko`, `webdavclient3`) expanding upon the existing `vfs/` structure. `DirectoryLoader` will intercept these `vfs://` paths and route them to the respective drivers.

### 1. VFS Driver Layer & Core Integration
- **Drivers**:
  - `FTPVFS` and `SFTPVFS` are already implemented.
  - `WebDAVVFS` will be fully implemented using `webdavclient3`.
  - `SambaMounter` will be a standalone utility to call macOS `mount_smbfs` and handle mounting/unmounting.
- **Session Cache**:
  - Introduce `VFSSessionCache`, a singleton to keep connections alive and reuse them across navigations (key: `scheme://user@host:port`).
  - Handles automatic reconnection on dead sessions.
- **Routing**:
  - `DirectoryLoader._load()` will parse the requested path.
  - If `vfs://sftp://`, `vfs://ftp://`, `vfs://webdav://`, it queries `VFSSessionCache` and calls `listdir()`.
  - If `smb://`, it routes to `SambaMounter.ensure_mounted()`, gets the local `/Volumes/` path, and falls back to standard `os.scandir`.
- **Transfer Engine**:
  - A `NetworkTransferWorker` (QThread) will handle uploading and downloading, firing `progress(bytes_done, bytes_total)` signals.
  - `file_ops.py` (F5/F6) will detect `vfs://` paths and invoke this worker instead of standard `shutil` local copies.

### 2. UI Components
- **Network Sidebar (`NetworkSidebar`)**:
  - Embedded below the existing Drives widget on the left/right sides (or an expandable section).
  - Displays saved connections grouped by protocol.
  - Single click connects and navigates. Right-click context menu (Edit/Delete).
- **Connection Dialog (`NetworkConnectionDialog`)**:
  - For adding/editing connections.
  - Fields: Label, Protocol, Host, Port, User, Password, Remote Path, Private Key (SFTP).
  - "Test Connection" button for immediate validation.
  - "Remember Password" checkbox (integrates with macOS Keychain via Python `keyring`).
- **Transfer Dialog (`NetworkTransferDialog`)**:
  - Progress bar, speed, ETA.
  - "Background" button (minimizes to status bar).
  - "Pause/Resume" for supported protocols, and "Cancel".

### 3. Error Handling & Security
- **Security**: Passwords are never saved to the XML configuration files. They are saved in the macOS Keychain using `keyring` if the user opts in.
- **Resilience**: 30s timeouts on connections. `DirectoryLoader` and `NetworkTransferWorker` fail gracefully with error messages rather than crashing the UI.

### 4. Testing Strategy
- **File Location**: All temporary/test files generated during test execution will be strictly isolated in `src/atbcmder/tests/` (e.g. `tmp_path` fixtures).
- **Unit Tests**:
  - Parsing VFS URLs and testing `ConnectionManager` persistence.
  - Testing `SambaMounter` parsing of `mount_smbfs` output via mock subprocesses.
- **Integration/Mock Tests**:
  - Mock `paramiko`/`ftplib`/`webdavclient3` to simulate connections.
  - QtBot tests for UI components (`NetworkConnectionDialog`).

## Self-Review Checklist
- [x] Are there any "TBD", "TODO", incomplete sections, or vague requirements? -> Fixed.
- [x] Do any sections contradict each other? Does the architecture match the feature descriptions? -> Yes, hybrid approach is consistent.
- [x] Is this focused enough for a single implementation plan? -> Yes, it is a self-contained feature, though it may take a few sessions.
- [x] Could any requirement be interpreted two different ways? -> Clarified that Samba is via `mount_smbfs` exclusively.
