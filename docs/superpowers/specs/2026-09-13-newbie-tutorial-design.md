# ATBCmder Newbie Interactive Tutorial — Design Spec

**Date**: 2026-09-13  
**Status**: Approved (Brainstorming Phase Completed)  
**Author**: AI Assistant & Brain Zhang  

---

## 1. Overview & Goals

ATBCmder is a feature-packed dual-panel file manager with extensive commands, views, and keyboard shortcuts. For new/novice users ("小白用户"), the learning curve can be steep.

This specification introduces a built-in **Interactive Newbie Tutorial (新手引导教程)** designed to:
1. **First-run Prompt**: Gracefully ask new users upon first launch whether they wish to take a quick interactive tour.
2. **Re-invocable**: Offer an entry in the "Help" menu (`帮助` -> `引导教程...` / `Interactive Tutorial...`) allowing users to restart the tour at any time.
3. **Hybrid Interaction Model**:
   - **Mode A (Observe / 指引观察)**: For operations that alter the filesystem (Create file/folder, Copy, Move, F3 View, F4 Edit), use a spotlight callout with button & shortcut explanation without making live filesystem modifications.
   - **Mode B (Interactive / 动手实操)**: For safe, non-destructive navigation and interface operations (Switch panels, New/Close tab, Tab favorites, Drive switching, Path navigation & history, View mode switching, Horizontal layout toggle), let the user perform the actual action, auto-advancing when completed.
4. **Failsafe & Non-blocking**: Provide a "Skip Step" (跳过此步) button on every interactive step so the user never gets stuck.
5. **Menu & Shortcut Education**: Highlight the UI button/menu path first, while clearly educating the user on the primary keyboard shortcut (e.g. `Tab`, `F5`, `Ctrl+T` / `⌘T`).
6. **Next Steps & Web Guide**: Point users to https://cmder.aitobox.com for advanced topics (Compression, Search, Folder Sync, Semantic Search, Network VFS).
7. **Full i18n**: All UI components, messages, button labels, and step contents fully localized via `tr(...)` and dynamic `retranslate_ui()`.

---

## 2. Architecture & Subsystem Layout

All tutorial code is isolated in a new package `src/atbcmder/ui/tutorial/`:

```
src/atbcmder/ui/tutorial/
├── __init__.py                  # Exports TutorialManager, TutorialOverlay
├── tutorial_steps.py            # Step definitions, chapter definitions, data models
├── tutorial_overlay.py          # Full-window spotlight overlay (QPainter cutout + border glow)
├── tutorial_card.py             # Floating tooltip / callout card (title, desc, shortcut, buttons)
├── tutorial_welcome_dialog.py   # First-launch modal inquiry dialog
└── tutorial_engine.py           # State machine, eventFilter, command listeners, config persistence
```

### 2.1 Component Responsibilities

1. **`TutorialStep` & `tutorial_steps.py`**:
   - Strongly-typed step metadata: step id, chapter, title, description, shortcut, target widget finder function/name, interaction mode (`observe` vs `interactive`), completion trigger/command, card placement hint (`top`, `bottom`, `left`, `right`, `center`).
2. **`TutorialOverlay`**:
   - A frameless child or top-level overlay widget matching `MainWindow` geometry.
   - Inherits `QWidget` with `Qt.WindowType.FramelessWindowHint` and translucent attributes.
   - Overrides `paintEvent` to draw a semi-transparent dark backdrop (`QColor(0, 0, 0, 160)`) with a rounded-rect cutout mask over the active step's target widget.
   - Draws a pulsing/accented highlight border around the target.
   - In **Mode B (Interactive)**: Pass-through mouse clicks falling within the target cutout rectangle to the underlying widget (`event.ignore()` / selective event routing), while absorbing clicks outside.
   - In **Mode A (Observe)**: Absorbs clicks outside the callout card to prevent unintended UI clicks.
