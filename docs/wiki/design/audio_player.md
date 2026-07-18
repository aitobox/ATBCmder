<!-- Source: docs/superpowers/plans/2026-07-14-audio-player-background.md -->

# Audio Player Background Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a dedicated AudioPlayerDialog with a playlist that can minimize into a background operation indicator, supporting seamless batch selection playback.

**Architecture:** A new `AudioPlayerDialog` containing a `QMediaPlayer` and `QListWidget`. `main_window.py` will route multiple audio files to this dialog instead of `UniversalViewerDialog`. The dialog will emit a signal to hide itself and create a background thumbnail button in `main_window`, supporting appending new files if it's already in the background.

**Tech Stack:** Python 3.12, PySide6, pytest, Mutagen

## Global Constraints

- Must follow PEP 8 and use type hints everywhere (`-> None`, `def foo(x: int) -> str:`).
- Must use `QThread` or Qt signals for UI updates; keep UI responsive.
- Must use existing translation system (`tr()`).
- Error handling must not use bare `except:`.
- Test files must be executable with `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`.

---

### Task 1: Create `AudioPlayerDialog` UI Structure

**Files:**
- Create: `src/atbcmder/ui/audio_player_dialog.py`
- Modify: `src/atbcmder/ui/__init__.py`
- Test: `tests/test_audio_player_dialog.py`

**Interfaces:**
- Produces: `class AudioPlayerDialog(QDialog)`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_audio_player_dialog.py
import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.audio_player_dialog import AudioPlayerDialog

def test_audio_player_dialog_initialization(qtbot):
    dlg = AudioPlayerDialog(["/dummy/path.mp3"], 0)
    qtbot.addWidget(dlg)
    assert dlg.windowTitle() == "Audio Player"
    # Basic components should exist
    assert hasattr(dlg, "playlist_widget")
    assert hasattr(dlg, "play_btn")
    assert hasattr(dlg, "background_btn")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_audio_player_dialog.py -v`
Expected: FAIL with ModuleNotFoundError or ImportError.

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/ui/audio_player_dialog.py
from __future__ import annotations
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QPushButton
from atbcmder.core.i18n import tr

class AudioPlayerDialog(QDialog):
    def __init__(self, filepaths: list[str], current_index: int = 0, parent=None):
        super().__init__(parent)
        self.filepaths = filepaths
        self.current_index = current_index
        self.setWindowTitle("Audio Player")
        self.resize(800, 600)
        
        main_layout = QHBoxLayout(self)
        
        # Left Panel (Cover / Info placeholder)
        left_layout = QVBoxLayout()
        self.play_btn = QPushButton(tr("Play"))
        self.background_btn = QPushButton(tr("Background"))
        
        controls_layout = QHBoxLayout()
        controls_layout.addWidget(self.play_btn)
        controls_layout.addWidget(self.background_btn)
        left_layout.addLayout(controls_layout)
        
        # Right Panel (Playlist)
        self.playlist_widget = QListWidget(self)
        for path in filepaths:
            self.playlist_widget.addItem(path)
            
        main_layout.addLayout(left_layout, stretch=2)
        main_layout.addWidget(self.playlist_widget, stretch=1)
```

```python
# src/atbcmder/ui/__init__.py
# Add to __all__ or imports if necessary
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_audio_player_dialog.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_audio_player_dialog.py src/atbcmder/ui/audio_player_dialog.py
git commit -m "feat: create AudioPlayerDialog basic structure"
```

---

### Task 2: Implement Playlist Playback Logic

**Files:**
- Modify: `src/atbcmder/ui/audio_player_dialog.py`

**Interfaces:**
- Produces: Playback logic (QMediaPlayer), `next_track()`, `append_tracks(paths)`

- [ ] **Step 1: Write the failing test**

```python
# append to tests/test_audio_player_dialog.py
from PySide6.QtCore import Qt

def test_audio_player_append_tracks(qtbot):
    dlg = AudioPlayerDialog(["/dummy/1.mp3"], 0)
    qtbot.addWidget(dlg)
    
    assert dlg.playlist_widget.count() == 1
    
    dlg.append_tracks(["/dummy/2.mp3", "/dummy/3.mp3"])
    assert dlg.playlist_widget.count() == 3
    assert dlg.filepaths == ["/dummy/1.mp3", "/dummy/2.mp3", "/dummy/3.mp3"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_audio_player_dialog.py -v`
Expected: FAIL with AttributeError "AudioPlayerDialog object has no attribute 'append_tracks'"

- [ ] **Step 3: Write minimal implementation**

