"""main() hands freed start-up memory back to macOS once, after the deferred start-up work."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._paths import REPO_ROOT

# Runs the real main(); only the event loop is replaced, by one that lives for 200 ms and
# shortens the clean-up delay so the timer main() started is seen to fire.
SCRIPT = """
import json, sys
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication
import atbcmder.main as app_main
from atbcmder.platform import macos_memory

calls, delays, real_single_shot = [], [], QTimer.singleShot
macos_memory.release_allocator_memory = lambda: calls.append(1)

class Timer(QTimer):
    @staticmethod
    def singleShot(ms, slot):
        if slot is macos_memory.release_allocator_memory:
            delays.append(ms)
            ms = 0
        real_single_shot(ms, slot)

def run_loop(*_args):
    loop = QEventLoop()
    real_single_shot(200, loop.quit)
    loop.exec()
    return 0

# Pre-seed welcome_shown=True so main()'s 400 ms tutorial timer cannot open the modal
# TutorialWelcomeDialog.exec() on slow/busy hosts, and point panels at an empty dir
# instead of scanning /Volumes.
panel_dir = sys.argv[1]
cfg = app_main._initialize_configuration()
cfg.set("tutorial", "welcome_shown", True)
cfg.set("panels", "left_path", panel_dir)
cfg.set("panels", "right_path", panel_dir)
cfg.save()

app_main.QTimer = Timer
QApplication.exec = run_loop
sys.argv = ["atbcmder"]
try:
    app_main.main()
except SystemExit:
    pass
print("RESULT " + json.dumps({"calls": len(calls), "delays": delays}), flush=True)
import os; os._exit(0)
"""


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS memory behaviour")
def test_main_trims_the_heap_once_after_startup(tmp_path: Path) -> None:
    panel_dir = tmp_path / "panel"
    panel_dir.mkdir()
    env = dict(
        os.environ,
        PYTHONPATH=str(REPO_ROOT / "src"),
        QT_QPA_PLATFORM="offscreen",
        ATBCMDER_CONFIG_PATH=str(tmp_path / "cfg"),
        ATB_LICENSE_MOCK="TRIAL_ACTIVE",
    )
    out = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(panel_dir)],
        env=env, capture_output=True, text=True, timeout=120,
    )
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line is not None, out.stderr
    result = json.loads(line[len("RESULT "):])
    assert result["calls"] == 1
    # Late enough to follow the deferred start-up work, which runs within about 1.5 s.
    assert result["delays"] and result["delays"][0] >= 2000
