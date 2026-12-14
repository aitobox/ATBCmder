"""The Linux CI workflow runs the same gates as macOS CI, on an Ubuntu runner."""

from __future__ import annotations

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


def test_macos_workflows_stay_on_macos():
    for name in MACOS_WORKFLOWS:
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        _load(WORKFLOWS / name)
        assert "ubuntu" not in text, f"{name} gained a Linux runner"
        assert "macos" in text.lower(), f"{name} lost its macOS runner"
