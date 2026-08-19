# Multi-language Release Notes Architecture Design

## Executive Summary
This design specification defines the architecture, dynamic file discovery mechanism, hierarchical fallback strategy, automated version management synchronization, and test verification for supporting multi-language Release Notes in ATBCmder.

## Background & Problem Statement
Currently, ATBCmder provides Release Notes in only two languages (`ReleaseNote_en.md` and `ReleaseNote_zh_CN.md`) located in `src/atbcmder/resources/release/`. Although the application supports over 30 UI locales, users switching to other languages (such as Japanese, German, French, Russian, Spanish, Traditional Chinese, etc.) always see the English release notes by default. Additionally, `scripts/manage_version.py` previously hardcoded only English and Simplified Chinese targets.

## Core Requirements & Goals
1. **Dynamic File Discovery**: Completely decouple language additions from source code. Any file matching `src/atbcmder/resources/release/ReleaseNote_<lang>.md` must be automatically recognized and parsed at runtime.
2. **Robust Multi-tier Fallback**: When a user's exact UI language release note is unavailable, resolve through:
   - Exact locale match (e.g. `zh_TW`, `pt_BR`)
   - Base language match (e.g. `pt_BR` -> `pt`)
   - Chinese regional fallback (e.g. `zh_HK`, `zh_MO` -> `zh_CN`)
   - Global fallback to `en` (`ReleaseNote_en.md`)
   - Safe fallback to any available release note or empty text (preventing crashes).
3. **Automated Version Management**: `scripts/manage_version.py` dynamically scans all existing `ReleaseNote_*.md` files, synchronizes their `CurrentVersion: <ver>` headers, and inserts reverse-chronological version entries.
4. **Agent Skill Workflow Integration**: Update `.agents/skills/version-management/SKILL.md` to guide multi-language release note localization during version releases.
5. **Initial Language Asset Rollout**: Initialize 7 new mainstream language release notes (`zh_TW`, `ja`, `ko`, `de`, `fr`, `ru`, `es`), providing 9 total supported language versions (`en`, `zh_CN`, `zh_TW`, `ja`, `ko`, `de`, `fr`, `ru`, `es`).

---

## Architecture & Module Design

### 1. Runtime Version Manager (`src/atbcmder/core/version_manager.py`)

#### 1.1 Dynamic Discovery & Path Resolution
```python
def _get_release_dir() -> Path:
    return Path(__file__).parent.parent / "resources" / "release"

def _get_note_path(lang: str = "en") -> Path:
    release_dir = _get_release_dir()
    if not release_dir.exists():
        return release_dir / "ReleaseNote_en.md"

    # Step 1: Exact match (e.g., 'zh_TW', 'pt_BR', 'en')
    target = release_dir / f"ReleaseNote_{lang}.md"
    if target.is_file():
        return target

    # Step 2: Base language match (e.g. 'pt_BR' -> 'pt', 'sr@latin' -> 'sr')
    base_lang = lang.split("_")[0].split("@")[0].split("-")[0]
    if base_lang and base_lang != lang:
        base_target = release_dir / f"ReleaseNote_{base_lang}.md"
        if base_target.is_file():
            return base_target

    # Step 3: Chinese family fallback (e.g. 'zh_HK', 'zh_MO' -> 'zh_CN')
    if base_lang == "zh":
        zh_cn_target = release_dir / "ReleaseNote_zh_CN.md"
        if zh_cn_target.is_file():
            return zh_cn_target

    # Step 4: Default English fallback
    en_target = release_dir / "ReleaseNote_en.md"
    if en_target.is_file():
        return en_target

    # Step 5: Defensive fallback: return first existing ReleaseNote_*.md or default path
    existing_notes = sorted(release_dir.glob("ReleaseNote_*.md"))
    if existing_notes:
        return existing_notes[0]

    return en_target
```

#### 1.2 Language Discovery API
```python
def list_supported_release_note_languages() -> list[str]:
    """Scan the release resource directory and return sorted list of supported language codes."""
    release_dir = _get_release_dir()
    if not release_dir.exists():
        return ["en"]
    langs = []
    for p in release_dir.glob("ReleaseNote_*.md"):
        m = re.match(r"^ReleaseNote_(.+)\.md$", p.name)
        if m:
            langs.append(m.group(1))
    return sorted(langs) if langs else ["en"]
```

