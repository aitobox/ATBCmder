# Version Management Script Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create `scripts/manage_version.py` to inspect, set, and bump the version across all 8 target version locations in the codebase, write unit tests in `tests/test_manage_version.py`, and update `README.md` with usage instructions.

**Architecture:** A standalone Python CLI tool (`scripts/manage_version.py`) using `argparse` and regex replacements on a structured registry of target files, with custom release note header insertion logic and dry-run preview capabilities.

**Tech Stack:** Python 3.12+, `argparse`, `re`, `pathlib`, `pytest`.

## Global Constraints

- **Python version**: Python 3.12+ compatible.
- **Dependencies**: Standard library only for `scripts/manage_version.py`.
- **Target Files**:
  1. `src/atbcmder/resources/release/ReleaseNote_en.md`
  2. `src/atbcmder/resources/release/ReleaseNote_zh_CN.md`
  3. `pyproject.toml`
  4. `scripts/build_app_dmg.sh`
  5. `scripts/build_app_nuitka_for_store.sh`
  6. `scripts/build_app_nuitka.sh`
  7. `src/atbcmder/resources/default_config.xml`
  8. `src/atbcmder/resources/test_config.xml`

---

### Task 1: Create `scripts/manage_version.py` core implementation

**Files:**
- Create: `scripts/manage_version.py`
- Test: `tests/test_manage_version.py`

**Interfaces:**
- Produces: `VersionManager` class and CLI entry point in `scripts/manage_version.py` supporting `--show`, `--set <version>`, `--bump patch|minor|major`, `--dry-run`.

- [ ] **Step 1: Write failing tests for `scripts/manage_version.py`**

Create `tests/test_manage_version.py`:

```python
# tests/test_manage_version.py
import pytest
from pathlib import Path
from scripts.manage_version import VersionManager, parse_semver, bump_semver

def test_parse_semver():
    assert parse_semver("1.0.1") == (1, 0, 1)
    assert parse_semver("2.3.4") == (2, 3, 4)
    with pytest.raises(ValueError):
        parse_semver("invalid")

def test_bump_semver():
    assert bump_semver("1.0.1", "patch") == "1.0.2"
    assert bump_semver("1.0.1", "minor") == "1.1.0"
    assert bump_semver("1.0.1", "major") == "2.0.0"

def test_version_manager_read_and_set(tmp_path):
    rel_en = tmp_path / "ReleaseNote_en.md"
    rel_en.write_text("CurrentVersion: 1.0.1\n\n## 1.0.1 (2026-07-22)\n- Initial release\n", encoding="utf-8")
    
    pyproj = tmp_path / "pyproject.toml"
    pyproj.write_text('[project]\nname = "atbcmder"\nversion = "1.0.1"\n', encoding="utf-8")
    
    dmg_sh = tmp_path / "build_app_dmg.sh"
    dmg_sh.write_text('APP_VERSION="1.0.1"\n', encoding="utf-8")

    vm = VersionManager(root_dir=tmp_path)
    vm.targets = [
        vm.create_target(rel_en, "ReleaseNote EN", r"^CurrentVersion:\s*([^\s]+)", "CurrentVersion: {version}"),
        vm.create_target(pyproj, "pyproject.toml", r'^version\s*=\s*"([^"]+)"', 'version = "{version}"'),
        vm.create_target(dmg_sh, "build_app_dmg.sh", r'^APP_VERSION="([^"]+)"', 'APP_VERSION="{version}"'),
    ]

    status = vm.get_status()
    assert len(status) == 3
    assert all(s["version"] == "1.0.1" for s in status)
    assert vm.is_consistent()

    # Test update to 1.0.2
    results = vm.set_version("1.0.2", dry_run=False)
    assert all(r["success"] for r in results)

    assert "CurrentVersion: 1.0.2" in rel_en.read_text(encoding="utf-8")
    assert 'version = "1.0.2"' in pyproj.read_text(encoding="utf-8")
    assert 'APP_VERSION="1.0.2"' in dmg_sh.read_text(encoding="utf-8")

def test_release_note_header_update(tmp_path):
    rel_en = tmp_path / "ReleaseNote_en.md"
    rel_en.write_text("CurrentVersion: 1.0.1\n\n## 1.0.1 (2026-07-22)\n- Initial release\n", encoding="utf-8")
    
    vm = VersionManager(root_dir=tmp_path)
    vm.update_release_note_header(rel_en, "1.0.2")
    content = rel_en.read_text(encoding="utf-8")
    assert "## 1.0.2 (" in content

def test_dry_run_does_not_modify(tmp_path):
    pyproj = tmp_path / "pyproject.toml"
    pyproj.write_text('[project]\nversion = "1.0.1"\n', encoding="utf-8")
    
    vm = VersionManager(root_dir=tmp_path)
    vm.targets = [
        vm.create_target(pyproj, "pyproject.toml", r'^version\s*=\s*"([^"]+)"', 'version = "{version}"'),
    ]
    
    results = vm.set_version("1.0.2", dry_run=True)
    assert results[0]["success"]
    assert 'version = "1.0.1"' in pyproj.read_text(encoding="utf-8")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_manage_version.py -v`