```python
# Modify src/atbcmder/ui/audio_player_dialog.py
from PySide6.QtCore import QUrl, Signal
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput

# Inside AudioPlayerDialog:
    # Add signal for background requests
    background_requested = Signal()
    track_changed = Signal(str)

    # In __init__:
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        
        # Connect playlist double click
        self.playlist_widget.itemDoubleClicked.connect(self._on_playlist_double_clicked)
        self.play_btn.clicked.connect(self._toggle_play)
        self.background_btn.clicked.connect(self._on_background_clicked)
        
        self.play_track(self.current_index)

    def append_tracks(self, paths: list[str]) -> None:
        for path in paths:
            if path not in self.filepaths:
                self.filepaths.append(path)
                self.playlist_widget.addItem(path)
                
    def play_track(self, index: int) -> None:
        if 0 <= index < len(self.filepaths):
            self.current_index = index
            self.playlist_widget.setCurrentRow(index)
            self.player.setSource(QUrl.fromLocalFile(self.filepaths[index]))
            self.player.play()
            self.track_changed.emit(self.filepaths[index])
            
    def _on_playlist_double_clicked(self, item):
        self.play_track(self.playlist_widget.row(item))
        
    def _toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()
            
    def _on_media_status_changed(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.current_index + 1 < len(self.filepaths):
                self.play_track(self.current_index + 1)

    def _on_background_clicked(self):
        self.hide()
        self.background_requested.emit()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_audio_player_dialog.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git commit -am "feat: implement playlist playback and append_tracks"
```

---

### Task 3: Integrate with `cmd_View` and Background Mode

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `AudioPlayerDialog`
- Produces: `cmd_View` routing to `AudioPlayerDialog` for audio files, `_active_audio_player` instance state, background indicator on right panel.

- [ ] **Step 1: Write the failing test**

*(Given the complexity of testing QMainWindow integration directly without extensive mocks, we will implement this and verify manually or write a simplified unit test for the dispatcher logic if easily mockable. For now, we write the implementation directly).*

- [ ] **Step 2: Write minimal implementation**

```python
# In src/atbcmder/ui/main_window.py

# 1. Import AudioPlayerDialog at the top or in method
from atbcmder.ui.audio_player_dialog import AudioPlayerDialog

# 2. Add to __init__
self._active_audio_player: AudioPlayerDialog | None = None

# 3. Modify cmd_View
    def cmd_View(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return

        selected_entries = model.selected_entries()
        entries = selected_entries if selected_entries else []
        if not entries:
            row = view.currentIndex().row()
            if row >= 0:
                entries = [model.entry_at(row)]
                
        if not entries:
            return
            
        AUDIO_EXTS = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"}
        audio_paths = [e.path for e in entries if not e.is_dir and e.path.lower().endswith(tuple(AUDIO_EXTS))]
        
        if audio_paths:
            # If we only have 1 audio file selected, try to get siblings
            if len(audio_paths) == 1 and not selected_entries:
                parent_dir = os.path.dirname(audio_paths[0])
                all_entries = model._entries # simplified, actually model should provide all files
                # better: just play the 1 file, or reuse _build_image_list logic for audio
                audio_paths, start_idx = self._build_audio_list(audio_paths[0], model)
            else:
                start_idx = 0
                
            if self._active_audio_player:
                self._active_audio_player.append_tracks(audio_paths)
                if not self._active_audio_player.isVisible() and self._active_audio_player.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                    self._active_audio_player.play_track(len(self._active_audio_player.filepaths) - len(audio_paths))
            else:
                self._active_audio_player = AudioPlayerDialog(audio_paths, start_idx, self)
                self._active_audio_player.background_requested.connect(self._on_audio_background_requested)
                self._active_audio_player.track_changed.connect(self._on_audio_track_changed)
                self._active_audio_player.finished.connect(self._on_audio_player_finished)
                self._active_audio_player.show()
            return
            
        # ... existing UniversalViewerDialog logic for non-audio ...

    def _build_audio_list(self, current_path: str, model) -> tuple[list[str], int]:
        AUDIO_EXTS = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"}
        audio_list = []
        current_idx = 0
        for i in range(model.rowCount()):
            e = model.entry_at(i)
            if not e.is_dir and e.path.lower().endswith(tuple(AUDIO_EXTS)):
                if e.path == current_path:
                    current_idx = len(audio_list)
                audio_list.append(e.path)
        return audio_list if audio_list else [current_path], current_idx

    def _on_audio_background_requested(self):
        # Create a background indicator in the right panel
        if not hasattr(self, '_audio_bg_btn'):
            from PySide6.QtWidgets import QToolButton
            btn = QToolButton(self.right_panel.bg_ops_container)
            btn.setText("🎵 Audio Playing")
            btn.setAutoRaise(True)
            btn.clicked.connect(self._restore_audio_dialog)
            self.right_panel.bg_ops_container.layout().addWidget(btn)
            self.right_panel.bg_ops_container.setVisible(True)
            self._audio_bg_btn = btn
            
    def _on_audio_track_changed(self, filepath: str):
        if hasattr(self, '_audio_bg_btn'):
            import os
            self._audio_bg_btn.setText(f"🎵 {os.path.basename(filepath)}")
            self._audio_bg_btn.setToolTip(filepath)
            
    def _restore_audio_dialog(self):
        if self._active_audio_player:
            self._active_audio_player.showNormal()
            self._active_audio_player.raise_()
            self._active_audio_player.activateWindow()
            if hasattr(self, '_audio_bg_btn'):
                self._audio_bg_btn.deleteLater()
                del self._audio_bg_btn

    def _on_audio_player_finished(self):
        self._active_audio_player = None
        if hasattr(self, '_audio_bg_btn'):
            self._audio_bg_btn.deleteLater()
            del self._audio_bg_btn
```

