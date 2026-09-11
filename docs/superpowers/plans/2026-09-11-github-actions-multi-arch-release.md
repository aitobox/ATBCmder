# GitHub Actions Multi-Architecture Build & Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a production-grade GitHub Actions automated release pipeline that builds ARM64 DMG, X86_64 DMG, and Universal 2 PKG on tag pushes and publishes them to GitHub Releases without modifying existing scripts.

**Architecture:** A 4-way parallel matrix job (`macos-14` for ARM64, `macos-13` for X86_64) compiles independent DMG artifacts and intermediate App Store bundles; an assemble job combines the intermediate bundles via a custom Python `lipo` merger and packages the signed Mac App Store Universal 2 PKG; a final release job collects all 3 packages and publishes the GitHub Release.

**Tech Stack:** GitHub Actions, Python 3.12, PySide6, Nuitka, macOS CLI (`security`, `codesign`, `lipo`, `hdiutil`, `productbuild`, `xcrun notarytool`, `xcrun stapler`).

**Spec:** [`docs/superpowers/specs/2026-09-11-github-actions-multi-arch-release-design.md`](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-09-11-github-actions-multi-arch-release-design.md)

## Global Constraints

- Never modify existing scripts (`scripts/build_app_dmg.sh`, `scripts/build_app_nuitka_for_store.sh`, etc.). All new code belongs in `scripts/ci/` or `.github/workflows/`.
- DMG packages must use Developer ID Application signing and Hardened Runtime without sandbox restrictions.
- PKG package must use 3rd Party Mac Developer Application and Installer signing, App Sandbox, embedded provisioning profile, and Universal 2 architecture.
- Ephemeral keychain must be safely cleared upon completion (`always()`).

---

### Task 1: Ephemeral Keychain Setup Script

**Files:**
- Create: `scripts/ci/setup_keychain.sh`
- Test: `tests/test_ci_setup_keychain.py`

**Interfaces:**
- Consumes: Environment variables `MAC_CERTS_P12_BASE64`, `MAC_CERTS_PASSWORD`.
- Produces: Keychain file at `/tmp/build_keychain_*.keychain-db`, exports `KEYCHAIN_PATH` and `KEYCHAIN_PASSWORD` to `$GITHUB_ENV` if run in GitHub Actions.

- [ ] **Step 1: Write test for keychain script**

```python
"""Tests for scripts/ci/setup_keychain.sh syntax and help/cleanup flags."""
import subprocess
import os

def test_setup_keychain_syntax():
    script_path = os.path.abspath("scripts/ci/setup_keychain.sh")
    result = subprocess.run(["bash", "-n", script_path], capture_output=True, text=True)
    assert result.returncode == 0, f"Bash syntax check failed: {result.stderr}"

def test_setup_keychain_missing_vars():
    script_path = os.path.abspath("scripts/ci/setup_keychain.sh")
    env = os.environ.copy()
    env.pop("MAC_CERTS_P12_BASE64", None)
    env.pop("MAC_CERTS_PASSWORD", None)
    result = subprocess.run(["bash", script_path, "--check"], env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "MAC_CERTS_P12_BASE64 is not set" in result.stderr
```

- [ ] **Step 2: Run test to verify it fails**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_setup_keychain.py -v`
Expected: FAIL with missing file `scripts/ci/setup_keychain.sh`

- [ ] **Step 3: Implement `scripts/ci/setup_keychain.sh`**

```bash
#!/usr/bin/env bash
# scripts/ci/setup_keychain.sh: Create ephemeral keychain and import p12 certificates for CI
set -eo pipefail

ACTION="${1:-setup}"

if [ "$ACTION" = "--cleanup" ] || [ "$ACTION" = "cleanup" ]; then
    if [ -n "$KEYCHAIN_PATH" ] && [ -f "$KEYCHAIN_PATH" ]; then
        echo "🧹 Cleaning up ephemeral keychain at $KEYCHAIN_PATH..."
        security delete-keychain "$KEYCHAIN_PATH" 2>/dev/null || true
    fi
    exit 0
fi

if [ "$ACTION" = "--check" ]; then
    if [ -z "$MAC_CERTS_P12_BASE64" ]; then
        echo "❌ Error: MAC_CERTS_P12_BASE64 is not set" >&2
        exit 1
    fi
    if [ -z "$MAC_CERTS_PASSWORD" ]; then
        echo "❌ Error: MAC_CERTS_PASSWORD is not set" >&2
        exit 1
    fi
    exit 0
fi

