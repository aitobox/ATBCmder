# ATBCmder Automated Demo Recording & Showcase Script — Design Spec

**Date**: 2026-09-19  
**Status**: Approved (Brainstorming Phase Completed)  
**Author**: AI Assistant & Brain Zhang  

---

## 1. Overview & Objectives

This specification defines the architecture, choreography, and execution model of an automated demo director script (`scripts/record_demo.py`) designed to automatically run through ATBCmder's onboarding tutorial and real-world file operations.

The script serves as an automated screencast generator for screen recording and editing into a high-impact promotional / showcase video for ATBCmder.

### Core Objectives:
1. **Live-Action Showcase**: Beyond displaying the tutorial cards and spotlight overlays, the script performs authentic file operations (copying test files, opening multi-format viewers, switching to high-res thumbnail grids, code editing).
2. **Deterministic & Glitch-Free**: Directly drives Qt event queues, signals, and view models. Operates without dependency on fragile OS-level mouse coordinates or third-party accessibility tools.
3. **Studio-Ready Recording Standards**:
   - Fixed standard 1080p (`1920x1080`) window, centered on screen.
   - 5-second countdown HUD before playback begins, allowing the creator to start screen recording.
   - Paced dwell intervals (2.0 ~ 2.5s per action) suitable for viewers to read shortcuts, observe actions, and for voiceover editing.
   - Interactive `Space` pause/resume and `Esc` abort controls during recording.
4. **Complete Sandboxing & Idempotency**:
   - Runs in a clean, disposable configuration sandbox (`/tmp/atbcmder_demo_config/`) without touching local user configurations or history.
   - Safely resets and cleans up demo artifacts in `/Volumes/NASPool/temp` before and after execution, ensuring infinite flawless "takes".

---

## 2. Environment & Directory Setup

- **Left Panel (Source)**: `/Volumes/NASPool/work/ATBCmderShow`
  - Subdirectories: `images/` (Surface product photos, aigirl), `document/` (PDF, EPUB, SQLite, Markdown, scripts), `musics/` (MP3, LRC), `videos/` (MP4), `Test/`, `ATBCmderScreenshot.zip`.
- **Right Panel (Destination)**: `/Volumes/NASPool/temp`
  - Pre-existing files: Preserved intact.
  - Generated demo files: `demo_project/`, `ATBCmderScreenshot.zip` (copied during Act 2).

---

## 3. Architecture & Subsystem Layout

```
scripts/
└── record_demo.py                  # Standalone demo automation runner
    ├── class DemoHUDOverlay         # Countdown HUD & Pause indicator overlay
    ├── class DemoDirector           # Main choreography timeline engine
    ├── class DemoAction             # Data model for timed atomic steps
    └── def main()                   # Sandbox preparation, window configuration, launch
```

### 3.1 `DemoHUDOverlay`
- Semi-transparent frameless overlay attached to `MainWindow`.
- **Countdown Display**: Displays an elegant countdown (5... 4... 3... 2... 1... GO!) in the center with smooth fade-out.
- **Recording Status Badge**: Discreet top-right pill badge indicating `[DEMO ACTIVE]` or `[PAUSED: Press Space to Resume]`.

### 3.2 `DemoDirector`
- Attached to `MainWindow` and `TutorialEngine`.
- Manages an ordered queue of `DemoAction` items.
- Uses `QTimer` step timeouts with configurable speed multiplier (`--speed`).
- Listens to global application events to support:
  - `Space`: Toggle pause / resume.
  - `Esc`: Abort demo and exit gracefully.

---

## 4. Choreography & Storyboard Timeline

