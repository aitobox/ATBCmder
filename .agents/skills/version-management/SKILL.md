---
name: version-management
description: Use when bumping or inspecting ATBCmder project version, release notes, packaging scripts, and config files
---

# Version Management

## Overview
Unified workflow and tool for inspecting, setting, and bumping the ATBCmder application version across all config files, multilingual release notes, packaging scripts, and XML settings with automated Git commit summarization and dynamic discovery.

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
1. `src/atbcmder/resources/release/ReleaseNote_*.md` (Dynamic discovery of all active locale files: `zh_CN`, `zh_TW`, `ja`, `ko`, `de`, `fr`, `ru`, `es`, `en`): `CurrentVersion: <version>` line and prepends reverse-chronological header with formatted git commit notes.
2. `pyproject.toml` (`version = "..."`)
3. `scripts/build_app_dmg.sh` (`APP_VERSION="..."`)
4. `scripts/build_app_nuitka_for_store.sh` (`APP_VERSION="..."`)
5. `scripts/build_app_nuitka.sh` (`--macos-app-version="..."`)
6. `src/atbcmder/resources/default_config.xml` (header comment & `<CONFIG app_version="...">`)
7. `src/atbcmder/resources/test_config.xml` (header comment)
8. `src/atbcmder/resources/default_favtab.xml` (`<CONFIG app_version="...">`)
9. `src/atbcmder/resources/default_hotlist.xml` (`<CONFIG app_version="...">`)
10. `src/atbcmder/resources/default_llm.xml` (`<CONFIG app_version="...">`)
11. `src/atbcmder/resources/default_vfs.xml` (`<VFSCONFIG app_version="...">`)

## Multilingual Release Notes Workflow & Localization Checklist

When executing a version bump:

1. **Execute Bump / Set Version**:
   Run `python scripts/manage_version.py --bump <type>` (or `python scripts/manage_version.py <version>`).
   `manage_version.py` dynamically scans all `ReleaseNote_*.md` in `src/atbcmder/resources/release/` and injects the new version section header `## <version> (YYYY-MM-DD)` containing git commit bullet points.

2. **Multilingual Review & Localization**:
   Inspect each active language file in `src/atbcmder/resources/release/` and localize / polish the generated release notes:
   - [ ] `ReleaseNote_zh_CN.md` (Simplified Chinese / 简体中文) - Review and translate release highlights.
   - [ ] `ReleaseNote_zh_TW.md` (Traditional Chinese / 繁體中文) - Localize terminology and phrasing.
   - [ ] `ReleaseNote_ja.md` (Japanese / 日本語) - Translate notes into natural Japanese.
   - [ ] `ReleaseNote_ko.md` (Korean / 한국어) - Translate notes into natural Korean.
   - [ ] `ReleaseNote_de.md` (German / Deutsch) - Translate and format notes.
   - [ ] `ReleaseNote_fr.md` (French / Français) - Translate and format notes.
   - [ ] `ReleaseNote_ru.md` (Russian / Русский) - Translate and format notes.
   - [ ] `ReleaseNote_es.md` (Spanish / Español) - Translate and format notes.
   - [ ] `ReleaseNote_en.md` (English) - Ensure primary release bullet points are accurate and clean.

3. **Verify Version Consistency**:
   Run status check:
   ```bash
   PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py --show
   ```
   Ensure all targets show the identical target version with no inconsistencies.

4. **Run Verification Tests**:
   Execute the version management and release notes test suite:
   ```bash
   PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_version_manager.py tests/test_manage_version.py tests/test_release_notes_dialog.py tests/test_release_notes_startup.py -v
   ```

5. **Commit Changes**:
   Commit the synchronized version files and localized release notes to Git.
