"""tests/test_atbsys_packaging_integration.py

Validates that build scripts and GitHub Actions workflows properly integrate
the atbsys / mole-bridge binary into the macOS application bundle and CI pipeline.
"""

from pathlib import Path
import yaml
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_build_app_dmg_script_has_atbsys_packaging():
    script_path = REPO_ROOT / "scripts" / "build_app_dmg.sh"
    assert script_path.exists()
    content = script_path.read_text(encoding="utf-8")

    assert "scripts/build_atbsys_bridge.py" in content
    assert "atbsys" in content
    assert "mole-bridge" in content
    assert "Contents/Resources/bin" in content
    assert "Contents/MacOS" in content


def test_build_app_nuitka_script_has_atbsys_packaging():
    script_path = REPO_ROOT / "scripts" / "build_app_nuitka.sh"
    assert script_path.exists()
    content = script_path.read_text(encoding="utf-8")

    assert "scripts/build_atbsys_bridge.py" in content
    assert "atbsys" in content
    assert "mole-bridge" in content
    assert "Contents/Resources/bin" in content
    assert "Contents/MacOS" in content


def test_build_app_nuitka_for_store_has_atbsys_packaging():
    script_path = REPO_ROOT / "scripts" / "build_app_nuitka_for_store.sh"
    assert script_path.exists()
    content = script_path.read_text(encoding="utf-8")

    assert "scripts/build_atbsys_bridge.py" in content
    assert "atbsys" in content
    assert "mole-bridge" in content
    assert "Contents/Resources/bin" in content
    assert "Contents/MacOS" in content


def test_ci_build_target_has_atbsys_packaging():
    script_path = REPO_ROOT / "scripts" / "ci" / "build_target.sh"
    assert script_path.exists()
    content = script_path.read_text(encoding="utf-8")

    assert "scripts/build_atbsys_bridge.py" in content
    assert "atbsys" in content
    assert "mole-bridge" in content
    assert "Contents/Resources/bin" in content
    assert "Contents/MacOS" in content


def test_package_store_pkg_signs_resource_binaries():
    script_path = REPO_ROOT / "scripts" / "ci" / "package_store_pkg.sh"
    assert script_path.exists()
    content = script_path.read_text(encoding="utf-8")

    assert "Contents/Resources/bin" in content


def test_store_packaging_scripts_have_helper_sandbox_entitlements():
    """Verify that both store packaging scripts define helper entitlements with sandbox and inherit."""
    for script_rel in [
        "scripts/build_app_nuitka_for_store.sh",
        "scripts/ci/package_store_pkg.sh",
    ]:
        script_path = REPO_ROOT / script_rel
        assert script_path.exists()
        content = script_path.read_text(encoding="utf-8")
        assert "HELPER_ENTITLEMENTS" in content
        assert "com.apple.security.app-sandbox" in content
        assert "com.apple.security.inherit" in content
        assert "Mach-O.*executable" in content


def test_entitlements_helper_plist_file():
    """Verify scripts/entitlements.helper.plist contains app-sandbox and inherit."""
    plist_path = REPO_ROOT / "scripts" / "entitlements.helper.plist"
    assert plist_path.exists()
    content = plist_path.read_text(encoding="utf-8")
    assert "<key>com.apple.security.app-sandbox</key>" in content
    assert "<key>com.apple.security.inherit</key>" in content


def test_dmg_packaging_scripts_sign_helper_with_hardened_runtime():
    """Verify DMG packaging scripts sign helper executables with Hardened Runtime and entitlements."""
    for script_rel in [
        "scripts/build_app_dmg.sh",
        "scripts/ci/build_target.sh",
        "scripts/package_dmg.sh",
    ]:
        script_path = REPO_ROOT / script_rel
        assert script_path.exists()
        content = script_path.read_text(encoding="utf-8")
        assert "Mach-O.*executable" in content
        assert "--options runtime" in content
        assert "--entitlements" in content


def test_test_workflows_have_go_setup_and_daemon_build():
    for wf_file in ["test.yml", "testx86.yml"]:
        wf_path = REPO_ROOT / ".github" / "workflows" / wf_file
        assert wf_path.exists()
        content = wf_path.read_text(encoding="utf-8")
        data = yaml.safe_load(content)

        job_steps = data["jobs"]["test"]["steps"]
        step_uses = [s.get("uses", "") for s in job_steps]

        assert any("setup-go" in u for u in step_uses), f"{wf_file} missing setup-go"
        assert any("build_atbsys.sh" in s.get("run", "") for s in job_steps), f"{wf_file} missing build_atbsys.sh"


def test_build_dmg_x86_workflow_has_go_setup():
    wf_path = REPO_ROOT / ".github" / "workflows" / "build-dmg-x86.yml"
    assert wf_path.exists()
    content = wf_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    job_steps = data["jobs"]["build-x86-dmg"]["steps"]
    step_uses = [s.get("uses", "") for s in job_steps]
    assert any("setup-go" in u for u in step_uses)


def test_release_workflow_has_go_setup():
    wf_path = REPO_ROOT / ".github" / "workflows" / "release.yml"
    assert wf_path.exists()
    content = wf_path.read_text(encoding="utf-8")
    data = yaml.safe_load(content)

    matrix_steps = data["jobs"]["build-matrix"]["steps"]
    step_uses = [s.get("uses", "") for s in matrix_steps]
    assert any("setup-go" in u for u in step_uses)