| Act | Name | Duration | Description & Live Actions |
|---|---|---|---|
| **Act 0** | Countdown & Staging | 5.0s | Center HUD displays countdown (5 to 1). Left panel displays `ATBCmderShow`, right panel displays `temp`. |
| **Act 1** | Dual-Panel Basics | ~5.0s | Step 1.1: Left panel spotlight and overview card (2.0s).<br>Step 1.2: Focus switches to right panel (`Tab`), then returns to left panel (2.0s). |
| **Act 2** | Live File Operations | ~8.0s | Step 2.1: MkDir demonstration (`F7`), creates `demo_project` in `temp`.<br>Step 2.2: Selects `ATBCmderScreenshot.zip` in left panel, executes `F5` Copy to `temp`. Shows copy progress dialog; file appears in right panel (2.5s).<br>Step 2.3: Highlights `F6` Move and `F8` Delete buttons. |
| **Act 3** | Tab Management | ~7.0s | Step 3.1: Opens new tab (`⌘T`) and navigates to `images/`.<br>Step 3.2: Cycles tabs (`⌃Tab`) showing instant switching between root and images.<br>Step 3.3: Closes tab (`⌘W`), returning to clean single-tab view. |
| **Act 4** | Path & History Navigation | ~6.0s | Step 4.1: Highlights drive selector dropdown.<br>Step 4.2: Enters `document/`, demonstrates breadcrumb bar, presses `⌘↑` to return to parent.<br>Step 4.3: History back (`⌘[`) and quick search demonstration. |
| **Act 5** | View Modes & Layouts | ~12.0s | Step 5.1: Enters `images/`, triggers **Thumbnails View (`⌘⇧F1`)** displaying rich picture grid (3.0s).<br>Step 5.2: Triggers **Flat View (`⌘B`)** showing aggregated items (2.0s).<br>Step 5.3: Triggers **Detailed Columns View (`⌘F2`)**.<br>Step 5.4: Toggles **Horizontal / Vertical Layout (`cm_HorizontalPanels`)** and returns. |
| **Act 6** | Universal Viewer & Editor | ~8.0s | Step 6.1: Selects `Surface Pro X.jpg`, triggers **F3 Universal Viewer** (viewer window pops up displaying high-res image, pauses 2.0s, closes).<br>Step 6.2: Enters `document/`, selects `route.sh`, triggers **F4 Internal Text Editor** (shows syntax highlighted code, pauses 2.0s, closes). |
| **Act 7** | System Suite & Finale | ~6.0s | Step 7.1: Spotlight on live status bar monitor (CPU/RAM capsule).<br>Step 7.2: Highlights Disk Usage Analyzer and System Cleaner.<br>Step 7.3: Finale Celebration Card ("Congratulations on completing the tutorial!"), pauses 3.0s, completes. |

**Total Estimated Playback Time**: ~55 seconds.

---

## 5. CLI Arguments & Usability

```bash
# Standard run (default 1080p, 5s countdown, normal speed):
PYTHONPATH=src conda run -n ATBCmder python scripts/record_demo.py

# CLI Options:
#   --countdown N    Set countdown seconds (default: 5)
#   --no-countdown   Skip countdown
#   --speed FLOAT    Speed multiplier (e.g. 0.8 for faster, 1.2 for slower)
#   --act N          Start directly from specific Act (1-7) for retakes
#   --keep-temp      Keep copied demo files in temp after exit
```

---

## 6. Safety & Verification Plan

### Idempotency:
- Script tracks every file copied or directory created in `/Volumes/NASPool/temp`.
- On startup and exit, removes only tracked demo items (`temp/demo_project`, `temp/ATBCmderScreenshot.zip`).
- Existing user files in `temp` are never modified or removed.

### Verification Steps:
1. Verify sandbox configuration initializes correctly without modifying user's `~/.config/atbcmder`.
2. Verify window opens at 1920x1080 centered.
3. Verify countdown HUD counts down and dismisses smoothly.
4. Verify each act executes reliably without freezing or throwing exceptions.
5. Verify Space bar pauses and resumes smoothly.
6. Verify temp files are cleaned up upon normal exit and Esc abort.
