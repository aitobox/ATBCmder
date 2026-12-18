"""The Linux CI workflow runs the same gates as macOS CI, on an Ubuntu runner."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
import yaml

from tests._paths import REPO_ROOT

WORKFLOWS = REPO_ROOT / ".github" / "workflows"
LINUX_WORKFLOW = WORKFLOWS / "test-linux.yml"
MACOS_WORKFLOWS = ("test.yml", "testx86.yml", "release.yml", "build-dmg-x86.yml")


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _steps_text(job: dict) -> str:
    return "\n".join(str(step.get("run", "")) for step in job.get("steps", []))


def test_linux_workflow_parses_and_runs_on_ubuntu():
    data = _load(LINUX_WORKFLOW)
    assert data["name"] == "Test on x86_64 Linux"
    triggers = data.get("on") or data.get(True)
    assert triggers["push"]["branches"] == ["main"]
    assert "pull_request" in triggers and "workflow_dispatch" in triggers
    for trigger in ("push", "pull_request"):
        assert "docs/**" in triggers[trigger]["paths-ignore"]

    job = data["jobs"]["test"]
    assert job["runs-on"] == "ubuntu-24.04"
    assert job["env"]["QT_QPA_PLATFORM"] == "offscreen"
    assert job["env"]["PYTHONPATH"] == "src:."
    assert data["permissions"] == {"contents": "read"}


def test_linux_workflow_runs_every_gate():
    job = _load(LINUX_WORKFLOW)["jobs"]["test"]
    uses = [step.get("uses", "") for step in job["steps"]]
    assert "actions/checkout@v4" in uses
    setup_go = next(step for step in job["steps"] if step.get("uses", "").startswith("actions/setup-go"))
    assert setup_go["with"]["go-version-file"] == "src/atbsys-bridge/.go-version"

    text = _steps_text(job)
    assert "apt-get install" in text and "libxcb-cursor0" in text
    assert "go test ./..." in text
    assert "CGO_ENABLED=0 go build -o bin/atbsys ." in text
    assert 'pip install -e ".[test,lua,pdf-search,epub]"' in text
    assert "ruff check src" in text
    assert "python -m scripts.ci.pyright_gate" in text
    assert "python -m pytest tests/" in text
    assert "-n auto" in text and "--dist loadscope" in text


def test_macos_workflows_stay_on_macos():
    for name in MACOS_WORKFLOWS:
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        _load(WORKFLOWS / name)
        assert "ubuntu" not in text, f"{name} gained a Linux runner"
        assert "macos" in text.lower(), f"{name} lost its macOS runner"


RELEASE_WORKFLOW = WORKFLOWS / "release-linux.yml"
SMOKE_SCRIPT = REPO_ROOT / "scripts" / "linux" / "smoke_test_packages.sh"


def test_linux_release_workflow_triggers_on_workflow_call_and_manually():
    data = _load(RELEASE_WORKFLOW)
    triggers = data.get("on") or data.get(True)
    assert "push" not in triggers
    assert "workflow_call" in triggers
    assert triggers["workflow_call"]["inputs"]["build_arm64"]["default"] is True
    assert "workflow_dispatch" in triggers
    build_arm64 = triggers["workflow_dispatch"]["inputs"]["build_arm64"]
    assert build_arm64["type"] == "boolean" and build_arm64["default"] is True
    assert data["permissions"] == {"contents": "read"}
    assert data["env"]["NUITKA_VERSION"] == "4.2.2"


def test_linux_release_builds_in_manylinux_and_signs_every_package():
    job = _load(RELEASE_WORKFLOW)["jobs"]["build-packages"]
    assert job["runs-on"] == "ubuntu-24.04"
    assert job["container"] == "quay.io/pypa/manylinux_2_28_x86_64"
    assert job["env"]["PYTHON_BIN"] == "/opt/python/cp312-cp312/bin/python"
    text = _steps_text(job)
    assert '"nuitka==${NUITKA_VERSION}"' in text
    order = ["build_atbsys_linux.sh", "build_nuitka_linux.sh", "prune_linux_bundle.sh",
             "verify_linux_abi.py --arch x86_64", "package_all_linux.sh", "sign_artifacts.py"]
    positions = [text.index(name) for name in order]
    assert positions == sorted(positions)
    assert "dnf install -y epel-release" in text and "xcb-util-cursor" in text
    assert "libzstd" in text and "libatomic" in text
    assert "static-libs-for-embedding-only.tar.xz" in text
    package = next(step for step in job["steps"] if "package_all_linux.sh" in str(step.get("run", "")))
    assert package["env"] == {"TARGET_ARCH": "x86_64", "PACKAGE_FORMATS": "all"}
    sign = next(step for step in job["steps"] if "sign_artifacts.py" in str(step.get("run", "")))
    assert sign["env"]["LINUX_UPDATE_SIGNING_KEY"] == "${{ secrets.LINUX_UPDATE_SIGNING_KEY }}"
    upload = next(step for step in job["steps"] if step.get("uses", "").startswith("actions/upload-artifact"))
    assert upload["with"]["name"] == "linux-packages-x86_64"
    paths = upload["with"]["path"]
    for pattern in ("*.tar.gz", "*.AppImage", "*.deb", "*.rpm", "*.sha256", "*.sig", "PKGBUILD", ".SRCINFO"):
        assert pattern in paths, pattern
    assert upload["with"]["if-no-files-found"] == "error"


def test_linux_release_smoke_tests_every_distribution():
    job = _load(RELEASE_WORKFLOW)["jobs"]["smoke-test"]
    assert job["needs"] == "build-packages"
    assert job["container"] == "${{ matrix.image }}"
    matrix = {entry["image"]: entry["formats"].split() for entry in job["strategy"]["matrix"]["include"]}
    assert matrix == {
        "debian:12": ["deb", "appimage"],
        "ubuntu:22.04": ["deb", "appimage"],
        "fedora:latest": ["rpm-dnf"],
        "opensuse/leap:15.6": ["rpm-zypper"],
    }
    run = next(step for step in job["steps"] if "smoke_test_packages.sh" in str(step.get("run", "")))
    assert run["env"]["QT_QPA_PLATFORM"] == "offscreen"
    download = next(step for step in job["steps"] if step.get("uses", "").startswith("actions/download-artifact"))
    assert download["with"]["name"] == "linux-packages-x86_64"


ARM64_GATE = "inputs.build_arm64 != false"


def test_linux_release_builds_the_arm64_tarball_on_debian_11():
    data = _load(RELEASE_WORKFLOW)
    assert data["env"]["ARM64_PYSIDE6_VERSION"] == "6.8.0.2"
    job = data["jobs"]["build-packages-arm64"]
    assert job["if"] == ARM64_GATE
    assert job["runs-on"] == "ubuntu-24.04-arm"
    assert job["container"] == "python:3.12-bullseye"
    assert "permissions" not in job
    text = _steps_text(job)
    for pin in ("PySide6==${ARM64_PYSIDE6_VERSION}", "shiboken6==${ARM64_PYSIDE6_VERSION}"):
        assert pin in text, pin
    assert "-c /tmp/arm64-constraints.txt -e ." in text
    assert "libxcb-cursor0" in text
    assert "libzstd1" in text and "libatomic1" in text
    for pkg in ("libbrotli1", "libsm6", "libice6", "libtiff5", "libwebp6", "libwebpdemux2", "libwebpmux3"):
        assert pkg in text, pkg
    order = ["build_atbsys_linux.sh", "build_nuitka_linux.sh", "prune_linux_bundle.sh",
             "verify_linux_abi.py --arch arm64", "package_all_linux.sh", "sign_artifacts.py"]
    positions = [text.index(name) for name in order]
    assert positions == sorted(positions)
    atbsys = next(step for step in job["steps"] if "build_atbsys_linux.sh" in str(step.get("run", "")))
    assert atbsys["env"] == {"GOARCH": "arm64"}
    nuitka_step = next(step for step in job["steps"] if "build_nuitka_linux.sh" in str(step.get("run", "")))
    assert nuitka_step["env"] == {"NUITKA_JOBS": "2", "NUITKA_LOW_MEMORY": "1"}
    package = next(step for step in job["steps"] if "package_all_linux.sh" in str(step.get("run", "")))
    assert package["env"] == {"TARGET_ARCH": "arm64", "PACKAGE_FORMATS": "all"}
    assert "nfpm" in text
    assert "sign_artifacts.py build/linux/out" in text
    upload = next(step for step in job["steps"] if step.get("uses", "").startswith("actions/upload-artifact"))
    assert upload["with"]["name"] == "linux-packages-arm64"
    for pattern in ("*.tar.gz", "*.deb", "*.rpm", "*.sha256", "*.sig"):
        assert pattern in upload["with"]["path"], pattern
    assert upload["with"]["if-no-files-found"] == "error"


def test_linux_release_smoke_tests_arm64_deb_and_rpm():
    job = _load(RELEASE_WORKFLOW)["jobs"]["smoke-test-arm64"]
    assert job["needs"] == "build-packages-arm64"
    assert job["if"] == ARM64_GATE
    assert job["runs-on"] == "ubuntu-24.04-arm"
    matrix = {entry["image"]: entry["formats"].split() for entry in job["strategy"]["matrix"]["include"]}
    assert matrix == {
        "debian:12": ["deb"],
        "ubuntu:22.04": ["deb"],
        "fedora:latest": ["rpm-dnf"],
        "opensuse/leap:15.6": ["rpm-zypper"],
    }
    run = next(step for step in job["steps"] if "smoke_test_packages.sh" in str(step.get("run", "")))
    assert run["env"] == {"QT_QPA_PLATFORM": "offscreen", "TARGET_ARCH": "arm64"}


@pytest.mark.parametrize(("job_name", "needs", "runner", "arch", "images"), [
    ("smoke-test-tarball-x86_64", "build-packages", "ubuntu-24.04", "x86_64",
     ["almalinux:8", "ubuntu:20.04", "ubuntu:24.04", "fedora:latest"]),
    ("smoke-test-tarball-arm64", "build-packages-arm64", "ubuntu-24.04-arm", "arm64",
     ["debian:11", "ubuntu:20.04", "ubuntu:24.04", "fedora:latest"]),
])
def test_linux_release_smoke_tests_tarballs_in_clean_containers(job_name, needs, runner, arch, images):
    job = _load(RELEASE_WORKFLOW)["jobs"][job_name]
    assert job["needs"] == needs
    assert job["runs-on"] == runner
    assert job["container"] == "${{ matrix.image }}"
    assert job["strategy"]["matrix"]["image"] == images
    if arch == "arm64":
        assert job["if"] == ARM64_GATE
    download = next(step for step in job["steps"] if step.get("uses", "").startswith("actions/download-artifact"))
    assert download["with"]["name"] == f"linux-packages-{arch}"
    run = next(step for step in job["steps"] if "smoke_test_packages.sh" in str(step.get("run", "")))
    assert run["run"].strip().endswith("dist tarball-clean")
    assert run["env"] == {"QT_QPA_PLATFORM": "offscreen", "TARGET_ARCH": arch}


def test_linux_release_publishes_merged_packages_after_smoke_tests():
    data = _load(RELEASE_WORKFLOW)
    jobs = data["jobs"]
    publishers = [name for name, job in jobs.items() if job.get("permissions")]
    assert publishers == ["publish-linux-release"]
    job = jobs["publish-linux-release"]
    assert job["permissions"] == {"contents": "write"}
    assert job["needs"] == ["smoke-test", "smoke-test-tarball-x86_64", "build-packages-arm64",
                            "smoke-test-arm64", "smoke-test-tarball-arm64"]
    condition = " ".join(job["if"].split())
    for clause in ("always()", "!contains(needs.*.result, 'failure')", "!contains(needs.*.result, 'cancelled')",
                   "needs.smoke-test.result == 'success'", "needs.smoke-test-tarball-x86_64.result == 'success'"):
        assert clause in condition, clause
    downloads = [step for step in job["steps"] if step.get("uses", "").startswith("actions/download-artifact")]
    assert [step["with"]["name"] for step in downloads] == ["linux-packages-x86_64", "linux-packages-arm64"]
    assert all(step["with"]["path"] == "release_assets" for step in downloads)
    assert downloads[1]["if"] == "needs.smoke-test-arm64.result == 'success' && needs.smoke-test-tarball-arm64.result == 'success'"
    repo_step = next(step for step in job["steps"] if "build_linux_repos.sh" in str(step.get("run", "")))
    repo_run = str(repo_step["run"])
    assert repo_run.index("build_linux_repos.sh") < repo_run.index("sign_artifacts.py")
    uploads = [step for step in job["steps"] if step.get("uses", "").startswith("actions/upload-artifact")]
    assert [u["with"]["name"] for u in uploads] == ["linux-packages", "linux-repo-pages"]
    assert uploads[0]["with"]["path"] == "release_assets/*"
    assert uploads[1]["if"] == "steps.build-repos.outputs.has_pages == 'true'"
    release = next(step for step in job["steps"] if step.get("uses") == "softprops/action-gh-release@v2")
    assert release["if"] == "startsWith(github.ref, 'refs/tags/') && github.event_name != 'workflow_call'"
    assert release["with"]["files"] == "release_assets/*"


CHANNELS_WORKFLOW = WORKFLOWS / "publish-linux-channels.yml"


def test_publish_linux_channels_workflow_supports_call_and_dispatch_with_graceful_secret_skip():
    data = _load(CHANNELS_WORKFLOW)
    triggers = data.get("on") or data.get(True)
    assert "workflow_call" in triggers
    assert "workflow_dispatch" in triggers
    assert "release_tag" in triggers["workflow_dispatch"]["inputs"]
    assert data["permissions"] == {"contents": "read"}

    repos_job = data["jobs"]["deploy-linux-repos"]
    assert repos_job["permissions"] == {"contents": "write", "pages": "write", "id-token": "write"}
    assert repos_job["environment"]["name"] == "github-pages"
    repos_text = _steps_text(repos_job)
    assert "LINUX_REPO_GPG_PRIVATE_KEY" in repos_text
    assert "enabled=false" in repos_text
    assert "actions/runs/${GITHUB_RUN_ID}/artifacts" in repos_text
    upload_pages = next(s for s in repos_job["steps"] if s.get("uses", "").startswith("actions/upload-pages-artifact"))
    assert upload_pages["with"]["name"] == "github-pages-${{ github.run_attempt }}"
    deploy_steps = [s for s in repos_job["steps"] if s.get("uses", "").startswith("actions/deploy-pages")]
    assert len(deploy_steps) == 2
    assert all(s["with"]["artifact_name"] == "github-pages-${{ github.run_attempt }}" for s in deploy_steps)

    aur_job = data["jobs"]["publish-aur"]
    assert aur_job["permissions"] == {"contents": "read"}
    aur_text = _steps_text(aur_job)
    assert "AUR_SSH_PRIVATE_KEY" in aur_text
    assert "enabled=false" in aur_text
    assert "publish_aur.sh" in aur_text


def test_smoke_script_checks_version_licenses_install_source_and_headless_start():
    text = SMOKE_SCRIPT.read_text(encoding="utf-8")
    for needle in ("--version", "--smoke-test", "/usr/share/licenses/atbcmder/LICENSE",
                   "/usr/share/licenses/atbcmder/LICENSE-COMMERCIAL.md", "install_source",
                   "apt-get install -y", "dnf install -y", "zypper --non-interactive install --allow-unsigned-rpm",
                   "--appimage-extract-and-run", "export QT_QPA_PLATFORM=offscreen"):
        assert needle in text, needle
    for call in ("check_system_install deb", "check_system_install rpm",
                 'install_source" appimage', 'install_source" tarball'):
        assert call in text, call
    subprocess.run(["bash", "-n", str(SMOKE_SCRIPT)], check=True)


def test_smoke_script_tests_the_tarball_in_a_clean_container():
    text = SMOKE_SCRIPT.read_text(encoding="utf-8")
    assert "tarball-clean)" in text
    assert 'ATBCmder-*-linux-${TARGET_ARCH}.tar.gz' in text
    for package in ("libegl1", "libgl1", "libfontconfig1", "libdbus-1-3", "libxkbcommon0", "libxkbcommon-x11-0",
                    "libgssapi-krb5-2", "libpulse0",
                    "mesa-libEGL", "mesa-libGL", "fontconfig", "dbus-libs", "libxkbcommon", "libxkbcommon-x11",
                    "krb5-libs", "pulseaudio-libs"):
        assert package in text, package
    clean = text[text.index("install_bare_desktop_runtime() {"):text.index("# Fail when ldd")]
    for forbidden in ("libxcb-cursor0", "xcb-util-cursor", ".deb", ".rpm"):
        assert forbidden not in clean, forbidden
    for check in ('"$app/bin/atbcmder"', '"$link_dir/atbcmder" --version', '"$app/ATBCmder" --version',
                  '"$app/atbsys" --version', '"$app/README.txt"', "check_ldd", "libqxcb.so", "not found"):
        assert check in text, check


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux-only: GNU tools")
def test_smoke_script_runs_an_arm64_tarball(tmp_path):
    build_dir = tmp_path / "build"
    dist = build_dir / "atbcmder.dist"
    (dist / "PySide6" / "qt-plugins" / "platforms").mkdir(parents=True)
    (dist / "PySide6" / "qt-plugins" / "platforms" / "libqxcb.so").write_text("plugin", encoding="utf-8")
    (dist / "ATBCmder").write_text(
        '#!/bin/sh\ncase "$1" in --version) echo "ATBCmder 9.8.7";; --smoke-test) echo ok;; esac\n',
        encoding="utf-8")
    (dist / "atbsys").write_text("#!/bin/sh\necho atbsys 1.0\n", encoding="utf-8")
    for name in ("ATBCmder", "atbsys"):
        (dist / name).chmod(0o755)
    env = dict(os.environ, LINUX_BUILD_DIR=str(build_dir), APP_VERSION="9.8.7", PYTHON_BIN=sys.executable,
               TARGET_ARCH="arm64", PACKAGE_FORMATS="tarball", SMOKE_LINK_DIR=str(tmp_path / "links"))
    subprocess.run(["bash", str(REPO_ROOT / "scripts" / "linux" / "package_all_linux.sh")], check=True, env=env,
                   cwd=REPO_ROOT, capture_output=True)
    (tmp_path / "links").mkdir()
    result = subprocess.run(["bash", str(SMOKE_SCRIPT), str(build_dir / "out"), "tarball"], env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "tarball passed" in result.stdout
    assert (tmp_path / "links" / "atbcmder").is_symlink()


PACKAGE_WORKFLOW = WORKFLOWS / "package-linux.yml"


def test_manual_linux_package_workflow_is_dispatch_only_and_matches_release_pins():
    data = _load(PACKAGE_WORKFLOW)
    release_data = _load(RELEASE_WORKFLOW)
    assert data["name"] == "Package Linux (Manual)"
    triggers = data.get("on") or data.get(True)
    assert set(triggers) == {"workflow_dispatch"}
    inputs = triggers["workflow_dispatch"]["inputs"]
    for name in ("build_x86_64", "build_arm64", "run_smoke_tests"):
        assert inputs[name]["type"] == "boolean" and inputs[name]["default"] is True

    assert data["permissions"] == {"contents": "read"}
    for env_key in ("NUITKA_VERSION", "NFPM_VERSION", "ARM64_PYSIDE6_VERSION"):
        assert data["env"][env_key] == release_data["env"][env_key]

    jobs = data["jobs"]
    assert all("permissions" not in job for job in jobs.values())
    assert "gh-release" not in PACKAGE_WORKFLOW.read_text(encoding="utf-8")
    assert jobs["collect-linux-packages"]["needs"] == [
        "build-x86_64", "build-arm64", "smoke-test-x86_64", "smoke-test-arm64",
        "smoke-test-tarball-x86_64", "smoke-test-tarball-arm64",
    ]


@pytest.mark.parametrize(("workflow_path", "job_name"), [
    (RELEASE_WORKFLOW, "smoke-test"),
    (PACKAGE_WORKFLOW, "smoke-test-x86_64"),
])
def test_opensuse_smoke_test_installs_tar_and_gzip_before_checkout(workflow_path, job_name):
    steps = _load(workflow_path)["jobs"][job_name]["steps"]
    prereq_idx = next(
        idx for idx, step in enumerate(steps)
        if "zypper --non-interactive install --no-recommends tar gzip" in str(step.get("run", ""))
    )
    checkout_idx = next(
        idx for idx, step in enumerate(steps)
        if str(step.get("uses", "")).startswith("actions/checkout")
    )
    assert prereq_idx < checkout_idx
    assert steps[prereq_idx]["shell"] == "sh"
    run_text = str(steps[prereq_idx]["run"])
    assert "cdn.opensuse.org" in run_text
    assert "for attempt in" in run_text


@pytest.mark.parametrize(("workflow_path", "job_name"), [
    (RELEASE_WORKFLOW, "build-packages"),
    (PACKAGE_WORKFLOW, "build-x86_64"),
])
def test_linux_packaging_tool_downloads_retry_transient_http_errors(workflow_path, job_name):
    steps = _load(workflow_path)["jobs"][job_name]["steps"]
    install_step = next(step for step in steps if step.get("name") == "Install packaging tools")
    run_script = str(install_step["run"])
    curl_lines = [line for line in run_script.splitlines() if "curl " in line]
    assert len(curl_lines) == 2
    for line in curl_lines:
        assert "--retry " in line
        assert "--retry-delay " in line
        assert "--retry-all-errors" not in line


@pytest.mark.parametrize(("workflow_path", "job_names"), [
    (RELEASE_WORKFLOW, ("build-packages", "build-packages-arm64")),
    (PACKAGE_WORKFLOW, ("build-x86_64", "build-arm64")),
])
def test_linux_packaging_workflows_configure_timeout_concurrency_and_caches(workflow_path, job_names):
    data = _load(workflow_path)
    assert data["concurrency"]["cancel-in-progress"] is False
    for job_name in job_names:
        job = data["jobs"][job_name]
        assert job["timeout-minutes"] == 180
        assert job["env"]["PIP_CACHE_DIR"] == "/tmp/pip-cache"
        cache_steps = [s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/cache@")]
        assert len(cache_steps) == 2
        cache_paths = "\n".join(str(s["with"]["path"]) for s in cache_steps)
        assert "/tmp/pip-cache" in cache_paths
        assert "/tmp/ccache" in cache_paths
        assert "/root/.cache/Nuitka" in cache_paths
        text = _steps_text(job)
        assert "ccache --set-config=max_size=2G" in text
        assert "ccache --show-stats" in text
