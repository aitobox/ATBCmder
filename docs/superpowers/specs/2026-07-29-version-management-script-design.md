# Version Management Script Design Specification

## Overview

This specification details the design for `scripts/manage_version.py`, a unified version management tool for ATBCmder. It provides a single-command solution to inspect, update, and bump the application version across all config files, UI about sources, release notes, packaging scripts, and XML default configurations. It also includes adding usage guidelines to `README.md`.

## Target Version Sources & Files

The version management script inspects and modifies the following 8 locations:

1. **Release Notes (English)**: `src/atbcmder/resources/release/ReleaseNote_en.md`
   - Pattern: `^CurrentVersion:\s*([0-9]+\.[0-9]+\.[0-9]+.*)`
   - Also automatically appends `## <version> (YYYY-MM-DD)` header block if missing.

2. **Release Notes (Chinese)**: `src/atbcmder/resources/release/ReleaseNote_zh_CN.md`
   - Pattern: `^CurrentVersion:\s*([0-9]+\.[0-9]+\.[0-9]+.*)`
   - Also automatically appends `## <version> (YYYY-MM-DD)` header block if missing.

3. **Packaging Configuration**: `pyproject.toml`
   - Pattern: `^version\s*=\s*"([^"]+)"`

4. **Direct Distribution Script**: `scripts/build_app_dmg.sh`
   - Pattern: `^APP_VERSION="([^"]+)"`

5. **Mac App Store Packaging Script**: `scripts/build_app_nuitka_for_store.sh`
   - Pattern: `^APP_VERSION="([^"]+)"`

6. **Nuitka Compilation Script**: `scripts/build_app_nuitka.sh`
   - Pattern: `--macos-app-version="([^"]+)"`

7. **Default XML Config**: `src/atbcmder/resources/default_config.xml`
   - Pattern: `<!-- ATBCmder ([^\s]+) exported`

8. **Test XML Config**: `src/atbcmder/resources/test_config.xml`
   - Pattern: `<!-- ATBCmder ([^\s]+) exported`

*Note: `src/atbcmder/__init__.py` calls `get_current_version()`, which dynamically reads `CurrentVersion:` from `ReleaseNote_*.md`. Therefore, updating `ReleaseNote_*.md` automatically updates `__version__` in runtime UI About dialogs, Main Window startup checks, and dynamic XML saving headers.*

## Command Line Interface (CLI)

```bash
# 1. Show version status across all files (default action if no arguments provided)
python scripts/manage_version.py
python scripts/manage_version.py --show

# 2. Set explicit version across all targets
python scripts/manage_version.py 1.0.2
python scripts/manage_version.py --set 1.0.2

# 3. Bump version (patch / minor / major)
python scripts/manage_version.py --bump patch   # e.g., 1.0.1 -> 1.0.2
python scripts/manage_version.py --bump minor   # e.g., 1.0.1 -> 1.1.0
python scripts/manage_version.py --bump major   # e.g., 1.0.1 -> 2.0.0

# 4. Dry-run preview (combine with --set or --bump)
python scripts/manage_version.py --set 1.0.2 --dry-run
python scripts/manage_version.py --bump patch --dry-run
```

## Architecture & Implementation Details

- **Module Location**: `scripts/manage_version.py`
- **Class Structure**:
  - `VersionTarget`: Dataclass storing file path, description, search regex, replacement format, and custom update hook (for Release Notes).
  - `VersionManager`: Class handling reading, parsing, version bump calculation, updating files, and formatting console output.
- **Console Output**:
  - Clear tabular output displaying: Target File, Detected Version, Status (OK / Mismatch).
  - Highlighting inconsistencies if any file differs from the primary version.
- **Documentation**:
  - Add "Version Management" section to `README.md` explaining CLI usage and targets updated.

## Testing Strategy

Create `tests/test_manage_version.py` with pytest test cases covering:
1. `test_show_versions`: Correctly parses version strings from temporary files.
2. `test_set_version`: Updates all target files accurately.
3. `test_bump_version`: Correctly increments patch, minor, and major versions.
4. `test_release_note_header_addition`: Ensures `## <version> (YYYY-MM-DD)` header is added when setting a new version.
5. `test_dry_run_no_files_modified`: Verifies dry-run mode leaves target files unchanged.
