# Newbie Interactive Tutorial Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide an interactive, step-by-step onboarding tutorial for novice users in ATBCmder, combining safe observation callouts for file-modifying operations with interactive hands-on practice for non-destructive actions, accessible on first run and from the Help menu.

**Architecture:** 
- `tutorial_steps.py`: Defines data models (`TutorialStep`, `Chapter`) and all step specifications (Mode A observe vs Mode B interactive, shortcut hints, target widget selectors, expected command triggers).
- `tutorial_card.py`: Floating tooltip card with step count, title, description, shortcut badge, and navigation buttons (`Back`, `Next`, `Skip`, `Exit`).
- `tutorial_overlay.py`: Translucent backdrop with rounded-rect hole cutout spotlight over target widget, drawing highlight border and handling event pass-through in Mode B.
- `tutorial_welcome_dialog.py`: Welcome dialog on first run prompting user to start or skip.
- `tutorial_engine.py`: State machine tracking current step, intercepting commands/events, animating transitions, and updating config.
- Integration in `MainWindow` (`cm_Tutorial` command, Help menu action) and `main.py` (first-run trigger).

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest

**Spec:** `docs/superpowers/specs/2026-09-13-newbie-tutorial-design.md`

## Global Constraints
- Target branch / Dev environment: Python 3.12+, PySide6, macOS Fusion style.
- Zero third-party dependencies beyond PySide6 and standard library.
- Full i18n support: all user-facing strings must be wrapped in `tr(...)` and update dynamically in `retranslate_ui()`.
- Non-destructive tutorial: file-altering actions (F5, F6, F7, F8) must only be observed, never forced into live file mutations.
- Interactive actions must provide a "Skip Step" button so users never get blocked.

---

### Task 1: Step Definitions and Data Models (`tutorial_steps.py`)

**Files:**
- Create: `src/atbcmder/ui/tutorial/__init__.py`
- Create: `src/atbcmder/ui/tutorial/tutorial_steps.py`
- Create: `tests/test_tutorial_steps.py`

**Interfaces:**
- Produces: `TutorialStep` (dataclass with fields `id: str`, `chapter: str`, `title: str`, `description: str`, `target_name: str`, `mode: str`, `shortcut_hint: str | None`, `expected_command: str | None`, `placement: str`)
- Produces: `Chapter` (dataclass with `id: str`, `title: str`)
- Produces: `get_tutorial_steps() -> list[TutorialStep]`
- Produces: `get_chapters() -> list[Chapter]`

- [ ] **Step 1: Write failing test in `tests/test_tutorial_steps.py`**

```python
from atbcmder.ui.tutorial.tutorial_steps import (
    TutorialStep,
    Chapter,
    get_tutorial_steps,
    get_chapters,
)

def test_tutorial_steps_and_chapters():
    chapters = get_chapters()
    assert len(chapters) >= 7
    
    steps = get_tutorial_steps()
    assert len(steps) >= 15
    
    step_ids = [s.id for s in steps]
    assert len(step_ids) == len(set(step_ids)), "Step IDs must be unique"
    
    for s in steps:
        assert s.mode in ("observe", "interactive")
        assert s.title
        assert s.description
        assert s.target_name
        assert s.placement in ("top", "bottom", "left", "right", "center", "auto")

def test_mode_b_safety():
    # Destructive ops must NOT be interactive
    steps = get_tutorial_steps()
    destructive_targets = ["fkey_F5", "fkey_F6", "fkey_F7", "fkey_F8"]
    for s in steps:
        if any(d in s.target_name for d in destructive_targets):
            assert s.mode == "observe", f"Step {s.id} with target {s.target_name} must be observe mode"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_steps.py -v`
Expected: FAIL (ModuleNotFoundError: No module named 'atbcmder.ui.tutorial')

- [ ] **Step 3: Implement `tutorial_steps.py` and package init**

Implement `src/atbcmder/ui/tutorial/__init__.py` and `src/atbcmder/ui/tutorial/tutorial_steps.py` defining all chapters, steps, and localized string keys using `tr(...)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_steps.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/tutorial/ tests/test_tutorial_steps.py
git commit -m "feat(tutorial): add tutorial step data model and curriculum definitions"
```

---

### Task 2: Config Schema Integration

**Files:**
- Modify: `src/atbcmder/core/config.py`
- Create: `tests/test_tutorial_config.py`

**Interfaces:**
- Config keys: `tutorial.completed` (bool, default `False`), `tutorial.welcome_shown` (bool, default `False`)

- [ ] **Step 1: Write test in `tests/test_tutorial_config.py`**

```python
from atbcmder.core.config import Config

def test_tutorial_config_defaults(tmp_path, monkeypatch):
    cfg_file = tmp_path / "atbcmder.xml"
    monkeypatch.setattr("atbcmder.core.config.resolve_config_directory", lambda: tmp_path)
    Config._instance = None
    
    cfg = Config()
    assert cfg.get("tutorial", "completed", default=False) is False
    assert cfg.get("tutorial", "welcome_shown", default=False) is False
    
    cfg.set("tutorial", "completed", True)
    cfg.set("tutorial", "welcome_shown", True)
    assert cfg.get("tutorial", "completed") is True
    assert cfg.get("tutorial", "welcome_shown") is True
```

