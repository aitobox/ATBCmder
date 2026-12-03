# Audio Player F3 Prepend-and-Play Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pressing F3 (or opening an audio file from the main panel or search dialog) while the built-in audio player is already running moves/inserts the requested track(s) to index 0 of the playlist, shifts existing tracks down, starts playback from index 0 immediately, and keeps the player in the background mini-bar without popping up if it is currently backgrounded.

**Architecture:** Add a dedicated `AudioPlayerDialog.prepend_and_play(paths)` method while leaving `append_tracks(paths)` unchanged for drag-and-drop and `.m3u` playlist loading. Route all file-manager audio triggers (`_open_audio_paths` and `_on_search_view_file`) through `prepend_and_play` when a valid active player exists, and flush the mini-bar marquee immediately in `AudioMixin._on_audio_track_changed`.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), shiboken6, pytest / pytest-qt, ruff.

**Spec:** `docs/superpowers/specs/2026-12-03-audio-player-f3-prepend-play-design.md`

## Global Constraints

- Reuse the existing singleton `MainWindow._active_audio_player`; never destroy and recreate a live `AudioPlayerDialog` when switching tracks.
- Keep `AudioPlayerDialog.append_tracks()` semantics and existing tests unchanged (drag-and-drop and Load Playlist continue appending to the tail without interrupting playback).
- Do not restore or show `AudioPlayerDialog` when it is hidden in the background mini-bar.
- Do not introduce new UI widgets, settings, or translatable strings.
- All functions must carry full Python type annotations; `conda run -n ATBCmder ruff check src` must pass cleanly.

## Review Focus

- **Existing track deduplication (both lower in list and already at index 0):** `[A, C, B]` + F3 on `B` must produce `[B, A, C]` with no duplicates; `[B, A]` + F3 on `B` keeps `[B, A]` and restarts `B` (covered in Task 1).
- **Multi-select with duplicate inputs and mixed metadata cache:** `[B1, B2, B1]` where `B1` is cached and `B2` is a real uncached file must deduplicate to `[B1, B2, ...]` and still schedule background metadata extraction for `B2` even though `play_track(0)` sees `B1` cached (covered in Task 1).
- **Playlist scroll position:** When the playlist is scrolled down, prepending a track must scroll `playlist_widget` back to row 0 so the newly playing track is visible (covered in Task 1).
- **Background mini-bar immediacy and non-popup:** While backgrounded, triggering `_open_audio_paths([B])` must not show the dialog, must keep `_audio_bg_widget` visible, and must refresh `_audio_marquee_label` text immediately without waiting for the 250ms timer tick (covered in Task 2).
- **Stale / destroyed `_active_audio_player` wrapper:** If `_active_audio_player` fails `shiboken_is_valid`, `_open_audio_paths` must instantiate a fresh `AudioPlayerDialog` rather than raising `RuntimeError` (covered in Task 2).

---

### Task 1: Add `AudioPlayerDialog.prepend_and_play`

**Files:**
- Modify: `src/atbcmder/ui/audio_player_dialog.py:790-820`
- Test: `tests/viewer/test_audio_player_dialog.py`

**Interfaces:**
- Consumes: `AudioPlayerDialog._populate_playlist_items(self) -> None`, `AudioPlayerDialog.play_track(self, index: int) -> None`, `AudioPlayerDialog._schedule_metadata_extraction(self, priority_path: str | None = None) -> None`, `_is_regular_file(filepath: str) -> bool`.
- Produces: `AudioPlayerDialog.prepend_and_play(self, paths: list[str]) -> None`.

- [ ] **Step 1: Write the failing unit tests in `tests/viewer/test_audio_player_dialog.py`**

Add these tests right after `test_audio_player_append_empty`:

