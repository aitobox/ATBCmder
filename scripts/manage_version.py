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
                self.root_dir / "src/atbcmder/resources/default_config.xml",
                "default_config.xml System/LastVersion",
                r'<Item\s+Value="([^"]+)"\s+Key="System/LastVersion"\s*/>',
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
            try:
                rel_path = t.path.relative_to(self.root_dir)
            except ValueError:
                rel_path = t.path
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
        versions = {s["version"] for s in status if s["exists"] and s["version"] != "NOT FOUND"}
        return len(versions) <= 1

    def get_git_commit_notes(self) -> str:
        """Fetch and format git commit summary notes from the last git tag up to HEAD."""
        import subprocess
        try:
            res_tag = subprocess.run(
                ["git", "describe", "--tags", "--abbrev=0"],
                cwd=self.root_dir, capture_output=True, text=True
            )
            latest_tag = res_tag.stdout.strip() if res_tag.returncode == 0 else None

            if latest_tag:
                cmd = ["git", "log", f"{latest_tag}..HEAD", "--pretty=format:%s", "--no-merges"]
            else:
                cmd = ["git", "log", "-n", "10", "--pretty=format:%s", "--no-merges"]

            res_log = subprocess.run(cmd, cwd=self.root_dir, capture_output=True, text=True)
            if res_log.returncode != 0 or not res_log.stdout.strip():
                return ""

            lines = res_log.stdout.strip().split("\n")
            items = []
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                if any(k in line.lower() for k in ["manage_version", "bump version", "release version"]):
                    continue
                items.append(f"- {line}")

            if items:
                return "\n".join(items)
        except Exception:
            pass
        return ""

    def update_release_note_header(self, path: Path, new_version: str, dry_run: bool = False) -> None:
        if not path.exists():
            return
        content = path.read_text(encoding="utf-8")
        header_pattern = rf"^## {re.escape(new_version)}(?:\s+|$)"
        if not re.search(header_pattern, content, re.MULTILINE):
            today = datetime.now().strftime("%Y-%m-%d")
            commit_notes = self.get_git_commit_notes()
            if not commit_notes:
                commit_notes = f"- Update version to {new_version}"
            new_block = f"## {new_version} ({today})\n\n{commit_notes}\n\n"

            # 1. Try to insert before the first existing '## ' header
            m_first_header = re.search(r"^(##\s+[^\n]+)", content, re.MULTILINE)
            if m_first_header:
                pos = m_first_header.start()
                content = content[:pos] + new_block + content[pos:]
            else:
                # 2. Try to insert after 'Release Note:' section header
                m_rn = re.search(r"^(Release Note:\s*\n=+\s*\n)", content, re.MULTILINE | re.IGNORECASE)
                if m_rn:
                    pos = m_rn.end()
                    content = content[:pos] + new_block + content[pos:]
                else:
                    # 3. Fallback: insert after 'CurrentVersion:' line
                    m_cv = re.search(r"^(CurrentVersion:[^\n]*\n)", content, re.MULTILINE)
                    if m_cv:
                        pos = m_cv.end()
                        content = content[:pos] + "\nRelease Note:\n===========\n\n" + new_block + content[pos:]
                    else:
                        content = content + "\n\n" + new_block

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
