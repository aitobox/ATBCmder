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
