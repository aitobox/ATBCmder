"""Build the real bridge once for isolated audit regression fixtures."""

from pathlib import Path
import subprocess

import pytest
from tests._paths import REPO_ROOT


@pytest.fixture(scope="session")
def bridge_binary(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Compile a fresh bridge without replacing any installed application."""
    repository = REPO_ROOT
    binary = tmp_path_factory.mktemp("atbsys-binary") / "atbsys"
    subprocess.run(
        ["go", "build", "-o", str(binary), "."],
        cwd=repository / "src/atbsys-bridge",
        check=True,
        capture_output=True,
        text=True,
    )
    return binary
