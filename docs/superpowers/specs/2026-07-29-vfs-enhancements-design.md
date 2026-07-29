# VFS Network Connection Enhancements Design

## Background

The ATBCmder application supports network VFS connections (SFTP, FTP, SMB, WebDAV).
This design addresses several user-reported issues:

1. **Persistence**: Connection configs are embedded in `atbcmder.xml` as a JSON blob — they should live in a dedicated `atbvfs.xml` file.
2. **File viewing**: Activating (pressing Enter on) a remote file in the panel fails silently because `_open_file()` has no VFS handling.
3. **File deletion**: `DeleteWorker` uses local filesystem APIs; `vfs://` paths are silently ignored.
4. **Hidden files**: `_load_network_vfs()` doesn't apply the `show_hidden` filter.

Both SFTP and FTP share the same code paths for issues 2–4.

---

## Part 1: atbvfs.xml Persistence Layer

### New module: `src/atbcmder/vfs/vfs_config.py`

- Reads/writes `atbvfs.xml` in the same directory as `atbcmder.xml`
- Uses same `dict_to_xml / xml_to_dict` helpers for consistent XML style
- Passwords never stored in XML; keychain integration unchanged
- One-time migration from old `Config("network","connections")` JSON blob on first load
- `ConnectionManager` updated to use `VFSConfig` instead of `Config`

**XML structure**:
```xml
<?xml version="1.0" encoding="utf-8"?>
<VFSCONFIG>
  <connections>
    <Item>
      <label Value="My SFTP"/>
      <scheme Value="sftp"/>
      <host Value="192.168.100.159"/>
      <port Value="22"/>
      <user Value="root"/>
      <remote_path Value="/"/>
      <save_password Value="false"/>
      <timeout Value="30"/>
      <passive_mode Value="true"/>
      <private_key Value=""/>
    </Item>
  </connections>
</VFSCONFIG>
```

---

## Part 2: VFS File Viewing (SFTP / FTP)

### Change: `src/atbcmder/ui/main_window.py` - `_open_file()`

- Detect `vfs://` + embedded scheme at top of `_open_file()` -> delegate to `_open_vfs_file()`
- `_open_vfs_file(vfs_path)`:
  1. Parse URI with `parse_vfs_url()` to extract scheme + remote_path
  2. Get driver via `VFSSessionCache.get_or_connect()`
  3. Create temp file with `tempfile.NamedTemporaryFile(suffix=ext, delete=False)`
  4. `driver.download(remote_path, tmp_path)` (blocking with wait cursor)
  5. Call existing `_open_file(tmp_path)` with local temp path

**Error handling**: `QMessageBox.critical` on driver unavailable or download failure.

---

## Part 3: VFS File Deletion (SFTP / FTP)

### Change: `src/atbcmder/ui/main_window.py` - `cmd_Delete()`

Split sources before creating worker:

- Local paths: existing `DeleteWorker` unchanged
- VFS paths: new `VFSDeleteWorker` (QThread)

### New class: `VFSDeleteWorker` (in `src/atbcmder/core/file_ops.py`)

- Groups paths by connection base URI
- Gets driver via `VFSSessionCache.get_or_connect()`
- For each path:
  - `driver.remove(remote_path)` for files
  - Recursive: list dir -> delete children -> `driver.rmdir(dir)` for directories
- Emits `progress(name, i, total)` and `finished(success, message)`
- Confirmation dialog notes "permanent deletion (no trash for network volumes)"

---

## Part 4: VFS Hidden File Filtering

### Change: `src/atbcmder/core/fs_model.py` - `DirectoryLoader._load_network_vfs()`

Add filter after getting remote entries:

```python
for rentry in remote_entries:
    if not self._show_hidden and rentry.is_hidden:
        continue   # skip dot-files when show_hidden is False
    # ... existing FileEntry creation ...
```

`RemoteEntry.is_hidden` is already defined as `name.startswith(".")` in `base_network.py`.

---

## Files Affected

| File | Change |
|------|--------|
| `src/atbcmder/vfs/vfs_config.py` | NEW - XML persistence for VFS connections |
| `src/atbcmder/vfs/connection_manager.py` | Use `VFSConfig` instead of `Config` |
| `src/atbcmder/ui/main_window.py` | VFS file view + VFS delete split |
| `src/atbcmder/core/file_ops.py` | `VFSDeleteWorker` class |
| `src/atbcmder/core/fs_model.py` | Hidden file filter in `_load_network_vfs` |
| `tests/test_vfs_config.py` | NEW - Unit tests for VFSConfig |

---

## Verification Plan

### Automated Tests
```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -v
```

### Manual Verification
1. Add SFTP connection; verify `atbvfs.xml` created in config dir
2. Restart app; verify connection reloads from `atbvfs.xml`
3. Connect to SFTP; toggle "Show Hidden" -> hidden files appear/disappear
4. Press Enter on a remote text file -> opens in viewer
5. Delete a remote file -> confirm dialog; verify deleted on server
6. Repeat steps 3-5 for FTP
