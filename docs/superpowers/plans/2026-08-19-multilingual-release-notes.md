# Multi-language Release Notes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Support dynamic discovery and hierarchical fallback for multi-language Release Notes across ATBCmder runtime, initialize 7 new mainstream language release notes (`zh_TW`, `ja`, `ko`, `de`, `fr`, `ru`, `es`), and enhance `scripts/manage_version.py` and the version management skill to automatically synchronize all language versions during releases.

**Architecture:** Refactor `src/atbcmder/core/version_manager.py` with dynamic file discovery and multi-tier fallback (`exact` -> `base_lang` -> `zh_family` -> `en` -> `defensive`). Create 7 new release note markdown files. Refactor `scripts/manage_version.py` to dynamically discover all `ReleaseNote_*.md` files and update `.agents/skills/version-management/SKILL.md`.

**Tech Stack:** Python 3.12, PySide6, pytest, gettext, Markdown.

## Global Constraints
- All runtime release note lookups must be completely dynamic; no hardcoded language lists.
- Existing public APIs (`get_current_version`, `get_release_notes`, `get_incremental_release_notes`, `get_all_release_notes`) must maintain 100% backward compatibility.
- Fallback priority order: exact locale (`zh_TW`) -> base language (`pt`) -> Chinese family fallback (`zh_CN`) -> English fallback (`en`) -> defensive fallback (any existing or default).
- `scripts/manage_version.py` must dynamically discover all `ReleaseNote_*.md` files via glob.

---

### Task 1: Core Runtime Multi-language Release Notes Engine

**Files:**
- Modify: `src/atbcmder/core/version_manager.py`
- Test: `tests/test_version_manager.py`

**Interfaces:**
- Produces:
  - `_get_release_dir() -> Path`
  - `_get_note_path(lang: str = "en") -> Path`
  - `list_supported_release_note_languages() -> list[str]`
  - `get_current_version() -> str`
  - `get_release_notes(version: str) -> str`
  - `get_incremental_release_notes(from_version: str | None, target_version: str | None) -> str`
  - `get_all_release_notes() -> str`

- [ ] **Step 1: Write failing tests for fallback and language listing**

Add tests to `tests/test_version_manager.py`:

```python
def test_get_note_path_multi_tier_fallback(monkeypatch, tmp_path):
    from atbcmder.core import version_manager
    
    release_dir = tmp_path / "resources" / "release"
    release_dir.mkdir(parents=True)
    
    en_file = release_dir / "ReleaseNote_en.md"
    en_file.write_text("CurrentVersion: 1.5.0\n\nRelease Note:\n===========\n\n## 1.5.0 (2026-08-17)\n\n- EN note", encoding="utf-8")
    
    zh_cn_file = release_dir / "ReleaseNote_zh_CN.md"
    zh_cn_file.write_text("CurrentVersion: 1.5.0\n\nRelease Note:\n===========\n\n## 1.5.0 (2026-08-17)\n\n- ZH_CN note", encoding="utf-8")
    
    pt_file = release_dir / "ReleaseNote_pt.md"
    pt_file.write_text("CurrentVersion: 1.5.0\n\nRelease Note:\n===========\n\n## 1.5.0 (2026-08-17)\n\n- PT note", encoding="utf-8")

    monkeypatch.setattr(version_manager, "_get_release_dir", lambda: release_dir)

    # 1. Exact match
    assert version_manager._get_note_path("zh_CN").name == "ReleaseNote_zh_CN.md"
    assert version_manager._get_note_path("en").name == "ReleaseNote_en.md"
    assert version_manager._get_note_path("pt").name == "ReleaseNote_pt.md"

    # 2. Base language fallback (pt_BR -> pt)
    assert version_manager._get_note_path("pt_BR").name == "ReleaseNote_pt.md"

    # 3. Chinese family fallback (zh_HK -> zh_CN when zh_HK is missing)
    assert version_manager._get_note_path("zh_HK").name == "ReleaseNote_zh_CN.md"
    assert version_manager._get_note_path("zh_TW").name == "ReleaseNote_zh_CN.md"

    # 4. Unknown locale fallback to en
    assert version_manager._get_note_path("de_DE").name == "ReleaseNote_en.md"
    assert version_manager._get_note_path("ja").name == "ReleaseNote_en.md"


def test_list_supported_release_note_languages(monkeypatch, tmp_path):
    from atbcmder.core import version_manager
    
    release_dir = tmp_path / "resources" / "release"
    release_dir.mkdir(parents=True)
    
    (release_dir / "ReleaseNote_en.md").touch()
    (release_dir / "ReleaseNote_zh_CN.md").touch()
    (release_dir / "ReleaseNote_ja.md").touch()
    (release_dir / "ReleaseNote_de.md").touch()

    monkeypatch.setattr(version_manager, "_get_release_dir", lambda: release_dir)

    langs = version_manager.list_supported_release_note_languages()
    assert langs == ["de", "en", "ja", "zh_CN"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_version_manager.py -k "test_get_note_path_multi_tier_fallback or test_list_supported_release_note_languages" -v`