Expected: FAIL (ModuleNotFoundError or missing attributes)

- [ ] **Step 3: Implement `scripts/manage_version.py`**

Create `scripts/manage_version.py`:

```python
#!/usr/bin/env python3
"""
Version management script for ATBCmder.

Usage:
  python scripts/manage_version.py              # Show status
  python scripts/manage_version.py --show       # Show status
  python scripts/manage_version.py 1.0.2        # Set version to 1.0.2
  python scripts/manage_version.py --set 1.0.2  # Set version to 1.0.2
  python scripts/manage_version.py --bump patch # Bump patch version (1.0.1 -> 1.0.2)
  python scripts/manage_version.py --dry-run 1.0.2 # Dry run preview
"""
import sys
import re
import argparse
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple, Callable

def parse_semver(version_str: str) -> Tuple[int, int, int]:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", version_str)
    if not m:
        raise ValueError(f"Invalid semver version: {version_str}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))

def bump_semver(current_version: str, bump_type: str) -> str:
    major, minor, patch = parse_semver(current_version)
    if bump_type == "major":
        return f"{major + 1}.0.0"
    elif bump_type == "minor":
        return f"{major}.{minor + 1}.0"
    elif bump_type == "patch":
        return f"{major}.{minor}.{patch + 1}"
    else:
        raise ValueError(f"Unknown bump type: {bump_type}")

@dataclass
class VersionTarget:
    path: Path
    description: str
    pattern: str
    replacement_fmt: str
    custom_update: Optional[Callable[[Path, str, bool], None]] = None

class VersionManager:
    def __init__(self, root_dir: Optional[Path] = None):
        self.root_dir = root_dir or Path(__file__).parent.parent.resolve()
        self.targets: List[VersionTarget] = self._default_targets()

    def create_target(
        self,
        path: Path,
        description: str,
        pattern: str,
        replacement_fmt: str,
        custom_update: Optional[Callable[[Path, str, bool], None]] = None
    ) -> VersionTarget:
        return VersionTarget(path, description, pattern, replacement_fmt, custom_update)

    def _default_targets(self) -> List[VersionTarget]:
        return [
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/release/ReleaseNote_en.md",
                "ReleaseNote EN",
                r"^CurrentVersion:\s*([^\s]+)",
                "CurrentVersion: {version}",
                custom_update=self.update_release_note_header,
            ),
            VersionTarget(
                self.root_dir / "src/atbcmder/resources/release/ReleaseNote_zh_CN.md",
                "ReleaseNote ZH_CN",
                r"^CurrentVersion:\s*([^\s]+)",
                "CurrentVersion: {version}",
                custom_update=self.update_release_note_header,
            ),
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
                self.root_dir / "src/atbcmder/resources/test_config.xml",
                "test_config.xml header",
                r"<!-- ATBCmder ([^\s]+) exported",
                "<!-- ATBCmder {version} exported",
            ),
        ]

    def read_version(self, target: VersionTarget) -> Optional[str]:
        if not target.path.exists():
            return None
        content = target.path.read_text(encoding="utf-8")
        m = re.search(target.pattern, content, re.MULTILINE)
        return m.group(1) if m else None

    def get_status(self) -> List[Dict[str, str]]:
        res = []
        for t in self.targets:
            ver = self.read_version(t)
            rel_path = t.path.relative_to(self.root_dir) if t.path.is_relative_to(self.root_dir) else t.path
            res.append({
                "description": t.description,
                "file": str(rel_path),
                "version": ver or "NOT FOUND",
                "exists": t.path.exists(),
            })
        return res

    def get_primary_version(self) -> str:
        status = self.get_status()
        for s in status:
            if s["version"] != "NOT FOUND":
                return s["version"]
        return "0.0.0"

    def is_consistent(self) -> bool:
        status = self.get_status()
        versions = {s["version"] for s in status if s["exists"]}
        return len(versions) <= 1

    def update_release_note_header(self, path: Path, new_version: str, dry_run: bool = False) -> None:
        if not path.exists():
            return
        content = path.read_text(encoding="utf-8")
        header_pattern = rf"^## {re.escape(new_version)}(?:\s+|$)"
        if not re.search(header_pattern, content, re.MULTILINE):
            today = datetime.now().strftime("%Y-%m-%d")
            new_section = f"\n\n## {new_version} ({today})\n\n- Update version to {new_version}"
            # Insert after the CurrentVersion line
            m = re.search(r"^(CurrentVersion:[^\n]*\n)", content, re.MULTILINE)
            if m:
                pos = m.end()
                content = content[:pos] + new_section + content[pos:]
            else:
                content = new_section + "\n" + content
            if not dry_run:
                path.write_text(content, encoding="utf-8")

    def set_version(self, new_version: str, dry_run: bool = False) -> List[Dict[str, str]]:
        results = []
        for t in self.targets:
            if not t.path.exists():
                results.append({"description": t.description, "success": False, "msg": "File missing"})
                continue
            content = t.path.read_text(encoding="utf-8")
            m = re.search(t.pattern, content, re.MULTILINE)
            if not m:
                results.append({"description": t.description, "success": False, "msg": "Pattern not found"})
                continue
            
            replacement = t.replacement_fmt.format(version=new_version)
            new_content = content[:m.start()] + replacement + content[m.end():]
            
            if not dry_run:
                t.path.write_text(new_content, encoding="utf-8")
                if t.custom_update:
                    t.custom_update(t.path, new_version, dry_run)
            
            results.append({"description": t.description, "success": True, "msg": f"Updated -> {new_version}"})
        return results


def main():
    parser = argparse.ArgumentParser(description="ATBCmder Version Manager")
    parser.add_argument("version", nargs="?", help="New version to set (e.g. 1.0.2)")
    parser.add_argument("--set", "-s", dest="set_version", help="Explicitly set version")
    parser.add_argument("--bump", "-b", choices=["patch", "minor", "major"], help="Bump version part")
    parser.add_argument("--show", action="store_true", help="Show current version status across files")
    parser.add_argument("--dry-run", action="store_true", help="Preview version changes without writing")

    args = parser.parse_args()
    vm = VersionManager()

    target_ver = args.set_version or args.version

    if args.bump:
        current_ver = vm.get_primary_version()
        target_ver = bump_semver(current_ver, args.bump)
        print(f"Bumping {args.bump}: {current_ver} -> {target_ver}")

    if target_ver:
        if args.dry_run:
            print(f"--- [DRY-RUN PREVIEW] Setting version to: {target_ver} ---")
        else:
            print(f"--- Setting version to: {target_ver} ---")
        
        results = vm.set_version(target_ver, dry_run=args.dry_run)
        for r in results:
            status = "OK" if r["success"] else "FAILED"
            print(f"  [{status}] {r['description']}: {r['msg']}")
        print("\nUpdated Version Status:")
        for s in vm.get_status():
            print(f"  {s['description']:<30} : {s['version']}")
    else:
        print("=== ATBCmder Version Status ===")
        status = vm.get_status()
        inconsistent = not vm.is_consistent()
        for s in status:
            print(f"  {s['description']:<30} : {s['version']}")
        print("================================")
        if inconsistent:
            print("⚠️ WARNING: Version numbers are not consistent across files!")
            print(f"Primary detected version: {vm.get_primary_version()}")
        else:
            print(f"✅ All files consistent at version: {vm.get_primary_version()}")

if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_manage_version.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/manage_version.py tests/test_manage_version.py
git commit -m "feat: add version management script scripts/manage_version.py"
```