3. **`TutorialCard`**:
   - Floating styled card with:
     - Step counter badge (e.g. `步骤 3 / 18`)
     - Title (`QLabel`, bold font)
     - Explanatory body text (`QLabel`, word-wrapped)
     - Keybinding callout tag (e.g. `快捷键: Tab` or `⌘ + T`)
     - Action buttons: `上一步 (Back)`, `下一步 / 跳过 (Next / Skip)`, `退出教程 (Exit)`.
     - In Mode B, displays a live prompt: `请尝试按快捷键或点击控件... (Try it now!)`.
4. **`TutorialEngine`**:
   - Owns the step sequence and current index pointer.
   - Installs an `eventFilter` on `MainWindow` to track keyboard shortcuts and resize events.
   - Hooks into `MainWindow` / `CommandRegistry` to detect when the user executes the expected command (`cm_SwitchPanel`, `cm_NewTab`, `cm_CloseTab`, etc.).
   - Dynamically re-calculates target widget screen coordinates when the window resizes or splits move.
   - Persists tutorial status in `Config`.
5. **`TutorialWelcomeDialog`**:
   - Clean, modern first-run dialog shown after MainWindow is displayed if `tutorial_completed` is False and `tutorial_welcome_shown` is False.
   - Options: "立即开始学习 (Start Tutorial)" vs "暂不需要 (Later / Skip)".

---

## 3. Step Curriculum (Chapter Breakdown)

The tutorial consists of 7 chapters with a smooth, continuous sequence:

### Chapter 1: 左右双面板基础与切换 (Dual-Panel Basics)
- **Step 1.1 (Observe)**: Target `MainWindow.left_panel`. Explain dual-panel concept: Left and Right panels represent independent file views (Source vs Target).
- **Step 1.2 (Interactive)**: Target `MainWindow.right_panel`. Explain active vs inactive panel.
  - *Action*: Prompt user to press `Tab` (or click right panel) to switch active focus.
  - *Trigger*: `cm_SwitchPanel` or focus change to right panel.

### Chapter 2: 基本文件操作说明 (File Operations - Safe Observe Mode)
- **Step 2.1 (Observe)**: Target Bottom Function Keys Bar `F7` button or Middle Toolbar MkDir button.
  - *Explanation*: New folder (`新建文件夹`), default shortcut `F7`. New file shortcut `Shift+F4`.
- **Step 2.2 (Observe)**: Target Function Keys Bar `F5` button.
  - *Explanation*: Copy selected file(s) from current panel to opposite panel (`复制到另一侧面板`), default shortcut `F5`.
- **Step 2.3 (Observe)**: Target Function Keys Bar `F6` button.
  - *Explanation*: Move selected file(s) to opposite panel (`移动到另一侧面板`), default shortcut `F6`.

### Chapter 3: 标签页 (Tab) 管理 (Tab Management - Interactive Mode)
- **Step 3.1 (Interactive)**: Target `active_panel.tab_widget`.
  - *Action*: Prompt user to open a new tab using `Ctrl+T` (or `⌘T` on macOS), or by double-clicking the empty space on the tab strip.
  - *Trigger*: `cm_NewTab` executed or tab count increases.
- **Step 3.2 (Interactive)**: Target `active_panel.tab_widget`.
  - *Action*: Prompt user to switch tabs with `Ctrl+Tab` or clicking the tab.
  - *Trigger*: `cm_NextTab` / `cm_PrevTab` or current tab index changed.
- **Step 3.3 (Interactive)**: Target `active_panel.tab_widget`.
  - *Action*: Prompt user to close the current tab using `Ctrl+W` (or `⌘W`).
  - *Trigger*: `cm_CloseTab` executed or tab count decreases.
- **Step 3.4 (Interactive)**: Target `active_panel.tab_widget` or Menu `Tabs -> Favorite Tabs`.
  - *Action*: Show how to bookmark tab layouts (Favorite Tabs) via Tab right-click or Menu.

### Chapter 4: 路径与目录导航 (Path Navigation - Interactive Mode)
- **Step 4.1 (Interactive)**: Target `active_panel.drive_combo` (Drive / Volume Selector).
  - *Action*: Let user inspect/switch mounted volumes or root directories.
  - *Trigger*: Drive combobox opened or index changed or shortcut pressed.