Expected: FAIL (missing `_get_release_dir` / `list_supported_release_note_languages`).

- [ ] **Step 3: Implement multi-tier fallback and dynamic language listing in `version_manager.py`**

Update `src/atbcmder/core/version_manager.py`:

```python
# src/atbcmder/core/version_manager.py
"""
Version management module.

Parses application version and release notes from the resources directory.
"""
import re
from pathlib import Path
from .i18n import current_language

def _get_release_dir() -> Path:
    return Path(__file__).parent.parent / "resources" / "release"

def _get_note_path(lang: str = "en") -> Path:
    release_dir = _get_release_dir()
    if not release_dir.exists():
        return release_dir / "ReleaseNote_en.md"

    # Step 1: Exact match (e.g. 'zh_CN', 'zh_TW', 'en', 'ja')
    if lang:
        target = release_dir / f"ReleaseNote_{lang}.md"
        if target.is_file():
            return target

        # Step 2: Base language match (e.g. 'pt_BR' -> 'pt', 'sr@latin' -> 'sr', 'zh-CN' -> 'zh')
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

def _read_notes_text(lang: str = "en") -> str:
    try:
        return _get_note_path(lang).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_version_manager.py -v`
Expected: PASS (all tests pass).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/version_manager.py tests/test_version_manager.py
git commit -m "feat(version): add hierarchical fallback and dynamic language discovery to version_manager"
```

---

### Task 2: Initial Multi-language Release Notes Assets

**Files:**
- Create: `src/atbcmder/resources/release/ReleaseNote_zh_TW.md`
- Create: `src/atbcmder/resources/release/ReleaseNote_ja.md`
- Create: `src/atbcmder/resources/release/ReleaseNote_ko.md`
- Create: `src/atbcmder/resources/release/ReleaseNote_de.md`
- Create: `src/atbcmder/resources/release/ReleaseNote_fr.md`
- Create: `src/atbcmder/resources/release/ReleaseNote_ru.md`
- Create: `src/atbcmder/resources/release/ReleaseNote_es.md`
- Test: `tests/test_version_manager.py`

**Interfaces:**
- Consumes: `src/atbcmder/resources/release/ReleaseNote_en.md`, `src/atbcmder/resources/release/ReleaseNote_zh_CN.md`
- Produces: 7 new localized release notes matching version `1.5.0` format.

- [ ] **Step 1: Write failing test verifying all 9 language release note files exist and have valid versions**

Add to `tests/test_version_manager.py`:

```python
def test_all_standard_release_notes_exist():
    from atbcmder.core.version_manager import list_supported_release_note_languages, _get_note_path, _read_notes_text, _parse_current_version
    
    expected_langs = ["de", "en", "es", "fr", "ja", "ko", "ru", "zh_CN", "zh_TW"]
    supported = list_supported_release_note_languages()
    
    for lang in expected_langs:
        assert lang in supported, f"Language {lang} missing from supported release notes"
        path = _get_note_path(lang)
        assert path.exists(), f"File for {lang} does not exist"
        text = _read_notes_text(lang)
        assert len(text) > 0, f"File for {lang} is empty"
        ver = _parse_current_version(text)
        assert ver == "1.5.0", f"Version in {lang} release note is {ver}, expected 1.5.0"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_version_manager.py -k "test_all_standard_release_notes_exist" -v`
Expected: FAIL (missing 7 new language files).

- [ ] **Step 3: Create the 7 localized ReleaseNote files in `src/atbcmder/resources/release/`**

Create `ReleaseNote_zh_TW.md`, `ReleaseNote_ja.md`, `ReleaseNote_ko.md`, `ReleaseNote_de.md`, `ReleaseNote_fr.md`, `ReleaseNote_ru.md`, `ReleaseNote_es.md` with `CurrentVersion: 1.5.0` and accurately localized release history (1.5.0 down to 1.0.0).

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_version_manager.py -k "test_all_standard_release_notes_exist" -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/resources/release/ReleaseNote_*.md tests/test_version_manager.py
git commit -m "feat(release): initialize release notes for zh_TW, ja, ko, de, fr, ru, and es"
```

