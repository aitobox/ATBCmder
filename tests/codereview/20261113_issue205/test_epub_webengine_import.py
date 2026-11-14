"""Issue #205 (F821): epub_panel must import when Qt WebEngine is enabled.

The WebEngine classes were imported only inside the availability probe, so
defining ``EpubUrlSchemeHandler`` at module level raised ``NameError``.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.skipif(
    importlib.util.find_spec("PySide6.QtWebEngineCore") is None,
    reason="Qt WebEngine is not installed",
)
def test_epub_panel_imports_with_webengine_enabled() -> None:
    env = dict(os.environ)
    env["ATBCMDER_ENABLE_WEBENGINE"] = "1"
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["PYTHONPATH"] = os.pathsep.join([str(REPO_ROOT / "src"), env.get("PYTHONPATH", "")])
    code = (
        "import atbcmder.ui.universal_viewer.epub_panel as m\n"
        "assert m.WEBENGINE_AVAILABLE\n"
        "assert issubclass(m.EpubUrlSchemeHandler, m.QWebEngineUrlSchemeHandler)\n"
        "print('ok')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "ok" in proc.stdout