- **Step 4.2 (Interactive)**: Target `active_panel.breadcrumb_bar` or toolbar Parent Dir button.
  - *Action*: Prompt user to go up to parent directory using `Backspace` (or `⌘↑`).
  - *Trigger*: `cm_ChangeDirToParent` executed.
- **Step 4.3 (Interactive)**: Target Toolbar Back/Forward buttons.
  - *Action*: Prompt user to navigate back in path history using `Alt+Left` / `⌘[`.
  - *Trigger*: `cm_ViewHistoryPrev` executed.
- **Step 4.4 (Interactive)**: Target Breadcrumb bar history popup button or `Alt+Down` / `Ctrl+H`.
  - *Action*: Show and open recent directory history list.
  - *Trigger*: `cm_DirHistory` or history popup opened.

### Chapter 5: 视图与布局切换 (View Modes & Layout - Interactive Mode)
- **Step 5.1 (Interactive)**: Target Main Toolbar View Buttons / View Menu.
  - *Action*: Switch to Thumbnail View (`缩略图视图`, `Ctrl+Shift+F1`).
  - *Trigger*: `cm_ThumbnailsView` or view mode changed.
- **Step 5.2 (Interactive)**:
  - *Action*: Switch to Flat View (`平面视图`, `Ctrl+B`).
  - *Trigger*: `cm_FlatView` or view mode changed.
- **Step 5.3 (Interactive)**:
  - *Action*: Switch back to Detailed Columns View (`详细信息视图`, `Ctrl+F2`).
  - *Trigger*: `cm_ColumnsView` or view mode changed.
- **Step 5.4 (Interactive)**:
  - *Action*: Toggle Tree View (`目录树视图`, `cm_TreeView`).
  - *Trigger*: `cm_TreeView` toggled.
- **Step 5.5 (Interactive)**: Target Layout toggle (`水平/垂直分割面板`, `cm_HorizontalPanels`).
  - *Action*: Toggle between horizontal and vertical panel layouts.
  - *Trigger*: `cm_HorizontalPanels` executed.

### Chapter 6: 文件查看与编辑 (File Inspection - Observe Mode)
- **Step 6.1 (Observe)**: Target Bottom Function Keys Bar `F3` button.
  - *Explanation*: Universal Viewer (`查看文件`, `F3`). Supports text, images, audio, video, PDFs, and hexadecimal inspection.
- **Step 6.2 (Observe)**: Target Bottom Function Keys Bar `F4` button.
  - *Explanation*: Internal Text Editor (`编辑文件`, `F4`). Supports code editing, syntax highlighting, search/replace.

### Chapter 7: 高级功能与在线帮助 (Advanced Features & Portal)
- **Step 7.1 (Observe)**: Center Card.
  - *Summary*: Introduce advanced features not covered in the quick tutorial:
    - 📦 压缩与解压缩 (`Pack / Unpack Files`)
    - 🔍 高级文件搜索与内容检索 (`File Search`)
    - 🔄 文件夹双向同步 (`Synchronize Directories`)
    - 🧠 语义化命令与搜索 (`Semantic Command & Search`)
    - 🌐 远程网络连接管理 (`FTP, SFTP, WebDAV, Samba VFS`)
  - *Web Link*: Display clickable link: **https://cmder.aitobox.com** for full documentation and video tutorials.

### Step 8: 祝贺与完成 (Congratulations & Recap)
- **Step 8.1 (Conclusion)**:
  - 🎉 *Message*: "恭喜您已完成 ATBCmder 新手基础入门教程！"
  - 💡 *Reminder*: "如果您在日后需要复习，随时可以点击顶部菜单栏：【帮助】->【新手引导教程...】重新打开本教程。"
  - *Button*: "完成 (Finish)". Sets `tutorial_completed = True` in Config.

---

## 4. Interaction & Overlay Mechanism