#### 1.3 Public APIs (100% Backward Compatible)
- `get_current_version() -> str`
- `get_release_notes(version: str) -> str`
- `get_incremental_release_notes(from_version, target_version) -> str`
- `get_all_release_notes() -> str`
All query `_read_notes_text(current_language())`, seamlessly presenting the localized release note to `ReleaseNotesDialog` / `WhatsNewDialog`.

---

### 2. Version Management Script (`scripts/manage_version.py`)

#### 2.1 Dynamic Target Registration
In `VersionManager._default_targets()`:
```python
release_dir = self.root_dir / "src/atbcmder/resources/release"
targets = []

# Dynamically discover all ReleaseNote_*.md files
if release_dir.exists():
    for note_path in sorted(release_dir.glob("ReleaseNote_*.md")):
        m = re.match(r"^ReleaseNote_(.+)\.md$", note_path.name)
        lang_code = m.group(1) if m else note_path.stem
        targets.append(
            VersionTarget(
                note_path,
                f"ReleaseNote ({lang_code})",
                r"^CurrentVersion:\s*([^\s]+)",
                "CurrentVersion: {version}",
                custom_update=self.update_release_note_header,
            )
        )

# Append remaining config/packaging targets (pyproject.toml, build scripts, xml configs)
targets.extend([
    VersionTarget(self.root_dir / "pyproject.toml", "pyproject.toml", ...),
    ...
])
```

#### 2.2 Header Insertion Mechanism
`update_release_note_header(path, new_version, dry_run)` inserts `## {new_version} ({today})` before the first header or below `Release Note:\n===========` in every discovered release note file.

---

### 3. Agent Skill Guidelines (`.agents/skills/version-management/SKILL.md`)

Update skill documentation to outline:
1. `python scripts/manage_version.py <version>` bumps all discovered `ReleaseNote_*.md` files.
2. Review and localize the generated release note section in each active `ReleaseNote_<lang>.md` (e.g. Chinese, Traditional Chinese, Japanese, Korean, German, French, Russian, Spanish, English).
3. Run verification tests: `pytest tests/test_manage_version.py tests/test_version_manager.py`.
4. Commit changes to Git.

---

### 4. Initial Language Files Rollout

Create the following files in `src/atbcmder/resources/release/` initialized to version `1.5.0` with full historical release notes:
- `ReleaseNote_en.md` (existing)
- `ReleaseNote_zh_CN.md` (existing)
- `ReleaseNote_zh_TW.md` (Traditional Chinese)
- `ReleaseNote_ja.md` (Japanese)
- `ReleaseNote_ko.md` (Korean)
- `ReleaseNote_de.md` (German)
- `ReleaseNote_fr.md` (French)
- `ReleaseNote_ru.md` (Russian)
- `ReleaseNote_es.md` (Spanish)

---

## Verification & Testing Strategy

### 1. Unit Tests (`tests/test_version_manager.py`)
- Test exact match resolution for `en`, `zh_CN`, `zh_TW`, `ja`, `ko`, `de`, `fr`, `ru`, `es`.
- Test multi-tier fallback: `zh_HK` -> `zh_CN`, `pt_BR` -> `en`, `unknown_LOCALE` -> `en`.
- Test `list_supported_release_note_languages()`.
- Test `get_current_version()`, `get_incremental_release_notes()`, and `get_all_release_notes()` under simulated language switches.

### 2. Version Script Tests (`tests/test_manage_version.py`)
- Test dynamic target discovery across all `ReleaseNote_*.md` files.
- Test adding and removing release note files dynamically without code modification.
- Test `set_version` and `bump_semver` atomic consistency across all 9 language files.

### 3. UI & Integration Verification
- Verify `ReleaseNotesDialog` in `tests/test_release_notes_dialog.py` and `tests/test_release_notes_startup.py`.
- Run `PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py --show`.