```python
def test_audio_player_prepend_and_play_inserts_at_front_and_switches(
    qtbot: Any, make_player: Any, monkeypatch
) -> None:
    dlg = make_player(["/dummy/1.mp3", "/dummy/2.mp3"], 0)
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.PlayingState)
    scrolled: list[bool] = []
    monkeypatch.setattr(dlg.playlist_widget, "scrollToTop", lambda: scrolled.append(True))

    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker:
        dlg.prepend_and_play(["/dummy/3.mp3"])

    assert blocker.args == ["/dummy/3.mp3"]
    assert dlg.filepaths == ["/dummy/3.mp3", "/dummy/1.mp3", "/dummy/2.mp3"]
    assert dlg.current_index == 0
    assert dlg.playlist_widget.currentRow() == 0
    assert [dlg.playlist_widget.item(i).text() for i in range(3)] == ["3.mp3", "1.mp3", "2.mp3"]
    assert scrolled == [True]


def test_audio_player_prepend_and_play_moves_existing_track_without_duplicate(
    qtbot: Any, make_player: Any, monkeypatch
) -> None:
    dlg = make_player(["/dummy/1.mp3", "/dummy/2.mp3", "/dummy/3.mp3"], 0)
    monkeypatch.setattr(dlg.player, "playbackState", lambda: QMediaPlayer.PlaybackState.PlayingState)

    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker:
        dlg.prepend_and_play(["/dummy/3.mp3"])
    assert blocker.args == ["/dummy/3.mp3"]
    assert dlg.filepaths == ["/dummy/3.mp3", "/dummy/1.mp3", "/dummy/2.mp3"]
    assert dlg.current_index == 0

    # Re-triggering track already at index 0 keeps order and restarts playback.
    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker2:
        dlg.prepend_and_play(["/dummy/3.mp3"])
    assert blocker2.args == ["/dummy/3.mp3"]
    assert dlg.filepaths == ["/dummy/3.mp3", "/dummy/1.mp3", "/dummy/2.mp3"]
    assert dlg.current_index == 0


def test_audio_player_prepend_and_play_multi_select_and_uncached_metadata(
    qtbot: Any, make_player: Any, monkeypatch, tmp_path
) -> None:
    b1 = str(tmp_path / "b1.mp3")
    b2 = str(tmp_path / "b2.mp3")
    (tmp_path / "b1.mp3").write_bytes(b"ID3")
    (tmp_path / "b2.mp3").write_bytes(b"ID3")

    dlg = make_player(["/dummy/a.mp3", b2], 0)
    # Cache b1 so play_track(0) hits cache, leaving b2 uncached.
    dlg._metadata_cache[b1] = ("B1 Title", None, None, None)
    scheduled: list[str | None] = []
    monkeypatch.setattr(
        dlg,
        "_schedule_metadata_extraction",
        lambda priority_path=None: scheduled.append(priority_path),
    )

    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker:
        dlg.prepend_and_play([b1, b2, b1])

    assert blocker.args == [b1]
    assert dlg.filepaths == [b1, b2, "/dummy/a.mp3"]
    assert dlg.current_index == 0
    assert len(scheduled) == 1


def test_audio_player_prepend_and_play_empty_does_not_interrupt(
    make_player: Any, monkeypatch
) -> None:
    dlg = make_player(["/dummy/1.mp3"], 0)
    changed: list[str] = []
    dlg.track_changed.connect(changed.append)

    dlg.prepend_and_play([])
    dlg.prepend_and_play([""])

    assert changed == []
    assert dlg.filepaths == ["/dummy/1.mp3"]
    assert dlg.current_index == 0
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run:
```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/viewer/test_audio_player_dialog.py -k prepend_and_play -v
```
Expected: FAIL with `AttributeError: 'AudioPlayerDialog' object has no attribute 'prepend_and_play'`.

- [ ] **Step 3: Implement `prepend_and_play(self, paths: list[str]) -> None` in `src/atbcmder/ui/audio_player_dialog.py`**

Add `prepend_and_play(self, paths: list[str]) -> None` directly after `append_tracks`:
- Deduplicate non-empty entries in `paths` preserving order (`requested`); return early if empty.
- Rebuild `self.filepaths` as `requested + [p for p in self.filepaths if p not in set(requested)]`.
- Call `self._populate_playlist_items()`.
- Track whether `requested[0]` was already cached before calling `self.play_track(0)`.
- Call `self.play_track(0)` and `self.playlist_widget.scrollToTop()`.
- If `requested[0]` was already in `self._metadata_cache` and any remaining track in `requested[1:]` is an uncached regular file (`p not in self._metadata_cache and _is_regular_file(p)`), call `self._schedule_metadata_extraction()`.

- [ ] **Step 4: Run audio player tests to verify pass and no regressions**

Run:
```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/viewer/test_audio_player_dialog.py tests/viewer/test_audio_player_pro.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit Task 1**

```bash
git add src/atbcmder/ui/audio_player_dialog.py tests/viewer/test_audio_player_dialog.py
git commit -m "feat(audio): add prepend_and_play to AudioPlayerDialog"
```

---

### Task 2: Wire `MainWindow` Audio Triggers to `prepend_and_play` and Refresh Mini-Bar Immediately

**Files:**
- Modify: `src/atbcmder/ui/main_window.py:2402-2416` (`_open_audio_paths`)
- Modify: `src/atbcmder/ui/main_window.py:3201-3215` (`_on_search_view_file`)
- Modify: `src/atbcmder/ui/main_window_audio.py:188-193` (`_on_audio_track_changed`)
- Test: `tests/panels/test_main_window_commands.py`

**Interfaces:**
- Consumes: `AudioPlayerDialog.prepend_and_play(self, paths: list[str]) -> None` (from Task 1), `shiboken_is_valid` (already imported in `main_window.py`).
- Produces:
  - `MainWindow._open_audio_paths(self, audio_paths: list[str]) -> None` calls `prepend_and_play(audio_paths)` on a live `_active_audio_player` without showing/restoring a backgrounded dialog.
  - `MainWindow._on_search_view_file(self, filepath: str) -> None` delegates audio paths to `self._open_audio_paths([filepath])`.
  - `AudioMixin._on_audio_track_changed(self, filepath: str) -> None` updates `_audio_marquee_label` immediately via `self._update_audio_marquee()`.