### 4.1 QPainter Cutout & Masking
`TutorialOverlay` overrides `paintEvent`:
```python
painter = QPainter(self)
painter.setRenderHint(QPainter.RenderHint.Antialiasing)

# 1. Dark semi-transparent full-screen veil
full_path = QPainterPath()
full_path.addRect(QRectF(self.rect()))

# 2. Hollow out target widget rect (with padding & rounded corners)
target_rect = self.get_target_rect_in_overlay()
hole_path = QPainterPath()
hole_path.addRoundedRect(QRectF(target_rect), 8.0, 8.0)

mask_path = full_path.subtracted(hole_path)
painter.fillPath(mask_path, QColor(0, 0, 0, 175))

# 3. Draw accented pulsing border around hole
pen = QPen(QColor(41, 128, 185, 240), 2.5)  # Or theme highlight color
painter.setPen(pen)
painter.drawRoundedRect(QRectF(target_rect), 8.0, 8.0)
```

### 4.2 Event Routing in Mode B
- `TutorialOverlay` tracks `target_rect`.
- When `mousePressEvent(event)` occurs:
  - If `mode == "interactive"` and `target_rect.contains(event.pos())`:
    - The overlay allows the underlying widget to receive the click:
      - Option 1: Hide overlay momentarily, re-send click via `QApplication.sendEvent`, restore.
      - Option 2 (Cleaner in Qt): Use `setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)` or install an `eventFilter` on the `MainWindow` so keyboard shortcuts and widget clicks operate directly while the visual border remains visible.
  - If clicked outside `target_rect` and not on `TutorialCard`:
    - Consume the event with a subtle shake animation or flash of `TutorialCard` to gently guide the user.

### 4.3 Safe Command Interception
- `TutorialEngine` listens to `MainWindow.command_executed` signal or `CommandRegistry` dispatch.
- When `expected_command` matches:
  - Plays a soft visual success tick on `TutorialCard`.
  - Automatically schedules transition to next step after ~400ms delay.

---

## 5. Config Schema & Integration Points

### 5.1 Config Keys
In `src/atbcmder/core/config.py` `_DEFAULTS`:
```python
"tutorial": {
    "completed": False,
    "welcome_shown": False,
}
```

### 5.2 Application Startup Flow (`src/atbcmder/main.py`)
```python
window.show()

# After sandbox onboarding checks:
cfg = Config()
if not cfg.get("tutorial", "welcome_shown", default=False):
    # Schedule welcome dialog slightly after initial render (e.g. 400ms)
    QTimer.singleShot(400, lambda: window.check_first_run_tutorial())
```

### 5.3 Help Menu & Command Integration
In `MainWindow._init_menu()`:
```python
help_menu.addAction(
    tr("Interactive &Tutorial..."),
    self.cmd_Tutorial,
    QKeySequence("")
)
```
Add `cmd_Tutorial(self)` in `MainWindow` registered to `cm_Tutorial`:
- Creates or raises `TutorialEngine(self).start()`.

---

## 6. Internationalization (i18n)

All tutorial texts wrapped in `tr(...)`:
- English strings defined as default in code.
- Chinese (`zh_CN`, `zh_TW`), Japanese (`ja`), German (`de`), French (`fr`), Spanish (`es`) updated via POT/PO catalog.
- `TutorialCard` implements `retranslate_ui()` to allow real-time language switching without breaking active tour state.

---

## 7. Verification & Testing Plan

1. **Unit Tests**:
   - `tests/test_tutorial_steps.py`: Validate that all step IDs, target paths, and expected commands map to valid `MainWindow` elements and registered commands.
   - `tests/test_tutorial_engine.py`: Test step transition logic, skipping, chapter completion, and config save without requiring full GUI render.
   - `tests/test_tutorial_config.py`: Test reading and updating `tutorial.completed` and `tutorial.welcome_shown`.
2. **GUI / Integration Verification**:
   - Run ATBCmder in a test session:
     ```bash
     PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tutorial*.py
     ```
   - Launch app with fresh config, verify `TutorialWelcomeDialog` appears.
   - Click "Start Tutorial", step through all chapters (testing both interactive triggers and the "Skip" button).
   - Verify final congratulations screen and verify that `cm_Tutorial` from the Help menu successfully restarts the tour.
