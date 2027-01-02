"""Validate .github/workflows/release.yml YAML syntax and job structure."""
import os
import yaml

WORKFLOW_PATH = os.path.abspath(".github/workflows/release.yml")

def test_release_workflow_syntax():
    assert os.path.exists(WORKFLOW_PATH), f"Workflow not found at {WORKFLOW_PATH}"
    with open(WORKFLOW_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    jobs = data.get("jobs", {})
    assert "build-matrix" in jobs
    assert "build-universal-pkg" in jobs
    assert "publish-release" in jobs

    # Verify triggers
    triggers = data.get("on") or data.get(True) or {}
    assert "push" in triggers
    assert "tags" in triggers["push"]
    assert "workflow_dispatch" in triggers
    assert "arm_runner" in triggers["workflow_dispatch"]["inputs"]

    # Verify matrix
    matrix_job = jobs["build-matrix"]
    matrix = matrix_job.get("strategy", {}).get("matrix", {}).get("include", [])
    assert len(matrix) == 4
    targets = [item.get("target") for item in matrix]
    assert "dmg-arm64" in targets
    assert "dmg-x86_64" in targets
    assert "store-arm64" in targets
    assert "store-x86_64" in targets
    assert "self-hosted" in str(matrix_job.get("runs-on"))
    assert "macos-latest" in str(matrix_job.get("runs-on"))
    assert not any(runner in str(matrix_job.get("runs-on")) for runner in ("macos-15", "macos-14"))

    # Verify release downloads include arm64 pkg
    publish_steps = jobs["publish-release"].get("steps", [])
    download_names = [step.get("with", {}).get("name") for step in publish_steps if "with" in step]
    assert "pkg-arm64" in download_names
    assert "pkg-universal" in download_names
    assert "dmg-arm64" in download_names
    assert "dmg-x86_64" in download_names

    # Verify AppKit sandbox anti-crash LDFLAGS, no ebooklib (AGPL), cleanup, and lack of hardcoded PySide6
    with open(WORKFLOW_PATH, "r", encoding="utf-8") as f:
        workflow_text = f.read()
    assert 'LDFLAGS: "-Wl,-needed_framework,AppKit"' in workflow_text
    assert "PySide6>=6.8.0" not in workflow_text
    assert "ebooklib" not in workflow_text
    assert "nuitka==4.2.2" in workflow_text
    assert "rm -rf build/" in workflow_text


def test_release_workflow_pkg_minimum_system_versions():
    with open(WORKFLOW_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    jobs = data["jobs"]
    compile_step = next(
        s for s in jobs["build-matrix"]["steps"]
        if str(s.get("name", "")).startswith("Compile and Package Target")
    )
    assert compile_step["env"]["MACOSX_DEPLOYMENT_TARGET"] == "12.0"

    pkg_steps = jobs["build-universal-pkg"]["steps"]
    step_names = [s.get("name", "") for s in pkg_steps]
    merge_idx = step_names.index("Lipo Merge into Universal 2 App Bundle")
    arm_pkg_idx = step_names.index("Package and Sign ARM64 Mac App Store PKG")
    uni_pkg_idx = step_names.index("Package and Sign Universal Mac App Store PKG")
    assert merge_idx < arm_pkg_idx
    assert pkg_steps[arm_pkg_idx]["env"]["MACOSX_DEPLOYMENT_TARGET"] == "13.0"
    assert pkg_steps[uni_pkg_idx]["env"]["MACOSX_DEPLOYMENT_TARGET"] == "12.0"

def test_testx86_workflow_syntax():
    testx86_path = os.path.abspath(".github/workflows/testx86.yml")
    assert os.path.exists(testx86_path), f"Workflow not found at {testx86_path}"
    with open(testx86_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    jobs = data.get("jobs", {})
    assert "test" in jobs
    test_job = jobs["test"]
    assert test_job.get("runs-on") == ["self-hosted", "macOS", "X64"]

    # Verify triggers
    triggers = data.get("on") or data.get(True) or {}
    assert "workflow_dispatch" in triggers

def test_testarm_workflow_syntax():
    test_path = os.path.abspath(".github/workflows/test.yml")
    assert os.path.exists(test_path), f"Workflow not found at {test_path}"
    with open(test_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    jobs = data.get("jobs", {})
    assert "test" in jobs
    test_job = jobs["test"]
    runs_on = str(test_job.get("runs-on"))
    assert "macos-latest" in runs_on
    assert not any(runner in runs_on for runner in ("macos-15", "macos-14"))
    assert "self-hosted" in runs_on

    # Verify triggers
    triggers = data.get("on") or data.get(True) or {}
    assert "workflow_dispatch" in triggers
    assert "arm_runner" in triggers["workflow_dispatch"]["inputs"]


def test_pyproject_pyside6_architecture_split():
    import tomllib
    from packaging.requirements import Requirement
    pyproject_path = os.path.abspath("pyproject.toml")
    assert os.path.exists(pyproject_path)
    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    deps = data.get("project", {}).get("dependencies", [])
    pyside6_deps = [Requirement(d) for d in deps if d.startswith("PySide6")]
    for os_name, machine, admits_qt_610 in (
        ("darwin", "arm64", False), ("darwin", "x86_64", False),
        ("linux", "arm64", True), ("linux", "x86_64", False),
    ):
        selected = [d for d in pyside6_deps if d.marker is None or d.marker.evaluate({"sys_platform": os_name, "platform_machine": machine})]
        assert len(selected) == 1
        assert ("6.10.0" in selected[0].specifier) is admits_qt_610


def test_build_scripts_link_appkit():
    scripts = [
        "scripts/ci/build_target.sh",
        "scripts/build_app_nuitka_for_store.sh",
        "scripts/build_app_dmg.sh",
        "scripts/build_app_nuitka.sh",
    ]
    for script in scripts:
        script_path = os.path.abspath(script)
        assert os.path.exists(script_path), f"Script missing: {script}"
        with open(script_path, "r", encoding="utf-8") as f:
            content = f.read()
        assert "-Wl,-needed_framework,AppKit" in content, (
            f"{script} must export -Wl,-needed_framework,AppKit to avoid App Sandbox crash"
        )


def test_macos_release_builder_skill():
    skill_path = os.path.abspath(".agents/skills/macos-release-builder/SKILL.md")
    assert os.path.exists(skill_path), f"Skill file not found at {skill_path}"
    with open(skill_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Verify frontmatter
    assert "name: macos-release-builder" in content
    assert "description:" in content

    # Verify 3 core requirements
    assert "generate_release_workflow.py" in content
    assert "arm" in content and "x86" in content
    assert "dmg" in content and "pkg" in content
    assert "release" in content

    # Verify AppKit sandbox anti-crash specification and generality
    assert "-Wl,-needed_framework,AppKit" in content
    assert "PySide6>=6.8.0" not in content


def test_workflow_upload_artifact_retry_resilience():
    """Verify that release.yml and build-dmg-x86.yml have retry resilience on artifact upload."""
    for wf in [WORKFLOW_PATH, os.path.abspath(".github/workflows/build-dmg-x86.yml")]:
        assert os.path.exists(wf), f"Workflow file not found: {wf}"
        with open(wf, "r", encoding="utf-8") as f:
            content = f.read()
            yaml.safe_load(content)

        # Must have overwrite: true enabled for upload-artifact steps
        assert "overwrite: true" in content, f"Workflow {wf} missing overwrite: true"
        # Must have retry attempt step names
        assert "Retry Upload" in content, f"Workflow {wf} missing Retry Upload steps"
        # Must have backoff sleep
        assert "sleep 10" in content, f"Workflow {wf} missing backoff sleep"
        # Must continue on error for intermediate attempts
        assert "continue-on-error: true" in content, f"Workflow {wf} missing continue-on-error: true"


def test_workflows_use_macos_latest_for_cloud():
    """Verify that test.yml and release.yml use macos-latest and avoid deprecated macos-14/macos-15."""
    with open(".github/workflows/test.yml", "r", encoding="utf-8") as f:
        test_content = f.read()
    assert "macos-latest" in test_content
    assert "macos-15" not in test_content
    assert "macos-14" not in test_content

    with open(".github/workflows/release.yml", "r", encoding="utf-8") as f:
        release_content = f.read()
    assert "macos-latest" in release_content
    assert "macos-15" not in release_content
    assert "macos-14" not in release_content
    # Confirm self-hosted x86 runner is strictly preserved
    assert "[self-hosted, macOS, X64]" in release_content


def test_pyproject_test_extras_include_test_tools() -> None:
    """Verify CI test extras declare packages needed by the test suite."""
    import tomllib
    from packaging.requirements import Requirement

    with open(os.path.abspath("pyproject.toml"), "rb") as f:
        pyproject = tomllib.load(f)

    test_reqs = pyproject.get("project", {}).get("optional-dependencies", {}).get("test", [])
    test_pkg_names = {Requirement(item).name.lower() for item in test_reqs}
    assert {"pytest", "pytest-qt", "ruff", "polib", "packaging"}.issubset(test_pkg_names)

    for workflow_rel in (".github/workflows/test.yml", ".github/workflows/testx86.yml"):
        with open(os.path.abspath(workflow_rel), "r", encoding="utf-8") as f:
            workflow_text = f.read()
        assert 'pip install -e ".[test]"' in workflow_text


def test_release_and_dmg_workflows_cache_ccache_and_keep_concurrency() -> None:
    """Verify release.yml and build-dmg-x86.yml set 180m timeout, safe concurrency, and ccache."""
    with open(WORKFLOW_PATH, "r", encoding="utf-8") as f:
        release_text = f.read()
    release_data = yaml.safe_load(release_text)
    assert release_data["concurrency"]["cancel-in-progress"] is False
    assert release_data["jobs"]["build-matrix"]["timeout-minutes"] == 180
    assert "~/Library/Caches/ccache" in release_text
    assert "CCACHE_DIR=$HOME/Library/Caches/ccache" in release_text
    assert "ccache --set-config=max_size=2G" in release_text
    assert "ccache --show-stats" in release_text

    dmg_path = os.path.abspath(".github/workflows/build-dmg-x86.yml")
    with open(dmg_path, "r", encoding="utf-8") as f:
        dmg_text = f.read()
    dmg_data = yaml.safe_load(dmg_text)
    assert dmg_data["concurrency"]["cancel-in-progress"] is False
    assert dmg_data["jobs"]["build-x86-dmg"]["timeout-minutes"] == 180
    assert "~/Library/Caches/ccache" in dmg_text
    assert "CCACHE_DIR=$HOME/Library/Caches/ccache" in dmg_text
    assert "ccache --set-config=max_size=2G" in dmg_text
    assert "ccache --show-stats" in dmg_text