if [ -z "$MAC_CERTS_P12_BASE64" ] || [ -z "$MAC_CERTS_PASSWORD" ]; then
    echo "❌ Error: MAC_CERTS_P12_BASE64 and MAC_CERTS_PASSWORD must be provided" >&2
    exit 1
fi

KEYCHAIN_PASSWORD=$(openssl rand -base64 24)
KEYCHAIN_NAME="build-$(date +%s)-$$.keychain-db"
KEYCHAIN_PATH="/tmp/${KEYCHAIN_NAME}"

echo "🔐 Creating ephemeral keychain: $KEYCHAIN_PATH"
security create-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN_PATH"
security set-keychain-settings -lut 21600 "$KEYCHAIN_PATH"
security unlock-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN_PATH"

P12_TMP=$(mktemp /tmp/cert_import.XXXXXX.p12)
trap 'rm -f "$P12_TMP"' EXIT

echo "$MAC_CERTS_P12_BASE64" | base64 --decode > "$P12_TMP"

echo "📥 Importing certificate bundle into keychain..."
security import "$P12_TMP" \
    -k "$KEYCHAIN_PATH" \
    -P "$MAC_CERTS_PASSWORD" \
    -T /usr/bin/codesign \
    -T /usr/bin/productbuild \
    -T /usr/bin/pkgbuild

echo "🔓 Setting key partition access list to suppress authorization dialogs..."
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$KEYCHAIN_PASSWORD" "$KEYCHAIN_PATH" >/dev/null 2>&1 || true

EXISTING_KEYCHAINS=$(security list-keychains -d user | tr -d '"' | tr '\n' ' ')
security list-keychains -d user -s "$KEYCHAIN_PATH" $EXISTING_KEYCHAINS

echo "📜 Verified identities in keychain:"
security find-identity -v -p codesigning "$KEYCHAIN_PATH"

if [ -n "$GITHUB_ENV" ]; then
    echo "KEYCHAIN_PATH=$KEYCHAIN_PATH" >> "$GITHUB_ENV"
    echo "KEYCHAIN_PASSWORD=$KEYCHAIN_PASSWORD" >> "$GITHUB_ENV"
fi

echo "✅ Ephemeral keychain setup complete."
```

- [ ] **Step 4: Run test to verify it passes**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_setup_keychain.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/ci/setup_keychain.sh tests/test_ci_setup_keychain.py
git commit -m "feat(ci): add ephemeral keychain setup script for GitHub Actions"
```

---

### Task 2: CI Matrix Compilation & DMG Builder Script

**Files:**
- Create: `scripts/ci/build_target.sh`
- Test: `tests/test_ci_build_target.py`

**Interfaces:**
- Consumes: Arguments `<type: dmg|store> <arch: arm64|x86_64>`, environment variables (`APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID`).
- Produces: For `dmg`: `build/dist/ATBCmder-<version>-<arch>.dmg`. For `store`: `build/dist/store-<arch>-app.tar.gz`.

- [ ] **Step 1: Write test for `build_target.sh` syntax and argument validation**

```python
"""Tests for scripts/ci/build_target.sh argument validation and syntax."""
import subprocess
import os

def test_build_target_syntax():
    script_path = os.path.abspath("scripts/ci/build_target.sh")
    result = subprocess.run(["bash", "-n", script_path], capture_output=True, text=True)
    assert result.returncode == 0, f"Bash syntax check failed: {result.stderr}"

def test_build_target_invalid_args():
    script_path = os.path.abspath("scripts/ci/build_target.sh")
    result = subprocess.run(["bash", script_path, "invalid_type", "arm64"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Invalid build type" in result.stderr
```

- [ ] **Step 2: Run test to verify it fails**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_build_target.py -v`
Expected: FAIL with file not found.

- [ ] **Step 3: Implement `scripts/ci/build_target.sh`**

Implement `scripts/ci/build_target.sh` handling:
- Argument parsing: `TYPE` (`dmg` or `store`), `TARGET_ARCH` (`arm64` or `x86_64`).
- Version detection from `git describe --tags` or fallback to `1.8.0`.
- Python stdlib `itms-services` literal patch.
- Running `./scripts/build_icons.sh` if needed.
- Nuitka compilation:
  - If `dmg`: Include upgrade manager, Hardened Runtime entitlements (no sandbox), deep sign with `Developer ID Application`, create DMG with `/Applications` shortcut, sign DMG, run `xcrun notarytool` if Apple ID/password set, staple with `xcrun stapler`, move to `build/dist/ATBCmder-${APP_VERSION}-${TARGET_ARCH}.dmg`.
  - If `store`: Disable console, nofollow `upgrade_manager` & `upgrade_dialog`, pack `build/${TARGET_ARCH}/ATBCmder.app` into `build/dist/store-${TARGET_ARCH}-app.tar.gz`.

- [ ] **Step 4: Run test to verify it passes**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_build_target.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/ci/build_target.sh tests/test_ci_build_target.py
git commit -m "feat(ci): add matrix target compilation and DMG packaging script"
```

