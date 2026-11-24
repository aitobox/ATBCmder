"""Batch 6 CI & packaging regression tests (P1-01, P1-02, P2-01, P2-06, P2-08)."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import subprocess
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def _extract_block(text: str, start_marker: str, end_marker: str) -> str:
    start = text.index(start_marker)
    end = text.index(end_marker, start)
    return text[start:end]


# ---------------------------------------------------------------------------
# P1-01: scripts/build_app_dmg.sh
# ---------------------------------------------------------------------------

def test_p1_01_build_app_dmg_signing_identity_fallback(tmp_path: Path) -> None:
    """resolve_signing_identity falls back to '-' unless DEV_ID_CERT was explicitly set."""
    script_text = (REPO_ROOT / "scripts/build_app_dmg.sh").read_text(encoding="utf-8")
    setup_block = _extract_block(script_text, 'DEFAULT_NOTARY_PROFILE=', 'parse_arch()')

    harness = tmp_path / "test_identity.sh"
    harness.write_text(
        "#!/bin/bash\n"
        "set -eo pipefail\n"
        "security() { printf '%s\\n' \"${MOCK_SECURITY_OUT:-0 valid identities found}\"; }\n"
        + setup_block
        + '\nprintf "EXPLICIT=%s\\nIDENTITY=%s\\n" "$DEV_ID_CERT_EXPLICIT" "$(resolve_signing_identity "$DEV_ID_CERT")"\n',
        encoding="utf-8",
    )

    clean_env = {k: v for k, v in os.environ.items() if k != "DEV_ID_CERT"}

    # 1. Default (unset DEV_ID_CERT) with empty Keychain -> falls back to "-"
    res_unset = subprocess.run(
        ["/bin/bash", str(harness)],
        env={**clean_env, "MOCK_SECURITY_OUT": "0 valid identities found"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_unset.returncode == 0, res_unset.stderr
    assert "EXPLICIT=0" in res_unset.stdout
    assert "IDENTITY=-" in res_unset.stdout

    # 2. Explicit DEV_ID_CERT with empty Keychain -> returns forced cert
    res_explicit = subprocess.run(
        ["/bin/bash", str(harness)],
        env={
            **clean_env,
            "DEV_ID_CERT": "Developer ID Application: Forced Cert (9999)",
            "MOCK_SECURITY_OUT": "0 valid identities found",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_explicit.returncode == 0, res_explicit.stderr
    assert "EXPLICIT=1" in res_explicit.stdout
    assert "IDENTITY=Developer ID Application: Forced Cert (9999)" in res_explicit.stdout

    # 3. Explicit DEV_ID_CERT="-" even if Keychain has certs -> returns "-"
    res_adhoc = subprocess.run(
        ["/bin/bash", str(harness)],
        env={
            **clean_env,
            "DEV_ID_CERT": "-",
            "MOCK_SECURITY_OUT": '  1) ABCDEF "Developer ID Application: Found Cert (WC7C59Q92T)"',
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_adhoc.returncode == 0, res_adhoc.stderr
    assert "IDENTITY=-" in res_adhoc.stdout

    # 4. Unset DEV_ID_CERT with Developer ID cert in Keychain -> selects found cert
    res_found = subprocess.run(
        ["/bin/bash", str(harness)],
        env={
            **clean_env,
            "MOCK_SECURITY_OUT": '  1) ABCDEF "Developer ID Application: Found Cert (WC7C59Q92T)"',
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_found.returncode == 0, res_found.stderr
    assert "IDENTITY=Developer ID Application: Found Cert (WC7C59Q92T)" in res_found.stdout


def test_p1_01_build_app_dmg_sign_file_with_retry_timestamp_behavior(tmp_path: Path) -> None:
    """sign_file_with_retry uses --timestamp=none whenever SIGN_IDENTITY='-'."""
    script_text = (REPO_ROOT / "scripts/build_app_dmg.sh").read_text(encoding="utf-8")
    sign_fn = _extract_block(script_text, "    sign_file_with_retry() {", "    echo \"   -> Signing internal libraries")

    log_file = tmp_path / "codesign.log"
    harness = tmp_path / "test_sign.sh"
    harness.write_text(
        "#!/bin/bash\n"
        "set -eo pipefail\n"
        "codesign() {\n"
        f'    printf "%s\\n" "$*" >> "{log_file}"\n'
        "    return 0\n"
        "}\n"
        + sign_fn
        + '\nsign_file_with_retry "/tmp/dummy.app" "yes" --options runtime\n',
        encoding="utf-8",
    )

    res_adhoc = subprocess.run(
        ["/bin/bash", str(harness)],
        env={**os.environ, "SIGN_IDENTITY": "-"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_adhoc.returncode == 0, res_adhoc.stderr
    adhoc_call = log_file.read_text(encoding="utf-8").strip()
    assert "--timestamp=none" in adhoc_call
    assert " --timestamp " not in f" {adhoc_call} "

    log_file.unlink()
    res_cert = subprocess.run(
        ["/bin/bash", str(harness)],
        env={**os.environ, "SIGN_IDENTITY": "Developer ID Application: Test (TEAM)"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_cert.returncode == 0, res_cert.stderr
    cert_call = log_file.read_text(encoding="utf-8").strip()
    assert " --timestamp " in f" {cert_call} "
    assert "--timestamp=none" not in cert_call


def test_p1_01_build_app_dmg_dmg_path_after_runtime_metadata_and_appkit(tmp_path: Path) -> None:
    """DMG_PATH must be computed after PACKAGE_METADATA resolves APP_VERSION, keeping AppKit LDFLAGS."""
    script_text = (REPO_ROOT / "scripts/build_app_dmg.sh").read_text(encoding="utf-8")
    assert "-Wl,-needed_framework,AppKit" in script_text

    metadata_pos = script_text.index('read -r APP_VERSION BUILD_NUMBER <<< "$PACKAGE_METADATA"')
    dmg_path_pos = script_text.index('local DMG_PATH="$PROJECT_ROOT/build/${APP_NAME}-${APP_VERSION}-${TARGET_ARCH}.dmg"')
    assert dmg_path_pos > metadata_pos

    # Exercise the actual slice in bash with a mocked package_metadata.py
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "package_metadata.py").write_text(
        'import sys\nprint("9.4.2 77")\n',
        encoding="utf-8",
    )
    meta_slice = _extract_block(
        script_text,
        '    export LDFLAGS="${LDFLAGS:-} -Wl,-needed_framework,AppKit"',
        '    "${PYTHON_BIN:-python3}" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py"',
    )
    harness = tmp_path / "test_dmg_path.sh"
    harness.write_text(
        "#!/bin/bash\n"
        "set -eo pipefail\n"
        f'PROJECT_ROOT="{tmp_path}"\n'
        'VENV_PYTHON="python3"\n'
        'APP_NAME="ATBCmder"\n'
        'APP_VERSION="2.9.0"\n'
        'TARGET_ARCH="arm64"\n'
        "run_fn() {\n"
        + meta_slice
        + '\nprintf "DMG_PATH=%s\\nLDFLAGS=%s\\n" "$DMG_PATH" "$LDFLAGS"\n'
        "}\nrun_fn\n",
        encoding="utf-8",
    )
    res = subprocess.run(["/bin/bash", str(harness)], capture_output=True, text=True, timeout=10)
    assert res.returncode == 0, res.stderr
    assert f"DMG_PATH={tmp_path}/build/ATBCmder-9.4.2-arm64.dmg" in res.stdout
    assert "-Wl,-needed_framework,AppKit" in res.stdout


def test_p1_01_build_app_dmg_notary_precedence_and_adhoc_skip(tmp_path: Path) -> None:
    """APPLE_ID/APPLE_PASSWORD must not be shadowed by DEFAULT_NOTARY_PROFILE, and '-' skips notarization."""
    script_text = (REPO_ROOT / "scripts/build_app_dmg.sh").read_text(encoding="utf-8")
    notary_defaults = _extract_block(script_text, 'DEFAULT_NOTARY_PROFILE=', '# ==========================================\n# 1. Configuration')
    notary_block = _extract_block(script_text, '    local NOTARY_CMD=""', '\n    # SHA-256 sidecar')

    xcrun_log = tmp_path / "xcrun.log"
    harness = tmp_path / "test_notary.sh"
    harness.write_text(
        "#!/bin/bash\n"
        "set -eo pipefail\n"
        + notary_defaults
        + "\nxcrun() {\n"
        f'    printf "%s\\n" "$*" >> "{xcrun_log}"\n'
        '    if [ "$1" = "notarytool" ]; then\n'
        '        echo "status: Accepted"\n'
        "    fi\n"
        "    return 0\n"
        "}\n"
        'DMG_PATH="/tmp/test.dmg"\n'
        'TEAM_ID="WC7C59Q92T"\n'
        "run_notary() {\n"
        + notary_block
        + "\n}\nrun_notary\n",
        encoding="utf-8",
    )

    base_env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"NOTARY_PROFILE", "APPLE_ID", "APPLE_PASSWORD", "SIGN_IDENTITY"}
    }

    # 1. Ad-hoc SIGN_IDENTITY="-" skips notarization even if APPLE_ID/APPLE_PASSWORD are set
    res_adhoc = subprocess.run(
        ["/bin/bash", str(harness)],
        env={**base_env, "SIGN_IDENTITY": "-", "APPLE_ID": "a@b.com", "APPLE_PASSWORD": "secret"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_adhoc.returncode == 0, res_adhoc.stderr
    assert "Skipping notarization" in res_adhoc.stdout
    assert not xcrun_log.exists()

    # 2. Real cert + APPLE_ID/APPLE_PASSWORD + unset NOTARY_PROFILE -> uses apple-id (not shadowed!)
    res_apple_id = subprocess.run(
        ["/bin/bash", str(harness)],
        env={
            **base_env,
            "SIGN_IDENTITY": "Developer ID Application: Test (WC7C59Q92T)",
            "APPLE_ID": "dev@example.com",
            "APPLE_PASSWORD": "app-pw",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_apple_id.returncode == 0, res_apple_id.stderr
    calls = xcrun_log.read_text(encoding="utf-8")
    assert "--apple-id dev@example.com --password app-pw --team-id WC7C59Q92T" in calls
    assert "--keychain-profile" not in calls

    # 3. Explicit NOTARY_PROFILE takes priority over APPLE_ID/APPLE_PASSWORD
    xcrun_log.unlink()
    res_explicit_prof = subprocess.run(
        ["/bin/bash", str(harness)],
        env={
            **base_env,
            "SIGN_IDENTITY": "Developer ID Application: Test (WC7C59Q92T)",
            "NOTARY_PROFILE": "explicit-prof",
            "APPLE_ID": "dev@example.com",
            "APPLE_PASSWORD": "app-pw",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_explicit_prof.returncode == 0, res_explicit_prof.stderr
    calls = xcrun_log.read_text(encoding="utf-8")
    assert "--keychain-profile explicit-prof" in calls
    assert "--apple-id" not in calls

    # 4. Neither NOTARY_PROFILE nor APPLE_ID -> falls back to DEFAULT_NOTARY_PROFILE
    xcrun_log.unlink()
    res_default_prof = subprocess.run(
        ["/bin/bash", str(harness)],
        env={
            **base_env,
            "SIGN_IDENTITY": "Developer ID Application: Test (WC7C59Q92T)",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_default_prof.returncode == 0, res_default_prof.stderr
    calls = xcrun_log.read_text(encoding="utf-8")
    assert "--keychain-profile ATBCmder-Build-IMG-profile" in calls


# ---------------------------------------------------------------------------
# P1-02: .github/workflows/build-dmg-x86.yml & scripts/ci/build_target.sh
# ---------------------------------------------------------------------------

def test_p1_02_build_dmg_x86_workflow_timeout_and_skip_signing_env() -> None:
    wf_path = REPO_ROOT / ".github/workflows/build-dmg-x86.yml"
    text = wf_path.read_text(encoding="utf-8")
    data = yaml.safe_load(text)

    job = data["jobs"]["build-x86-dmg"]
    assert job["timeout-minutes"] == 180

    build_step = next(s for s in job["steps"] if s.get("name") == "Compile and Package x86_64 DMG")
    step_env = build_step["env"]
    assert "SKIP_SIGNING" in step_env
    assert "fromJSON(inputs.skip_signing)" in step_env["SKIP_SIGNING"]
    assert "'true'" in step_env["SKIP_SIGNING"]
    assert "'false'" in step_env["SKIP_SIGNING"]

    # Retry resilience preserved
    assert "overwrite: true" in text
    assert "Retry Upload" in text
    assert "sleep 10" in text
    assert "continue-on-error: true" in text


def test_p1_02_build_target_skip_signing_and_timestamp_behavior(tmp_path: Path) -> None:
    """SKIP_SIGNING=true skips Keychain lookup, sets DEV_ID_CERT='-', uses --timestamp=none, and skips notarization."""
    script_text = (REPO_ROOT / "scripts/ci/build_target.sh").read_text(encoding="utf-8")

    cert_block = _extract_block(script_text, "# Resolve Developer ID certificate", 'echo "🔐 Signing identity:')
    sign_fn = _extract_block(script_text, "sign_file_with_retry() {", 'echo "   -> Signing internal libraries')
    notary_block = _extract_block(script_text, "# Notarization", '\necho "🎉 Successfully built DMG:')

    sec_log = tmp_path / "security.log"
    cs_log = tmp_path / "codesign.log"
    xcrun_log = tmp_path / "xcrun.log"

    harness = tmp_path / "test_build_target_sign.sh"
    harness.write_text(
        "#!/usr/bin/env bash\n"
        "set -eo pipefail\n"
        'TEAM_ID="WC7C59Q92T"\n'
        'DMG_PATH="/tmp/fake.dmg"\n'
        "security() {\n"
        f'    printf "%s\\n" "$*" >> "{sec_log}"\n'
        '    printf "%s\\n" "${MOCK_SECURITY_OUT:-}"\n'
        "}\n"
        "codesign() {\n"
        f'    printf "%s\\n" "$*" >> "{cs_log}"\n'
        "    return 0\n"
        "}\n"
        "xcrun() {\n"
        f'    printf "%s\\n" "$*" >> "{xcrun_log}"\n'
        "    return 0\n"
        "}\n"
        + cert_block
        + '\necho "CERT=$DEV_ID_CERT"\n'
        + sign_fn
        + '\nsign_file_with_retry "/tmp/fake.app" "yes" --options runtime\n'
        + notary_block
        + "\n",
        encoding="utf-8",
    )

    # 1. SKIP_SIGNING=true skips security entirely, signs with '-' & --timestamp=none, skips notarization
    res_skip = subprocess.run(
        ["/bin/bash", str(harness)],
        env={
            **os.environ,
            "SKIP_SIGNING": "true",
            "MOCK_SECURITY_OUT": '  1) ABC "Developer ID Application: Should Not Use (WC7C59Q92T)"',
            "APPLE_ID": "dev@example.com",
            "APPLE_PASSWORD": "secret",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_skip.returncode == 0, res_skip.stderr
    assert "CERT=-" in res_skip.stdout
    assert not sec_log.exists(), "Keychain lookup must be skipped when SKIP_SIGNING=true"
    assert not xcrun_log.exists(), "Notarization must be skipped when DEV_ID_CERT='-'"
    cs_call = cs_log.read_text(encoding="utf-8").strip()
    assert "--timestamp=none --sign -" in cs_call
    assert " --timestamp " not in f" {cs_call} "

    # 2. SKIP_SIGNING=false with empty Keychain -> fallback '-' & --timestamp=none
    cs_log.unlink()
    res_no_cert = subprocess.run(
        ["/bin/bash", str(harness)],
        env={**os.environ, "SKIP_SIGNING": "false", "MOCK_SECURITY_OUT": "0 valid identities found"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_no_cert.returncode == 0, res_no_cert.stderr
    assert "CERT=-" in res_no_cert.stdout
    assert sec_log.exists()
    assert "--timestamp=none --sign -" in cs_log.read_text(encoding="utf-8")

    # 3. SKIP_SIGNING=false with Developer ID cert -> uses cert & --timestamp
    sec_log.unlink()
    cs_log.unlink()
    res_with_cert = subprocess.run(
        ["/bin/bash", str(harness)],
        env={
            **os.environ,
            "SKIP_SIGNING": "false",
            "MOCK_SECURITY_OUT": '  1) ABC "Developer ID Application: Valid Cert (WC7C59Q92T)"',
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_with_cert.returncode == 0, res_with_cert.stderr
    assert "CERT=Developer ID Application: Valid Cert (WC7C59Q92T)" in res_with_cert.stdout
    cs_call_cert = cs_log.read_text(encoding="utf-8")
    assert " --timestamp " in f" {cs_call_cert} "
    assert "--timestamp=none" not in cs_call_cert


# ---------------------------------------------------------------------------
# P2-01 & P2-06: .github/workflows/test.yml & testx86.yml
# ---------------------------------------------------------------------------

def test_p2_01_and_p2_06_test_workflows() -> None:
    test_yml = (REPO_ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
    test_data = yaml.safe_load(test_yml)
    arm_job = test_data["jobs"]["test"]
    assert "if" not in arm_job
    assert "Merge pull request" not in test_yml
    assert "Merge branch" not in test_yml
    assert arm_job["timeout-minutes"] == 90
    assert 'pip install -e ".[test]"' in test_yml
    assert "pip install 'nuitka==4.2.2' ebooklib pypdf lupa" in test_yml
    assert "macos-latest" in str(arm_job["runs-on"])
    assert "self-hosted" in str(arm_job["runs-on"])

    testx86_yml = (REPO_ROOT / ".github/workflows/testx86.yml").read_text(encoding="utf-8")
    testx86_data = yaml.safe_load(testx86_yml)
    x86_job = testx86_data["jobs"]["test"]
    assert x86_job["timeout-minutes"] == 120
    assert 'pip install -e ".[test]"' in testx86_yml
    assert "pip install 'nuitka==4.2.2' ebooklib pypdf lupa" in testx86_yml

    step_names = [s.get("name", "") for s in x86_job["steps"]]
    assert "Lint with ruff" in step_names
    assert "Run pytest" in step_names
    assert step_names.index("Lint with ruff") < step_names.index("Run pytest")
    ruff_step = next(s for s in x86_job["steps"] if s.get("name") == "Lint with ruff")
    assert "ruff check src" in ruff_step["run"]


# ---------------------------------------------------------------------------
# P2-08: scripts/build_app_nuitka_for_store.sh
# ---------------------------------------------------------------------------

def test_p2_08_store_build_target_arch_wiring_and_execution(tmp_path: Path) -> None:
    script_text = (REPO_ROOT / "scripts/build_app_nuitka_for_store.sh").read_text(encoding="utf-8")
    assert "-Wl,-needed_framework,AppKit" in script_text
    assert "--macos-target-arch=\"$TARGET_ARCH\"" in script_text
    assert 'build_atbsys_bridge.py" --check --arch "$TARGET_ARCH"' in script_text

    target_def_pos = script_text.index('TARGET_ARCH="${TARGET_ARCH:-$(uname -m)}"')
    bridge_check_pos = script_text.index('build_atbsys_bridge.py" --check --arch "$TARGET_ARCH"')
    nuitka_arch_pos = script_text.index('--macos-target-arch="$TARGET_ARCH"')
    swift_section_pos = script_text.index("SWIFT_DYLIB=")
    assert target_def_pos < bridge_check_pos < nuitka_arch_pos < swift_section_pos
    assert 'TARGET_ARCH="$(uname -m)"' not in script_text[swift_section_pos:]

    # Exercise the actual Nuitka prep & invocation slice in bash with fake Python/scripts
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "package_metadata.py").write_text('print("2.9.1 55")\n', encoding="utf-8")
    bridge_log = tmp_path / "bridge.log"
    (scripts_dir / "build_atbsys_bridge.py").write_text(
        f'import sys\nopen({str(bridge_log)!r}, "w").write(" ".join(sys.argv[1:]))\n',
        encoding="utf-8",
    )
    (scripts_dir / "check_cloud_dependencies.py").write_text("pass\n", encoding="utf-8")

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    nuitka_log = tmp_path / "nuitka.log"
    fake_python = fake_bin / "python3"
    fake_python.write_text(
        "#!/usr/bin/env python3\n"
        "import os, runpy, sys\n"
        "if sys.argv[1:3] == ['-m', 'nuitka']:\n"
        f"    with open({str(nuitka_log)!r}, 'w') as f:\n"
        "        f.write(os.environ.get('LDFLAGS', '') + '\\n' + ' '.join(sys.argv[3:]))\n"
        "else:\n"
        "    script = sys.argv[1]\n"
        "    sys.argv = sys.argv[1:]\n"
        "    runpy.run_path(script, run_name='__main__')\n",
        encoding="utf-8",
    )
    fake_python.chmod(0o755)

    compile_slice = _extract_block(
        script_text,
        '    export LDFLAGS="${LDFLAGS:-} -Wl,-needed_framework,AppKit"',
        '\nAPP_BUNDLE="$OUTPUT_DIR/${APP_NAME}.app"',
    )
    harness = tmp_path / "test_store_arch.sh"
    harness.write_text(
        "#!/bin/bash\n"
        "set -e\n"
        f'PROJECT_ROOT="{tmp_path}"\n'
        f'VENV_PYTHON="{fake_python}"\n'
        f'PYTHON_BIN="{fake_python}"\n'
        'APP_NAME="ATBCmder"\n'
        'ICON_PATH="resource/AppIcon.icns"\n'
        'ENTRY_POINT="run_atbcmder.py"\n'
        f'OUTPUT_DIR="{tmp_path}/build"\n'
        'EPUB_ARGS=()\n'
        'EXTRA_BUILD_ARGS=()\n'
        + compile_slice
        + '\necho "FINAL_TARGET_ARCH=$TARGET_ARCH"\n',
        encoding="utf-8",
    )

    # 1. Explicit TARGET_ARCH=x86_64 propagates to bridge check and nuitka
    res_x86 = subprocess.run(
        ["/bin/bash", str(harness)],
        env={**os.environ, "TARGET_ARCH": "x86_64"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_x86.returncode == 0, res_x86.stderr
    assert "FINAL_TARGET_ARCH=x86_64" in res_x86.stdout
    assert "--check --arch x86_64" in bridge_log.read_text(encoding="utf-8")
    nuitka_text = nuitka_log.read_text(encoding="utf-8")
    assert "-Wl,-needed_framework,AppKit" in nuitka_text
    assert "--macos-target-arch=x86_64" in nuitka_text

    # 2. Unset TARGET_ARCH defaults to host uname -m
    bridge_log.unlink()
    nuitka_log.unlink()
    clean_env = {k: v for k, v in os.environ.items() if k != "TARGET_ARCH"}
    res_host = subprocess.run(
        ["/bin/bash", str(harness)],
        env=clean_env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res_host.returncode == 0, res_host.stderr
    host_arch = platform.machine()
    assert f"FINAL_TARGET_ARCH={host_arch}" in res_host.stdout
    assert f"--check --arch {host_arch}" in bridge_log.read_text(encoding="utf-8")
    assert f"--macos-target-arch={host_arch}" in nuitka_log.read_text(encoding="utf-8")