- [ ] **Step 2: Run test to verify default values**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_config.py -v`

- [ ] **Step 3: Update `_DEFAULTS` in `src/atbcmder/core/config.py`**

Add `"tutorial": {"completed": False, "welcome_shown": False}` to `_DEFAULTS`.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/config.py tests/test_tutorial_config.py
git commit -m "feat(tutorial): add tutorial config defaults for completed and welcome_shown"
```

---

### Task 3: Floating Tutorial Card (`tutorial_card.py`)

**Files:**
- Create: `src/atbcmder/ui/tutorial/tutorial_card.py`
- Create: `tests/test_tutorial_card.py`

**Interfaces:**
- Produces: `class TutorialCard(QFrame)`
- Signals: `next_requested = Signal()`, `back_requested = Signal()`, `skip_requested = Signal()`, `exit_requested = Signal()`
- Methods: `set_step_info(step_index: int, total_steps: int, step: TutorialStep)`, `retranslate_ui()`

- [ ] **Step 1: Write test in `tests/test_tutorial_card.py`**

```python
from PySide6.QtWidgets import QApplication
from atbcmder.ui.tutorial.tutorial_card import TutorialCard
from atbcmder.ui.tutorial.tutorial_steps import TutorialStep

def test_tutorial_card_ui(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)
    
    step = TutorialStep(
        id="test_step",
        chapter="ch1",
        title="Test Title",
        description="Test Description",
        target_name="left_panel",
        mode="interactive",
        shortcut_hint="Tab",
        expected_command="cm_SwitchPanel"
    )
    
    card.set_step_info(1, 10, step)
    assert "Test Title" in card.title_label.text()
    assert "Test Description" in card.desc_label.text()
    assert "Tab" in card.shortcut_badge.text()
    assert card.shortcut_badge.isVisible()
```

- [ ] **Step 2: Run test to verify failure**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_card.py -v`
Expected: FAIL (ModuleNotFoundError)

- [ ] **Step 3: Implement `TutorialCard`**

Implement styled card with dark/light mode adaptive styling, shadow effect, step badges, description, shortcut pill, and button bar (`Back`, `Next/Skip`, `Exit`).

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_card.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/tutorial/tutorial_card.py tests/test_tutorial_card.py
git commit -m "feat(tutorial): implement floating tutorial card widget with i18n"
```

---

### Task 4: Full-window Spotlight Overlay (`tutorial_overlay.py`)

**Files:**
- Create: `src/atbcmder/ui/tutorial/tutorial_overlay.py`
- Create: `tests/test_tutorial_overlay.py`

**Interfaces:**
- Produces: `class TutorialOverlay(QWidget)`
- Methods: `set_target_rect(rect: QRect | None, mode: str)`, `reposition_card()`, `clear_target()`

- [ ] **Step 1: Write test in `tests/test_tutorial_overlay.py`**

```python
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QWidget
from atbcmder.ui.tutorial.tutorial_overlay import TutorialOverlay

def test_tutorial_overlay_geometry(qtbot):
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)
    
    overlay = TutorialOverlay(parent)
    overlay.resize(parent.size())
    assert overlay.size() == parent.size()
    
    target_rect = QRect(100, 100, 200, 150)
    overlay.set_target_rect(target_rect, mode="interactive")
    assert overlay.target_rect == target_rect
```

- [ ] **Step 2: Run test to verify failure**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_overlay.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `TutorialOverlay`**

Implement `paintEvent` with `QPainterPath` subtracting target rounded rectangle from whole window rect, drawing pulsating/highlighted border, and positioning `TutorialCard` adjacent to the target with boundary clamp.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_overlay.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/tutorial/tutorial_overlay.py tests/test_tutorial_overlay.py
git commit -m "feat(tutorial): implement spotlight overlay with QPainter cutout and target glow"
```

---

### Task 5: Welcome Dialog (`tutorial_welcome_dialog.py`)

**Files:**
- Create: `src/atbcmder/ui/tutorial/tutorial_welcome_dialog.py`
- Create: `tests/test_tutorial_welcome_dialog.py`

**Interfaces:**
- Produces: `class TutorialWelcomeDialog(QDialog)`
- Returns: `Accepted` if user chooses "Start Tutorial", `Rejected` if user clicks "Maybe Later" / skips.

- [ ] **Step 1: Write test in `tests/test_tutorial_welcome_dialog.py`**

```python
from PySide6.QtWidgets import QDialog
from atbcmder.ui.tutorial.tutorial_welcome_dialog import TutorialWelcomeDialog

def test_tutorial_welcome_dialog(qtbot):
    dlg = TutorialWelcomeDialog()
    qtbot.addWidget(dlg)
    assert dlg.isModal()
    assert dlg.start_btn is not None
    assert dlg.later_btn is not None
```

- [ ] **Step 2: Run test to verify failure**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_welcome_dialog.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `TutorialWelcomeDialog`**

Implement dialog with app icon, welcome greeting, feature overview bullet points, "Start Learning" (primary push button) and "Later" (flat push button).

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_welcome_dialog.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/tutorial/tutorial_welcome_dialog.py tests/test_tutorial_welcome_dialog.py
git commit -m "feat(tutorial): implement first-run welcome dialog"
```

