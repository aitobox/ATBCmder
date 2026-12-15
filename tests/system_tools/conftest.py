"""Build the real bridge once for isolated audit regression fixtures."""

import os
from pathlib import Path
import subprocess

import pytest
from tests._paths import REPO_ROOT


def go_bridge_env() -> dict[str, str]:
    """Return environment honoring ``src/atbsys-bridge/.go-version``."""
    env = dict(os.environ)
    env["GOWORK"] = "off"
    if not env.get("GOTOOLCHAIN"):
        version = (REPO_ROOT / "src/atbsys-bridge/.go-version").read_text(encoding="utf-8").strip()
        if version:
            env["GOTOOLCHAIN"] = f"go{version}"
    return env


@pytest.fixture(scope="session")
def bridge_binary(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Compile a fresh bridge without replacing any installed application."""
    repository = REPO_ROOT
    binary = tmp_path_factory.mktemp("atbsys-binary") / "atbsys"
    subprocess.run(
        ["go", "build", "-o", str(binary), "."],
        cwd=repository / "src/atbsys-bridge",
        env=go_bridge_env(),
        check=True,
        capture_output=True,
        text=True,
    )
    return binary
