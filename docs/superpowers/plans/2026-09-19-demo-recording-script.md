# Automated Demo Recording & Showcase Script Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a standalone automated demo director script (`scripts/record_demo.py`) that runs through ATBCmder's onboarding tutorial and executes real-world file operations (copy, thumbnails, F3 viewer, F4 editor, dual-panel navigation) in a sandboxed 1080p environment for screen recording a promotional video.

**Architecture:** A standalone Python script running within the PySide6 event loop, featuring an isolated config sandbox, an on-screen HUD overlay for countdown and pause status, and a deterministic QTimer-based timeline director that orchestrates UI actions and live file operations.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest

**Spec:** [docs/superpowers/specs/2026-09-19-demo-recording-script-design.md](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-09-19-demo-recording-script-design.md)

## Global Constraints
- Target window dimensions: 1920x1080 centered on screen.
- Source path (Left panel): `/Volumes/NASPool/work/ATBCmderShow`
- Destination path (Right panel): `/Volumes/NASPool/temp`
- Sandboxed config: `/tmp/atbcmder_demo_config/` (never modify `~/.config/atbcmder`).
- Idempotency: Clean up only demo-created artifacts (`demo_project`, `ATBCmderScreenshot.zip` in `temp`).
- Keyboard controls: `Space` pauses/resumes the timeline with a visual badge; `Esc` gracefully aborts and cleans up.
- Zero code modifications to core production logic (`src/atbcmder/`).

---

### Task 1: Sandbox Configuration & Idempotent Cleaner

**Files:**
- Create: `scripts/record_demo.py` (scaffolding + sandbox and cleanup functions)
- Test: `tests/test_demo_recording.py`

**Interfaces:**
- Produces:
  - `clean_demo_artifacts(target_dir: str) -> list[str]`: Removes tracked demo files in target directory.
  - `create_demo_config(config_dir: str, left_path: str, right_path: str, width: int = 1920, height: int = 1080) -> str`: Generates clean XML configuration.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_demo_recording.py
import os
import shutil
import tempfile
import pytest
from scripts.record_demo import clean_demo_artifacts, create_demo_config

def test_clean_demo_artifacts():
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create a mock user file that should NOT be deleted
        user_file = os.path.join(tmpdir, "HELLO.csv")
        with open(user_file, "w") as f:
            f.write("user data")
        
        # Create demo files that SHOULD be deleted
        demo_dir = os.path.join(tmpdir, "demo_project")
        os.makedirs(demo_dir)
        demo_file = os.path.join(tmpdir, "ATBCmderScreenshot.zip")
        with open(demo_file, "w") as f:
            f.write("zip content")
            
        removed = clean_demo_artifacts(tmpdir)
        assert "demo_project" in [os.path.basename(p) for p in removed]
        assert "ATBCmderScreenshot.zip" in [os.path.basename(p) for p in removed]
        assert os.path.exists(user_file)
        assert not os.path.exists(demo_dir)
        assert not os.path.exists(demo_file)

def test_create_demo_config():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_file = create_demo_config(
            config_dir=tmpdir,
            left_path="/Volumes/NASPool/work/ATBCmderShow",
            right_path="/Volumes/NASPool/temp",
            width=1920,
            height=1080,
        )
        assert os.path.isfile(config_file)
        with open(config_file, "r", encoding="utf-8") as f:
            content = f.read()
        assert "/Volumes/NASPool/work/ATBCmderShow" in content
        assert "/Volumes/NASPool/temp" in content
        assert "1920" in content
        assert "1080" in content
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src:scripts conda run -n ATBCmder python -m pytest tests/test_demo_recording.py -v`  
Expected: FAIL with `ModuleNotFoundError: No module named 'scripts.record_demo'`

- [ ] **Step 3: Implement minimal sandbox & cleanup logic**

In `scripts/record_demo.py`:
- Implement `clean_demo_artifacts(target_dir: str) -> list[str]`
- Implement `create_demo_config(...) -> str`

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src:scripts conda run -n ATBCmder python -m pytest tests/test_demo_recording.py -v`  
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add scripts/record_demo.py tests/test_demo_recording.py
git commit -m "feat(demo): add sandbox config generator and idempotent temp cleaner"
```

---

### Task 2: Demo HUD Overlay (`DemoHUDOverlay`)

**Files:**
- Modify: `scripts/record_demo.py`
- Modify: `tests/test_demo_recording.py`

**Interfaces:**
- Consumes: PySide6 QWidget, QPainter, QTimer
- Produces:
  - `class DemoHUDOverlay(QWidget)`:
    - `start_countdown(seconds: int, on_finished: Callable[[], None]) -> None`
    - `set_paused(paused: bool) -> None`
    - `set_status_text(text: str) -> None`

- [ ] **Step 1: Write the failing test for HUD Overlay**

```python
# tests/test_demo_recording.py
from PySide6.QtWidgets import QApplication, QWidget
from scripts.record_demo import DemoHUDOverlay

def test_demo_hud_overlay_init(qtbot):
    parent = QWidget()
    parent.resize(1920, 1080)
    hud = DemoHUDOverlay(parent)
    assert hud.isVisible() is False
    hud.set_paused(True)
    assert hud._is_paused is True
    assert hud.isVisible() is True
    hud.set_paused(False)
    assert hud._is_paused is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src:scripts conda run -n ATBCmder python -m pytest tests/test_demo_recording.py -k test_demo_hud_overlay_init -v`  
Expected: FAIL with `ImportError: cannot import name 'DemoHUDOverlay'`

- [ ] **Step 3: Implement `DemoHUDOverlay`**

In `scripts/record_demo.py`:
- Create `DemoHUDOverlay(QWidget)`:
  - Frameless, translucent background (`Qt.WindowType.FramelessWindowHint`).
  - Paint countdown digits in center with dark rounded rect backdrop.
  - Paint status badge in top-right corner when active or paused (`[⏸ 已暂停 - 按空格继续]`).
  - Internal countdown timer firing each second and emitting completion callback.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src:scripts conda run -n ATBCmder python -m pytest tests/test_demo_recording.py -k test_demo_hud_overlay_init -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/record_demo.py tests/test_demo_recording.py
git commit -m "feat(demo): add DemoHUDOverlay for countdown and status badge"
```

