---
name: version-management
description: Use when bumping or inspecting ATBCmder project version, release notes, packaging scripts, and config files
---

# Version Management

## Overview
Unified workflow and tool for inspecting, setting, and bumping the ATBCmder application version across all config files, release notes, packaging scripts, and XML settings with automated Git commit summarization.

## Triggering Conditions
Use when:
- User asks to bump version, set a new release version, or check version status
- User mentions "bump version", "release version", or "version management"
- Verifying version consistency across all project targets

## Command Operations

Execute using `scripts/manage_version.py` from the project root:

```bash
# Inspect version status across all files
PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py --show

# Bump semantic version (patch / minor / major)
PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py --bump patch
PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py --bump minor
PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py --bump major

# Set explicit version
PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py 1.2.0

# Preview changes without modifying files
PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py --bump patch --dry-run
```

## Synchronized Files & Patterns

Running `manage_version.py` automatically updates:
1. `src/atbcmder/resources/release/ReleaseNote_en.md` (`CurrentVersion` and reverse-chronological header)
2. `src/atbcmder/resources/release/ReleaseNote_zh_CN.md` (`CurrentVersion` and reverse-chronological header)
3. `pyproject.toml` (`version = "..."`)
4. `scripts/build_app_dmg.sh` (`APP_VERSION="..."`)
5. `scripts/build_app_nuitka_for_store.sh` (`APP_VERSION="..."`)
6. `scripts/build_app_nuitka.sh` (`--macos-app-version="..."`)
7. `src/atbcmder/resources/default_config.xml` (header comment & `System/LastVersion` item)
8. `src/atbcmder/resources/test_config.xml` (header comment)

## Workflow Checklist

When executing a version bump:
1. Run `python scripts/manage_version.py --bump <type>` (or specified version).
2. Inspect `ReleaseNote_zh_CN.md` and `ReleaseNote_en.md` to ensure extracted Git commit notes are clear.
3. Run verification tests: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_manage_version.py -v`.
4. Commit version changes to Git.
