# Implementation Plan: Fix Garbled Chinese Filenames in Archive Operations

## Task Decomposition

### Task 1: Encoding Helper Functions in `src/atbcmder/core/archive_drivers.py`
- Implement `parse_unicode_path_extra(extra_bytes: bytes, standard_filename_bytes: bytes) -> str | None`.
- Implement `decode_zip_filename(info: zipfile.ZipInfo) -> str`.
- Implement `decode_tar_filename(name: str) -> str`.

### Task 2: Update `ZipDriver` and `TarDriver` in `src/atbcmder/core/archive_drivers.py`
- Update `ZipDriver.get_members` to decode each member's filename using `decode_zip_filename(info)` and synchronize `info.filename`.
- Update `ZipDriver.extract_member` to properly handle directory creation, UTF-8 symlink target decoding and extraction, and streaming extraction of regular files to `os.path.join(dest, member.name)`.
- Update `ZipDriver.add_file` to set Bit 11 (`0x800`) on `zinfo.flag_bits` when `arcname` contains non-ASCII characters, and write symlink targets as UTF-8 encoded bytes.
- Update `TarDriver.__init__` to open with `encoding="utf-8", errors="surrogateescape"`.
- Update `TarDriver.get_members` to decode member names via `decode_tar_filename`.
- Update `TarDriver.extract_member` to synchronize `info.name = member.name` before calling `self.arc.extract`.

### Task 3: Update `ArchiveInspectorPanel` in `src/atbcmder/ui/universal_viewer/archive_panel.py`
- Import `decode_zip_filename` and `decode_tar_filename` from `atbcmder.core.archive_drivers`.
- Update `_load_zip` to decode `info.filename` with `decode_zip_filename(info)`.
- Update `_load_tar` to open with `encoding="utf-8", errors="surrogateescape"` and decode `member.name` with `decode_tar_filename`.

### Task 4: Comprehensive Test Suite in `tests/test_archive_drivers.py` and `tests/test_archive_dlg.py`
- Test `decode_zip_filename` with UTF-8 flag, GB18030 without flag, Info-ZIP 0x7075 extra field, UTF-8 without flag.
- Test `ZipDriver` writing and reading Chinese files, large files ($\ge 1\text{MB}$), and symlinks.
- Test `ZipDriver` extraction of nested Chinese directory structures and files.
- Test `TarDriver` reading and extracting legacy GBK and standard UTF-8 archives.
- Test `ArchiveInspectorPanel` loading Chinese ZIP and TAR archives.
- Run full pytest test suite and ensure zero regressions.

---

## Autonomous Execution Rationale
- High confidence (>= 90%) in standard ZIP/TAR specifications and test requirements. Proceed autonomously to execution phase.