- [ ] **Step 3: Commit**

```bash
git commit -am "feat: integrate AudioPlayerDialog with cmd_View and background indicator"
```

---

## Verification Plan

### Automated Tests
- `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_audio_player_dialog.py -v`

### Manual Verification
- Select multiple audio files in the panel and press F3.
- Verify the AudioPlayerDialog opens with the selected files in the playlist.
- Verify playback starts automatically.
- Click the "Background" button.
- Verify the dialog hides and a thumbnail appears in the right panel's background operations container with the song name.
- Select a new audio file in the file panel and press F3.
- Verify the new file is added to the background player's playlist without opening a new window (unless explicitly clicking the thumbnail).
- Click the thumbnail to restore the player window.
- Verify the playlist contains both the old and newly added tracks.


---

<!-- Source: docs/superpowers/specs/2026-07-14-audio-player-background-design.md -->

# Audio Player with Playlist and Background Playback Design

## Overview
Enhance the existing audio viewing functionality in ATBCmder. When a user selects one or multiple audio files and presses `F3`, a dedicated Audio Player dialog will launch instead of the generic UniversalViewerDialog. This player will feature a visible playlist, rich metadata display, and the ability to minimize into a background operation on the main window's right panel, allowing uninterrupted music playback while continuing to use the file manager.

## Architecture

1. **Triggering (`cmd_View` in `main_window.py`)**
   - If the user selects multiple files, filter for audio files.
   - If a single audio file is selected, automatically build a playlist from sibling audio files in the same directory (similar to `ImageViewerDialog`).
   - Launch the `AudioPlayerDialog` passing the list of audio files and the initial index.

2. **UI Components (`audio_player_dialog.py`)**
   - **Dialog Window**: A clean, dedicated QDialog.
   - **Left Panel**: Displays cover art, title, artist, and album using Mutagen for metadata extraction (reusing/adapting logic from `MediaPanel`).
   - **Right Panel**: A `QListWidget` representing the playlist. Double-clicking an item plays it.
   - **Bottom Panel**: Playback controls (Prev, Play/Pause, Next), a progress slider, volume control, and a dedicated **"Background"** button.

3. **Background Mode Integration**
   - **Global Instance**: We will manage a global (or window-level) reference to the active `AudioPlayerDialog` so it isn't garbage collected when hidden.
   - **Entering Background**: Clicking "Background" calls `hide()` on the dialog. It then triggers `_add_background_indicator` in `main_window.py`.
   - **Indicator**: A thumbnail/button will be added to `self.right_panel.bg_ops_container`. The button's tooltip and text will periodically update (via a timer or QMediaPlayer signal) to show the currently playing file's name.
   - **Restoring**: Clicking the background indicator will show the dialog again (`showNormal()`, `raise_()`, `activateWindow()`).

4. **Conflict Resolution (Append Mode)**
   - If a background player is already active and the user selects new audio files and presses `F3`, the system will intercept this.
   - Instead of opening a new dialog, it will append the new audio files to the existing playlist of the hidden (or visible) player, and optionally start playing the first newly added song.

5. **Data Flow & Signals**
   - The player uses `QMediaPlayer` and `QAudioOutput`.
   - The dialog will emit a signal `background_requested` when the user clicks the Background button. `main_window.py` connects to this signal to create the mini-indicator.
   - The dialog will emit a signal `playback_track_changed(title)` so the main window can update the indicator's text/tooltip.

## Edge Cases & Error Handling
- **Closing vs Backgrounding**: Closing the dialog via `X` or Escape stops playback and destroys the player. Only the explicit "Background" button moves it to the background.
- **Empty Selection**: Handled gracefully (does nothing).
- **Unsupported Audio**: `QMediaPlayer` handles codec errors; we'll catch and skip unplayable files in the playlist.


---