---

### Task 3: Universal 2 Binary Merger Script & Unit Tests

**Files:**
- Create: `scripts/ci/merge_universal_app.py`
- Test: `tests/test_ci_merge_universal_app.py`

**Interfaces:**
- Consumes: `--arm64-app <path>` and `--x86-app <path>`, `--output-app <path>`.
- Produces: Universal 2 `.app` bundle at `--output-app` where all Mach-O binaries have both `arm64` and `x86_64` architectures.

- [ ] **Step 1: Write comprehensive tests for `merge_universal_app.py`**

```python
"""Unit tests for merge_universal_app.py lipo merging and tree replication."""
import os
import shutil
import tempfile
import subprocess
import pytest
from pathlib import Path

from scripts.ci.merge_universal_app import is_macho_binary, merge_bundles

def test_is_macho_binary(tmp_path):
    # Test plain text file
    txt = tmp_path / "test.txt"
    txt.write_text("hello")
    assert not is_macho_binary(str(txt))

def test_merge_bundles_copies_resources(tmp_path):
    arm_dir = tmp_path / "arm" / "ATBCmder.app" / "Contents" / "Resources"
    x86_dir = tmp_path / "x86" / "ATBCmder.app" / "Contents" / "Resources"
    out_dir = tmp_path / "out" / "ATBCmder.app"
    arm_dir.mkdir(parents=True)
    x86_dir.mkdir(parents=True)

    (arm_dir / "icon.png").write_bytes(b"PNGDATA")
    (x86_dir / "icon.png").write_bytes(b"PNGDATA")

    merge_bundles(str(tmp_path / "arm" / "ATBCmder.app"),
                  str(tmp_path / "x86" / "ATBCmder.app"),
                  str(out_dir))

    out_icon = out_dir / "Contents" / "Resources" / "icon.png"
    assert out_icon.exists()
    assert out_icon.read_bytes() == b"PNGDATA"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_merge_universal_app.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'scripts.ci.merge_universal_app'`

- [ ] **Step 3: Implement `scripts/ci/merge_universal_app.py`**

Implement:
- `is_macho_binary(path)`: checks Mach-O magic numbers (`0xfeedface`, `0xfeedfacf`, `0xcafebabe`, `0xbebafeca`).
- `merge_bundles(arm_app, x86_app, out_app)`:
  - Validates source bundles.
  - Clears destination.
  - Walks source directories, copies files, preserves symlinks.
  - For Mach-O binaries present in both: runs `lipo -create <arm> <x86> -output <out>`.
  - If a file is Mach-O and already universal, copies directly.
  - Verifies merged binary via `lipo -info <out>`.
  - Ensures correct file permissions (binaries/dirs 755, non-executables 644).
- CLI entrypoint: `argparse` for `--arm-app`, `--x86-app`, `--output-app`.

- [ ] **Step 4: Run test to verify it passes**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_merge_universal_app.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/ci/merge_universal_app.py tests/test_ci_merge_universal_app.py
git commit -m "feat(ci): add universal app bundle lipo merger and tests"
```

---

### Task 4: Mac App Store Universal PKG Packaging Script

**Files:**
- Create: `scripts/ci/package_store_pkg.sh`
- Test: `tests/test_ci_package_store_pkg.py`

**Interfaces:**
- Consumes: Universal `.app` directory from Task 3, provisioning profile `certs/ATBCmder_MAC_Profile.provisionprofile`, certificates in ephemeral keychain.
- Produces: `build/dist/ATBCmder-<version>-universal.pkg`.

- [ ] **Step 1: Write test for script syntax and arguments**

```python
"""Tests for scripts/ci/package_store_pkg.sh syntax and validation."""
import subprocess
import os

