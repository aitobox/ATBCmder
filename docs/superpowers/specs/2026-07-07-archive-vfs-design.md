# Archive Virtual File System (VFS) Design Specification

## Overview
This feature extends the file panels to treat archive files (`.zip`, `.tar`, `.tar.gz`, `.7z`) as Virtual File Systems (VFS). Users can navigate into an archive file just like a normal directory and perform standard file operations (View, Copy, Move, Delete) on the files inside.

## 1. VFS Path and State Design
- **Path Schema:** The system will use a `vfs://` schema prefix to distinguish archive browsing from physical filesystem browsing. 
  - Format: `vfs://[physical_archive_path]/[internal_archive_path]`
  - Example: `vfs:///Users/brainzhang/test.zip/inner_folder/`
- **Model Modifications:** `FileSystemModel` will parse the `current_path`. If it starts with `vfs://`, it will:
  1. Extract the physical archive path and the internal directory path.
  2. Use `ArchiveDriver.get_members()` to fetch the flat list of all members.
  3. Filter and group the flat list to generate a virtual directory tree for the requested internal path.
  4. Populate the `FileEntry` objects with the virtual metadata (size, time, type).
- **Navigation:**
  - Pressing `Enter` on an archive file switches the panel into VFS mode by updating `current_path` to the `vfs://` format.
  - Pressing `Enter` on a `..` entry at the VFS root (`/`) exits VFS mode and returns to the physical directory, selecting the archive file.

## 2. Viewing and Executing Internal Files
- **Action:** When a user presses `Enter` on a file *inside* the VFS.
- **Mechanism:**
  - The file is extracted to a temporary folder (`/tmp/doublecmd_vfs_temp/`).
  - The system calls `QDesktopServices.openUrl(QUrl.fromLocalFile(temp_path))` to open it with the default macOS application.

## 3. Copying / Extracting Out
- **Action:** Copying or moving files/folders from a VFS panel to a physical panel.
- **Mechanism:**
  - This translates directly to an extraction operation.
  - Uses the existing `ExtractWorker`. The source paths will be the internal VFS paths, and the destination will be the physical panel's `current_path`.

## 4. Modifying the Archive (Delete, Copy-In) & Repack Engine
- **Action:** Deleting a file inside the VFS, or pasting a physical file into the VFS.
- **Physical Constraints:** Formats like `.tar` and `.7z` do not support efficient random-access deletion or appending.
- **Repack Engine (`RepackWorker`):**
  To support modifications across all archive formats universally, a `RepackWorker` will be implemented:
  1. Extract the entire archive to a secure temporary directory.
  2. Apply the requested modifications (delete target files, or copy in new files).
  3. Re-compress the temporary directory into a new archive file.
  4. Replace the original archive file with the new one.
- **Large File Warning (User Configuration):**
  - Repacking large archives is computationally expensive.
  - A new configuration key will be added to `doublecmd.xml`: `<ArchiveRepackWarningMB>100</ArchiveRepackWarningMB>`.
  - Before triggering `RepackWorker`, the size of the physical archive is checked.
  - If `size > ArchiveRepackWarningMB * 1024 * 1024`, a `QMessageBox` is shown: "Modifying this archive requires re-packing the entire file, which may take a long time. Do you wish to continue?"
  - Only proceed if the user clicks "Yes".

## 5. Security & Error Handling
- **Path Traversal:** Ensure all VFS paths are strictly sanitized to prevent `../` attacks escaping the virtual root.
- **Disk Space:** Check if sufficient disk space is available in `/tmp` before extracting large archives for repacking.
- **Atomicity:** When repacking, compress to a temporary file first, then use `os.replace()` to overwrite the original archive to prevent data corruption if the process is interrupted.
