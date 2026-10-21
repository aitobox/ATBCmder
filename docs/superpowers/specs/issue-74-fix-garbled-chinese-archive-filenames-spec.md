# Technical Specification: Fix Garbled Chinese Filenames in Archive Compression/Decompression

## Overview
When compressing, decompressing, previewing, and navigating archives containing Chinese or other non-ASCII CJK characters, filenames often become garbled (mojibake). This occurs because archives (notably ZIP created by Windows Explorer or older tools) often lack Bit 11 (`0x800` UTF-8 flag), causing Python standard `zipfile` to default to CP437 decoding. Additionally, Info-ZIP Unicode Path Extra Field (`0x7075`) is not parsed, and extraction targets are bound to internal raw names rather than decoded unicode names.

This specification outlines the technical design to comprehensively resolve garbled filenames across all archive operations in ATBCmder.

---

## 90% Confidence Autonomous Decision
- Rationale: The requirements in Issue #74 are explicit, standard-compliant (APPNOTE.TXT, Info-ZIP specification), and follow strict encoding fallback heuristics (`utf-8` -> `gb18030` -> `big5` -> `shift_jis` -> `cp437`). All test environments and affected modules are identified. Confidence >= 90%.

---

## Problem & Root Cause Breakdown

1. **ZIP Decoding (`ZipDriver` & `ArchiveInspectorPanel`)**:
   - `info.flag_bits & 0x800 == 0`: Python's `zipfile` decodes with `cp437`.
   - Missing parser for Info-ZIP Unicode Path Extra Field (`0x7075`).
   - Missing fallback heuristics to decode raw byte stream using `utf-8` -> `gb18030` -> `big5` -> `shift_jis` -> `cp437`.
2. **ZIP Member Extraction (`ZipDriver.extract_member`)**:
   - Calling `zipfile.ZipFile.extract(info, dest)` relies on `info.filename`. If `info.filename` contains CP437 mojibake or is renamed, files are extracted to the wrong path.
   - Directory entries in ZIP archives require directory creation, while regular files should be extracted via streaming to the resolved `os.path.join(dest, member.name)`.
   - Symlinks with non-ASCII targets must be properly decoded as UTF-8.
3. **ZIP Writing (`ZipDriver.add_file`)**:
   - Explicitly ensure Bit 11 (`0x800`) is set for entries containing non-ASCII characters across small files, large streaming files ($\ge 1\text{MB}$), and symlinks.
   - Non-ASCII symlink targets must be written as UTF-8 encoded bytes.
4. **TAR Decoding & Extraction (`TarDriver` & `ArchiveInspectorPanel`)**:
   - Open TAR archives with `encoding="utf-8", errors="surrogateescape"`.
   - For members containing non-UTF-8 characters escaped as surrogates, recover raw bytes and decode with fallback priority (`utf-8` -> `gb18030` -> `big5` -> `shift_jis`).
   - Pass updated `info.name` during extraction.
5. **Universal Viewer Integration (`ArchiveInspectorPanel`)**:
   - Apply `decode_zip_filename` and `decode_tar_filename` in `ArchiveInspectorPanel._load_zip` and `_load_tar`.

---

## Architecture & Interface Contracts

### 1. `archive_drivers.py` Helpers

```python
def parse_unicode_path_extra(extra_bytes: bytes, standard_filename_bytes: bytes) -> str | None:
    """Extract and decode UTF-8 filename from Info-ZIP Unicode Path Extra Field (0x7075)."""

def decode_zip_filename(info: zipfile.ZipInfo) -> str:
    """Accurately decode ZipInfo filename supporting UTF-8, 0x7075 extra field, and fallback heuristics."""

def decode_tar_filename(name: str) -> str:
    """Decode tar filename supporting UTF-8 and surrogate-escaped legacy encodings."""
```

### 2. `ZipDriver` Refinements
- `get_members()`: Uses `decode_zip_filename(info)` to populate `ArchiveMember.name` and updates `info.filename`.
- `extract_member(member, dest)`:
  - If `member.is_dir`: creates directory via `os.makedirs(dest_path, exist_ok=True)`.
  - If symlink: extracts symlink target decoded as UTF-8 and creates symlink at `dest_path`.
  - If regular file: creates parent directory and streams data directly from `self.arc.open(info, "r")` into `dest_path`. Preserves `mtime` and Unix permissions.
- `add_file(src, arcname, progress_callback)`:
  - Ensures `flag_bits |= 0x800` when `arcname` has non-ASCII characters.
  - Symlink targets written as UTF-8 bytes.

### 3. `TarDriver` Refinements
- `__init__`: `tarfile.open(path, m, encoding="utf-8", errors="surrogateescape")`.
- `get_members()`: Decodes member names via `decode_tar_filename`.
- `extract_member(member, dest)`: Updates `info.name = member.name` before calling `self.arc.extract`.

---

## Verification & Acceptance Criteria
- Full test suite passes: `pytest tests/test_archive_drivers.py tests/test_archive_dlg.py -v`.
- Regression tests for:
  - GBK without 0x800 bit
  - Info-ZIP 0x7075 extra field
  - UTF-8 with and without 0x800 bit
  - Symlink with Chinese target and Chinese name
  - Large file $\ge 1\text{MB}$ streaming packaging
  - Nested Chinese directory structure creation
  - Archive inspector viewer loading Chinese entries