---

### Task 3: Dynamic Version Management Script

**Files:**
- Modify: `scripts/manage_version.py`
- Modify: `tests/test_manage_version.py`

**Interfaces:**
- Consumes: `VersionTarget`, `VersionManager`
- Produces: Dynamic discovery of all `ReleaseNote_*.md` targets in `VersionManager._default_targets()`.

- [ ] **Step 1: Write failing test in `tests/test_manage_version.py` for dynamic release note discovery**

Add to `tests/test_manage_version.py`:

```python
def test_dynamic_release_note_discovery(tmp_path):
    from scripts.manage_version import VersionManager
    
    release_dir = tmp_path / "src" / "atbcmder" / "resources" / "release"
    release_dir.mkdir(parents=True)
    
    (release_dir / "ReleaseNote_en.md").write_text("CurrentVersion: 1.0.0\n\nRelease Note:\n===========\n\n## 1.0.0\n- Init", encoding="utf-8")
    (release_dir / "ReleaseNote_zh_CN.md").write_text("CurrentVersion: 1.0.0\n\nRelease Note:\n===========\n\n## 1.0.0\n- Init", encoding="utf-8")
    (release_dir / "ReleaseNote_custom.md").write_text("CurrentVersion: 1.0.0\n\nRelease Note:\n===========\n\n## 1.0.0\n- Init", encoding="utf-8")
    
    vm = VersionManager(root_dir=tmp_path)
    descriptions = [t.description for t in vm.targets]
    
    assert "ReleaseNote (en)" in descriptions
    assert "ReleaseNote (zh_CN)" in descriptions
    assert "ReleaseNote (custom)" in descriptions
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_manage_version.py -k "test_dynamic_release_note_discovery" -v`
Expected: FAIL (targets are currently hardcoded).

- [ ] **Step 3: Refactor `VersionManager._default_targets()` in `scripts/manage_version.py`**

Update `scripts/manage_version.py` to dynamically discover all `ReleaseNote_*.md` files:

```python
    def _default_targets(self) -> List[VersionTarget]:
        targets = []
        release_dir = self.root_dir / "src/atbcmder/resources/release"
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

        targets.extend([
            VersionTarget(
                self.root_dir / "pyproject.toml",
                "pyproject.toml",
                r'^version\s*=\s*"([^"]+)"',
                'version = "{version}"',
            ),
            VersionTarget(
                self.root_dir / "scripts/build_app_dmg.sh",
                "build_app_dmg.sh",
                r'^APP_VERSION="([^"]+)"',
                'APP_VERSION="{version}"',
            ),
            VersionTarget(
                self.root_dir / "scripts/build_app_nuitka_for_store.sh",
                "build_app_nuitka_for_store.sh",
                r'^APP_VERSION="([^"]+)"',
                'APP_VERSION="{version}"',
            ),
            VersionTarget(
                self.root_dir / "scripts/build_app_nuitka.sh",
                "build_app_nuitka.sh",
                r'--macos-app-version="([^"]+)"',
                '--macos-app-version="{version}"',
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/default_config.xml",
                "default_config.xml header",
                r"<!-- ATBCmder ([^\s]+) exported",
                "<!-- ATBCmder {version} exported",
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/default_config.xml",
                "default_config.xml System/LastVersion",
                r'<Item Value="([^"]+)" Key="System/LastVersion"/>',
                '<Item Value="{version}" Key="System/LastVersion"/>',
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/test_config.xml",
                "test_config.xml header",
                r"<!-- ATBCmder ([^\s]+) exported",
                "<!-- ATBCmder {version} exported",
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/default_config.xml",
                "default_config.xml app_version",
                r'<CONFIG\s+app_version="([^"]+)">',
                '<CONFIG app_version="{version}">',
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/default_favtab.xml",
                "default_favtab.xml app_version",
                r'<CONFIG\s+app_version="([^"]+)">',
                '<CONFIG app_version="{version}">',
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/default_hotlist.xml",
                "default_hotlist.xml app_version",
                r'<CONFIG\s+app_version="([^"]+)">',
                '<CONFIG app_version="{version}">',
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/default_llm.xml",
                "default_llm.xml app_version",
                r'<CONFIG\s+app_version="([^"]+)">',
                '<CONFIG app_version="{version}">',
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/default_vfs.xml",
                "default_vfs.xml app_version",
                r'<VFSCONFIG\s+app_version="([^"]+)">',
                '<VFSCONFIG app_version="{version}">',
            ),
        ])
        return targets
```

- [ ] **Step 4: Run test suite to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_manage_version.py -v`
Expected: PASS (update any existing tests in `test_manage_version.py` that expected the old description string `"ReleaseNote EN"` to `"ReleaseNote (en)"`).

- [ ] **Step 5: Commit**

```bash
git add scripts/manage_version.py tests/test_manage_version.py
git commit -m "feat(manage_version): support dynamic discovery of all multilingual release note files"
```

---

### Task 4: Skill Update, Integration Tests & Final Verification

**Files:**
- Modify: `.agents/skills/version-management/SKILL.md`
- Test: `tests/test_release_notes_dialog.py`
- Test: `tests/test_release_notes_startup.py`

**Interfaces:**
- Consumes: `version-management` skill, `ReleaseNotesDialog`
- Produces: Updated workflow instructions and 100% passing tests.

- [ ] **Step 1: Update `.agents/skills/version-management/SKILL.md`**

Update `.agents/skills/version-management/SKILL.md` to document:
- Dynamic discovery of all `ReleaseNote_*.md` files.
- Step-by-step checklist to review and localize the newly inserted release note headers in each active language file (`zh_CN`, `zh_TW`, `ja`, `ko`, `de`, `fr`, `ru`, `es`, `en`).

- [ ] **Step 2: Run all release notes and version management tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_version_manager.py tests/test_manage_version.py tests/test_release_notes_dialog.py tests/test_release_notes_startup.py -v`
Expected: PASS.

- [ ] **Step 3: Run `manage_version.py --show` CLI verification**

Run: `PYTHONPATH=src conda run -n ATBCmder python scripts/manage_version.py --show`
Expected: Output showing all 9 `ReleaseNote (*)` targets consistent at `1.5.0`.

- [ ] **Step 4: Commit**

```bash
git add .agents/skills/version-management/SKILL.md
git commit -m "docs(skill): update version-management skill for multilingual release notes workflow"
```