- [ ] **Step 1: Write the failing integration tests in `tests/panels/test_main_window_commands.py`**

Add tests covering background mini-bar non-popup + immediate marquee refresh, search dialog audio F3 delegation, and stale `_active_audio_player` recovery:

```python
def test_open_audio_paths_prepends_without_restoring_background_player(
    isolated_main_win, tmp_path, monkeypatch
) -> None:
    from PySide6.QtMultimedia import QMediaPlayer

    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)
    song_a = tmp_path / "song_a.mp3"
    song_b = tmp_path / "song_b.mp3"
    song_a.write_bytes(b"ID3")
    song_b.write_bytes(b"ID3")

    isolated_main_win._open_audio_paths([str(song_a)])
    dlg = isolated_main_win._active_audio_player
    assert dlg is not None
    try:
        # Move player to background mini-bar
        dlg._on_background_clicked()
        assert not dlg.isVisible()
        assert not isolated_main_win._audio_bg_widget.isHidden()

        # Pressing F3 / opening song B prepends and plays B without popping dialog back up
        isolated_main_win._open_audio_paths([str(song_b)])

        assert isolated_main_win._active_audio_player is dlg
        assert dlg.filepaths == [str(song_b), str(song_a)]
        assert dlg.current_index == 0
        assert not dlg.isVisible()
        assert not isolated_main_win._audio_bg_widget.isHidden()
        assert "song_b.mp3" in isolated_main_win._audio_marquee_label.text()
    finally:
        dlg.cleanup()
        dlg.close()
        isolated_main_win._on_audio_player_finished()


def test_search_view_audio_delegates_to_open_audio_paths(
    isolated_main_win, tmp_path
) -> None:
    song = tmp_path / "found.mp3"
    song.write_bytes(b"ID3")
    mock_player = MagicMock()
    isolated_main_win._active_audio_player = mock_player

    isolated_main_win._on_search_view_file(str(song))

    mock_player.prepend_and_play.assert_called_once_with([str(song)])


def test_open_audio_paths_recreates_when_active_player_is_invalid(
    isolated_main_win, tmp_path, monkeypatch
) -> None:
    song = tmp_path / "fresh.mp3"
    song.write_bytes(b"ID3")
    dead_player = MagicMock()
    isolated_main_win._active_audio_player = dead_player
    new_player = MagicMock()

    monkeypatch.setattr("atbcmder.ui.main_window.shiboken_is_valid", lambda obj: obj is not dead_player)
    with patch("atbcmder.ui.main_window.AudioPlayerDialog", return_value=new_player) as mock_cls:
        isolated_main_win._open_audio_paths([str(song)])

    mock_cls.assert_called_once_with([str(song)], 0, isolated_main_win)
    dead_player.prepend_and_play.assert_not_called()
    new_player.show.assert_called_once()
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run:
```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/panels/test_main_window_commands.py -k "open_audio_paths or search_view_audio" -v
```
Expected: FAIL (`song_b` appended instead of prepended / `prepend_and_play` not called / dead player not recreated).

- [ ] **Step 3: Update `main_window.py` and `main_window_audio.py`**

1. In `src/atbcmder/ui/main_window.py` (`_open_audio_paths`, lines 2402–2416):
   - Update docstring to describe opening or prepending-and-playing in the shared `AudioPlayerDialog`.
   - Check `if self._active_audio_player is not None and shiboken_is_valid(self._active_audio_player):` and call `self._active_audio_player.prepend_and_play(audio_paths)` (do not call `show()`/`showNormal()`/`_restore_audio_dialog()`).
   - Otherwise create `AudioPlayerDialog(audio_paths, 0, self)`, connect signals, and `show()`.
2. In `src/atbcmder/ui/main_window.py` (`_on_search_view_file`, lines 3201–3215):
   - Replace the duplicated `if self._active_audio_player: ... else: AudioPlayerDialog(...)` block with `self._open_audio_paths([filepath])`.
3. In `src/atbcmder/ui/main_window_audio.py` (`_on_audio_track_changed`, lines 188–193):
   - After setting `_audio_marquee_text`, `_audio_marquee_pos = 0`, and tooltip, call `self._update_audio_marquee()` so the mini-bar label reflects the new track immediately.

- [ ] **Step 4: Run targeted tests and lint gate**

Run:
```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/viewer/test_audio_player_dialog.py tests/viewer/test_audio_player_pro.py tests/panels/test_main_window_commands.py tests/panels/test_main_window_theme_and_panels.py -q
conda run -n ATBCmder ruff check src
```
Expected: All tests PASS and `ruff check src` exits 0 with no warnings.

- [ ] **Step 5: Commit Task 2 (and spec/plan docs if not yet committed)**

```bash
git add src/atbcmder/ui/main_window.py src/atbcmder/ui/main_window_audio.py tests/panels/test_main_window_commands.py
git commit -m "feat(audio): prepend and play on F3 while keeping background mini-bar"
```