def test_package_store_pkg_syntax():
    script_path = os.path.abspath("scripts/ci/package_store_pkg.sh")
    result = subprocess.run(["bash", "-n", script_path], capture_output=True, text=True)
    assert result.returncode == 0, f"Bash syntax check failed: {result.stderr}"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_package_store_pkg.py -v`
Expected: FAIL with file not found.

- [ ] **Step 3: Implement `scripts/ci/package_store_pkg.sh`**

Implement:
- Embed `certs/ATBCmder_MAC_Profile.provisionprofile` into `$APP_BUNDLE/Contents/embedded.provisionprofile`.
- Create `$APP_BUNDLE/Contents/Resources/qt.conf`.
- Configure `Info.plist` (CFBundleIdentifier, CFBundleShortVersionString, CFBundleVersion, LSMinimumSystemVersion=12.0, CFBundleSupportedPlatforms=["MacOSX"], ITSAppUsesNonExemptEncryption=false, camera/mic usage strings).
- Generate App Store sandboxed `entitlements.plist`.
- Run `python3 scripts/patch_itms_services.py "$APP_BUNDLE"`.
- Normalize permissions (dirs 755, files 644, Mach-O 755), `xattr -cr`.
- Deep sign internal libraries/frameworks with `3rd Party Mac Developer Application`.
- Sign main app bundle with `3rd Party Mac Developer Application` + `--options runtime` + entitlements.
- Run `productbuild --component "$APP_BUNDLE" /Applications --sign "3rd Party Mac Developer Installer" "$PKG_PATH"`.
- Run `pkgutil --check-signature "$PKG_PATH"`.
- Move output to `build/dist/ATBCmder-${APP_VERSION}-universal.pkg`.

- [ ] **Step 4: Run test to verify it passes**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_package_store_pkg.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/ci/package_store_pkg.sh tests/test_ci_package_store_pkg.py
git commit -m "feat(ci): add App Store universal PKG signing and packaging script"
```

---

### Task 5: GitHub Actions Release Workflow Definition

**Files:**
- Create: `.github/workflows/release.yml`
- Test: `tests/test_ci_workflow_lint.py`

**Interfaces:**
- Consumes: Git tag `v*` or `workflow_dispatch`, secrets (`MAC_CERTS_P12_BASE64`, `MAC_CERTS_PASSWORD`, `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID`).
- Produces: GitHub Release with attached assets:
  - `ATBCmder-<version>-arm64.dmg`
  - `ATBCmder-<version>-x86_64.dmg`
  - `ATBCmder-<version>-universal.pkg`

- [ ] **Step 1: Write test to validate workflow YAML syntax and structure**

```python
"""Validate .github/workflows/release.yml YAML syntax and job structure."""
import os
import yaml

def test_release_workflow_syntax():
    workflow_path = os.path.abspath(".github/workflows/release.yml")
    assert os.path.exists(workflow_path)
    with open(workflow_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    assert "build-matrix" in data.get("jobs", {})
    assert "build-universal-pkg" in data.get("jobs", {})
    assert "publish-release" in data.get("jobs", {})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_workflow_lint.py -v`
Expected: FAIL with file not found.

- [ ] **Step 3: Implement `.github/workflows/release.yml`**

Implement complete workflow matching the spec:
- Trigger: `push: tags: ['v*']` and `workflow_dispatch`.
- `build-matrix`: 4 targets (`dmg-arm64`, `dmg-x86_64`, `store-arm64`, `store-x86_64`).
- `build-universal-pkg`: Depends on `build-matrix`, downloads store apps, merges via `merge_universal_app.py`, packages PKG.
- `publish-release`: Depends on both, downloads all 3 distribution assets, creates release via `softprops/action-gh-release@v2`.

- [ ] **Step 4: Run test to verify it passes**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_workflow_lint.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/release.yml tests/test_ci_workflow_lint.py
git commit -m "ci: add multi-architecture release workflow for tag-triggered releases"
```

---

### Task 6: Full Local Suite Verification & Release Documentation

**Files:**
- Modify: `docs/build_and_release.md`
- Test: All tests via `pytest tests/test_ci_*.py`

- [ ] **Step 1: Run complete pytest test suite**

Run: `eval "$(conda shell.zsh hook)" && conda activate ATBCmder && pytest tests/test_ci_*.py -v`
Expected: All 5 test files pass cleanly.

- [ ] **Step 2: Document GitHub Actions release workflow in `docs/build_and_release.md`**

Add section detailing:
- How tag pushes (`git tag v1.8.0 && git push origin v1.8.0`) trigger automated multi-arch packaging.
- Secrets required in repository settings.
- Artifacts produced (ARM DMG, X86 DMG, Universal PKG).

- [ ] **Step 3: Commit**

```bash
git add docs/build_and_release.md
git commit -m "docs: document GitHub Actions automated multi-architecture release workflow"
```