---

### Task 2: Update `README.md` documentation & verify CLI execution

**Files:**
- Modify: `README.md`

**Interfaces:**
- Documents: Version management script usage under a dedicated section in `README.md`.

- [ ] **Step 1: Write failing test / check for README section**

Check `README.md` for `manage_version.py` section.

- [ ] **Step 2: Update `README.md`**

Add "版本号管理 (Version Management)" section in `README.md`:

```markdown
## 版本号管理 (Version Management)

项目中包含一个用于一键查询与维护项目全局版本号的 Python 脚本 `scripts/manage_version.py`。该脚本会自动同步更新 Release Note、`pyproject.toml`、打包构建脚本 (DMG / MAS / Nuitka) 及 XML 默认配置。

```bash
# 查看所有关联文件的版本号状态及一致性检查
python scripts/manage_version.py

# 统一设置全局版本号
python scripts/manage_version.py 1.0.2

# 按照 Semantic Versioning 自动递增版本
python scripts/manage_version.py --bump patch  # 1.0.1 -> 1.0.2
python scripts/manage_version.py --bump minor  # 1.0.1 -> 1.1.0
python scripts/manage_version.py --bump major  # 1.0.1 -> 2.0.0

# 试运行（预览变更不写入磁盘）
python scripts/manage_version.py --bump patch --dry-run
```
```

- [ ] **Step 3: Run full pytest suite to ensure no regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "docs: add version management script documentation to README.md"
```