---

### Task 6: Tutorial Engine (`tutorial_engine.py`)

**Files:**
- Create: `src/atbcmder/ui/tutorial/tutorial_engine.py`
- Create: `tests/test_tutorial_engine.py`

**Interfaces:**
- Produces: `class TutorialEngine(QObject)`
- Methods: `start()`, `next_step()`, `prev_step()`, `skip_step()`, `finish()`, `handle_command_executed(cmd_name: str)`

- [ ] **Step 1: Write test in `tests/test_tutorial_engine.py`**

```python
from PySide6.QtWidgets import QMainWindow
from atbcmder.ui.tutorial.tutorial_engine import TutorialEngine
from atbcmder.ui.tutorial.tutorial_steps import TutorialStep

def test_tutorial_engine_transitions(qtbot, monkeypatch):
    win = QMainWindow()
    qtbot.addWidget(win)
    
    mock_steps = [
        TutorialStep("s1", "ch1", "Title 1", "Desc 1", "target1", "observe"),
        TutorialStep("s2", "ch1", "Title 2", "Desc 2", "target2", "interactive", expected_command="cm_NewTab"),
    ]
    
    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()
    assert engine.current_index == 0
    
    engine.next_step()
    assert engine.current_index == 1
    
    # Trigger matching command
    engine.handle_command_executed("cm_NewTab")
    assert engine.is_finished or engine.current_index > 1
```

- [ ] **Step 2: Run test to verify failure**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_engine.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `TutorialEngine`**

Implement state machine, target widget resolution logic (mapping `target_name` e.g. `left_panel`, `active_panel.tab_widget`, `fkey_F5`, `drive_combo` to live `QWidget` references), event filtering on main window resize, and completion congratulations card.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_engine.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/tutorial/tutorial_engine.py tests/test_tutorial_engine.py
git commit -m "feat(tutorial): implement tutorial state machine and target resolver engine"
```

---

### Task 7: MainWindow, Help Menu & First-Run Integration

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/main.py`
- Create: `tests/test_tutorial_integration.py`

**Interfaces:**
- `MainWindow.cmd_Tutorial()` bound to `cm_Tutorial`
- Action in Help Menu: `tr("Interactive &Tutorial...")`
- Startup check: `_check_first_run_tutorial()` in `main.py` / `MainWindow`

- [ ] **Step 1: Write test in `tests/test_tutorial_integration.py`**

```python
from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow

def test_tutorial_action_in_help_menu(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    
    assert hasattr(win, "cmd_Tutorial")
    # Verify action in menu
    actions = [a.text() for a in win.menuBar().findChildren(type(win.menuBar().actions()[0]))]
    assert any("Tutorial" in text or "教程" in text for text in actions)
```

- [ ] **Step 2: Run test to verify failure**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_integration.py -v`
Expected: FAIL

- [ ] **Step 3: Integrate into `main_window.py` and `main.py`**

- In `main_window.py`: Add `cmd_Tutorial()` slot, register `cm_Tutorial` command, add menu item in `_init_menu()`. Add `command_executed = Signal(str)` or trigger hook in `execute_command()`.
- In `main.py`: Check `tutorial.welcome_shown` after `window.show()`. If False, show `TutorialWelcomeDialog`; if accepted, call `window.cmd_Tutorial()`. Set `tutorial.welcome_shown = True` and save config.

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n ATBCmder pytest tests/test_tutorial_integration.py -v`
Expected: PASS

- [ ] **Step 5: Run full test suite to ensure no regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tutorial*.py -v`
Expected: All tutorial tests pass.

- [ ] **Step 6: Commit**

```bash
git add src/atbcmder/ui/main_window.py src/atbcmder/main.py tests/test_tutorial_integration.py
git commit -m "feat(tutorial): integrate tutorial command, Help menu action, and first-run prompt"
```

---

### Task 8: Localization (i18n) & Catalog Update

**Files:**
- Modify: `src/atbcmder/locale/atbcmder.pot`
- Modify: `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po`
- Update: Compiled `.mo` files

- [ ] **Step 1: Extract gettext strings from `src/atbcmder/ui/tutorial/`**

Run: `./scripts/update_po.sh` or update `.pot` and `zh_CN/LC_MESSAGES/atbcmder.po`.

- [ ] **Step 2: Provide Chinese (`zh_CN`) translations for all tutorial steps**

Add Chinese translations for step titles, descriptions, and button labels.

- [ ] **Step 3: Compile `.po` to `.mo`**

Run: `./scripts/compile_mo.sh` (or `msgfmt`).

- [ ] **Step 4: Verify translation in test**

```python
from atbcmder.core.i18n import set_language, tr

def test_tutorial_translations():
    set_language("zh_CN")
    # Verify translated strings
    assert tr("Interactive Tutorial") != "Interactive Tutorial"
```

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/locale/
git commit -m "i18n(tutorial): add Chinese translations and update message catalogs"
```
