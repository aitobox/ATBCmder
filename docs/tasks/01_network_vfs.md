# Task: Network VFS (FTP, SFTP, Samba, WebDAV)

## Overview

Implement virtual filesystem drivers for remote network protocols, allowing users to browse and manipulate files on remote servers directly within the file panels — just like a local directory.

## Status

🔴 HIGH Priority | Not Started

## Requirements

### Functional
1. **SFTP (SSH)** — browse remote directories, copy/move/delete/rename remote files, resume interrupted transfers, key-based + password auth, port config, known_hosts management
2. **FTP/FTPS** — anonymous + credential auth, explicit/implicit TLS, passive/active mode, unicode filename support
3. **Samba/CIFS** — browse Windows/Samba shares, NTLM auth, workgroup/domain support
4. **WebDAV/HTTPS** — Basic/Digest auth, SSL verification toggle, file locking
5. **Google Drive** — OAuth2 flow, file/folder CRUD, shared drives support
6. **Connection Manager** — save/edit/delete connections with all parameters (host, port, user, auth method, remote path, label)
7. **Connection Tree** — in a "Network" sidebar section (like Pascal's `NET`), grouped by protocol
8. **Mount as VFS** — URLs like `vfs://sftp@my-server/home/user/` for seamless panel navigation
9. **Background Transfers** — large file operations run in background with progress
10. **Reconnect** — auto-reconnect on timeout with configurable retry
11. **Path Autocomplete** — remote path completion with cached directory listing

### Non-Functional
- Async I/O — never block the UI during network operations
- Timeout handling — configurable connect/idle timeouts per connection
- Error reporting — clear error messages for auth failures, DNS, timeouts, permissions
- Credential security — passwords stored encrypted (keyring/system credential store)
- Pagination — handle directories with 10,000+ entries

## Architecture

### New Modules

```
src/atbcmder/vfs/
├── __init__.py
├── base_network.py          # Base class with common retry/timeout/auth logic
├── sftp_vfs.py              # paramiko-based SFTP driver
├── ftp_vfs.py               # ftplib-based FTP/FTPS driver
├── samba_vfs.py             # smbprotocol-based Samba/CIFS driver
├── webdav_vfs.py            # easywebdav/requests-based WebDAV driver
├── gdrive_vfs.py            # google-api-python-client-based GDrive driver
├── connection_manager.py    # CRUD for saved connections (JSON/YAML config)
└── network_sidebar.py       # Qt tree widget listing saved connections

src/atbcmder/ui/
├── network_connection_dialog.py  # New/Edit connection dialog
└── network_transfer_dialog.py    # Transfer progress overlay
```

### Integration Points

- `vfs/__init__.py` — register network VFS drivers alongside existing archive VFS
- `directory_loader.py` — detect `vfs://` schemes for network protocols
- `main_window.py` — add "Network" section to sidebar (similar to Drives list)
- `file_ops.py` — route copy/move operations through VFS-aware transfer engine

## Implementation Plan

### Phase 1: Foundation (2-3 sessions)
1. Design `BaseNetworkVFS` abstract class with common interface (listdir, stat, getfile, putfile, delete, mkdir, rename, close)
2. Implement `ConnectionManager` with config save/load
3. Add `vfs://sftp://...` / `vfs://ftp://...` etc. URL parsing to `navigate_to()`
4. Add `dialog_helpers.py` — common connection form fields (host, port, user, password, path)

### Phase 2: SFTP + FTP (2-3 sessions)
5. Implement `SFTPVFS` using `paramiko`
6. Implement `FTPVFS` using `ftplib`
7. Add connection test button in dialog
8. Add background transfer thread for large files

### Phase 3: Samba + WebDAV (2 sessions)
9. Implement `SambaVFS` using `smbprotocol`
10. Implement `WebDAVVFS`

### Phase 4: Google Drive (1-2 sessions)
11. Implement `GDriveVFS` with OAuth2 flow
12. Add token storage/refresh

### Phase 5: UI Polish (1 session)
13. Network sidebar panel
14. Connection management CRUD
15. Disconnect / reconnect actions

## Dependencies

- `paramiko` — SFTP (already may be in environment)
- `smbprotocol` — Samba/CIFS (new dependency)
- `google-auth-oauthlib`, `google-api-python-client` — GDrive (new)
- `requests` — WebDAV (likely present)

## Files Affected

- `src/atbcmder/vfs/` — new directory with network drivers
- `src/atbcmder/vfs/__init__.py` — register drivers
- `src/atbcmder/core/directory_loader.py` — VFS URL routing
- `src/atbcmder/core/file_ops.py` — cross-VFS transfers
- `src/atbcmder/ui/main_window.py` — network sidebar
- `src/atbcmder/ui/file_panel.py` — VFS-aware path handling

## Testing

- Unit tests for URL parsing (various protocol/auth/path combinations)
- Unit tests for VFS base class error handling
- Mock-based tests for each protocol driver
- Integration test with a local SFTP/FTP server (Docker)
- Connection manager CRUD tests