---

### Task 3: Timeline Director & State Machine (`DemoDirector`)

**Files:**
- Modify: `scripts/record_demo.py`
- Modify: `tests/test_demo_recording.py`

**Interfaces:**
- Produces:
  - `class DemoAction`:
    - `name: str`, `dwell_ms: int`, `action_fn: Callable[[], None]`
  - `class DemoDirector(QObject)`:
    - `add_action(name: str, dwell_ms: int, fn: Callable[[], None]) -> None`
    - `start() -> None`
    - `toggle_pause() -> None`
    - `abort() -> None`
    - `speed_multiplier: float`

- [ ] **Step 1: Write the failing test for DemoDirector**

```python
# tests/test_demo_recording.py
from scripts.record_demo import DemoDirector, DemoAction

def test_demo_director_timeline(qtbot):
    executed = []
    director = DemoDirector(main_window=None, speed=1.0)
    director.add_action("step1", 50, lambda: executed.append(1))
    director.add_action("step2", 50, lambda: executed.append(2))
    
    director.start()
    qtbot.waitUntil(lambda: len(executed) == 2, timeout=1000)
    assert executed == [1, 2]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src:scripts conda run -n ATBCmder python -m pytest tests/test_demo_recording.py -k test_demo_director_timeline -v`  
Expected: FAIL with `ImportError: cannot import name 'DemoDirector'`

- [ ] **Step 3: Implement `DemoDirector`**

In `scripts/record_demo.py`:
- Define `DemoAction` dataclass.
- Define `DemoDirector(QObject)`:
  - Manages `_queue: list[DemoAction]` and `_current_idx: int`.
  - Pacing scaled by `speed_multiplier`.
  - Event filter tracking `Qt.Key.Key_Space` (toggle pause) and `Qt.Key.Key_Escape` (abort).
  - Handles paused timer state preservation and resumption.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src:scripts conda run -n ATBCmder python -m pytest tests/test_demo_recording.py -k test_demo_director_timeline -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/record_demo.py tests/test_demo_recording.py
git commit -m "feat(demo): implement DemoDirector queue runner and pause/resume controller"
```

---

### Task 4: Complete Choreography (Acts 0 to 7), Main Entry & Full Verification

**Files:**
- Modify: `scripts/record_demo.py`
- Test: Manual execution verification & recording run

**Interfaces:**
- Consumes: `MainWindow`, `TutorialEngine`, `CommandRegistry`, `FilePanel`
- Produces:
  - Complete 7-act choreography:
    - Act 0: 5s Countdown
    - Act 1: Dual-panel focus switch
    - Act 2: Live MkDir + F5 Copy of test file to `temp`
    - Act 3: Tab create, cycle, close
    - Act 4: Breadcrumb path navigation & history back
    - Act 5: Thumbnails view in `images/`, Flat view, Column view, Split toggle
    - Act 6: F3 Universal Viewer (Surface Pro X image), F4 Editor (`route.sh`)
    - Act 7: Status bar monitor & completion celebration card
  - CLI argument parsing (`--countdown`, `--speed`, `--act`, `--no-countdown`, `--keep-temp`)

- [ ] **Step 1: Wire all acts into `DemoDirector.build_curriculum()`**

Implement the full timeline actions:
- Wire tutorial step progression (`tutorial_engine.start()`, `tutorial_engine.next_step()`).
- In Act 2: Execute actual copy via `cm_Copy` or model copy helper, triggering refresh on `right_panel`.
- In Act 5: Navigate to `images/` directory, invoke `cm_ThumbnailsView`, then `cm_FlatView`, then `cm_ColumnsView`.
- In Act 6: Select `Surface Pro X.jpg`, execute `cm_View` (F3), wait 2.0s, close viewer dialog. Then select `document/route.sh`, execute `cm_Edit` (F4), wait 2.0s, close editor dialog.
- In Act 7: Highlight status capsule, advance to final congratulations step.

- [ ] **Step 2: Add CLI parsing and cleanup lifecycle in `main()`**

Implement `main()`:
- Parse arguments (`--countdown`, `--speed`, `--act`, `--no-countdown`, `--keep-temp`).
- Create temp config sandbox.
- Run cleanup on `/Volumes/NASPool/temp`.
- Launch QApplication with 1920x1080 window centered.
- Attach `DemoHUDOverlay` and `DemoDirector`.
- On exit, perform idempotent cleanup of demo files in `temp`.

- [ ] **Step 3: Run all automated unit tests**

Run: `PYTHONPATH=src:scripts conda run -n ATBCmder python -m pytest tests/test_demo_recording.py -v`  
Expected: PASS all tests.

- [ ] **Step 4: Execute dry-run test of `record_demo.py`**

Run: `PYTHONPATH=src conda run -n ATBCmder python scripts/record_demo.py --countdown 1 --speed 0.2`  
Verify: Launches, runs through acts smoothly at high speed, verifies temp cleanup.

- [ ] **Step 5: Commit**

```bash
git add scripts/record_demo.py tests/test_demo_recording.py
git commit -m "feat(demo): complete full choreography and CLI runner for promo video recording"
```
