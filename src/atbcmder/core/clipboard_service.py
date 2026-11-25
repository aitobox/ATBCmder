"""ClipboardService state machine connecting UI to FinderBridge integration."""

import sys
from typing import Callable

from PySide6.QtCore import QObject, Signal

from atbcmder.platform.finder_bridge import FinderBridge


class ClipboardService(QObject):
    """Manages clipboard state, cut/copy paths, and bridges system pasteboard operations."""

    clipboard_changed = Signal()
    files_pasted = Signal(list, str, bool)  # (paths, target_dir, is_cut)

    def __init__(
        self,
        bridge: FinderBridge | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._cut_paths: set[str] = set()
        self._current_files: list[str] = []
        self._is_cut: bool = False

        if bridge is None:
            if sys.platform == "darwin":
                from atbcmder.platform.macos_finder import MacOSFinder

                self._bridge: FinderBridge = MacOSFinder()
            else:
                from atbcmder.platform.stub_finder import StubFinder

                self._bridge = StubFinder()
        else:
            self._bridge = bridge

    @property
    def finder(self) -> FinderBridge:
        """Access the underlying FinderBridge implementation."""
        return self._bridge

    @property
    def bridge(self) -> FinderBridge:
        """Alias for finder property."""
        return self._bridge

    def copy(self, paths: list[str]) -> None:
        """Copy files to clipboard (shortcut method)."""
        self.copy_files(paths, cut=False)

    def cut(self, paths: list[str]) -> None:
        """Cut files to clipboard (shortcut method)."""
        self.copy_files(paths, cut=True)

    def copy_files(self, paths: list[str], cut: bool = False) -> None:
        """Store paths and cut state, write to Finder bridge, emit signal."""
        self._current_files = list(paths)
        self._is_cut = cut
        self._cut_paths = set(paths) if cut else set()

        self._bridge.write_clipboard_files(paths, cut=cut)
        self.clipboard_changed.emit()

    def paste(
        self,
        dest_dir: str,
        callback: Callable[[list[str], str, bool], None] | None = None,
    ) -> None:
        """Paste files from clipboard to destination directory."""
        files = self._bridge.read_clipboard_files()
        if not files:
            return

        paths_to_move = [p for p, is_cut in files if is_cut]
        paths_to_copy = [p for p, is_cut in files if not is_cut]

        if callback is not None:
            if paths_to_copy:
                callback(paths_to_copy, dest_dir, False)
            if paths_to_move:
                callback(paths_to_move, dest_dir, True)

        if paths_to_copy:
            self.files_pasted.emit(paths_to_copy, dest_dir, False)
        if paths_to_move:
            self.files_pasted.emit(paths_to_move, dest_dir, True)

        self.clear()

    def paste_as_move(
        self,
        dest_dir: str,
        callback: Callable[[list[str], str, bool], None] | None = None,
    ) -> None:
        """Paste files as move operation regardless of original cut state."""
        files = self._bridge.read_clipboard_files()
        if not files:
            return

        paths = [p for p, _ in files]
        if callback is not None:
            callback(paths, dest_dir, True)

        self.files_pasted.emit(paths, dest_dir, True)
        self.clear()

    def paste_files(
        self,
        target_dir: str,
        callback: Callable[[list[str], str, bool], None] | None = None,
    ) -> None:
        """Alias for paste method."""
        self.paste(dest_dir=target_dir, callback=callback)

    def get_cut_paths(self) -> frozenset[str]:
        """Get current set of cut file paths."""
        return frozenset(self._cut_paths)

    def is_path_cut(self, path: str) -> bool:
        """O(1) membership check — use in hot paths like paint()."""
        return path in self._cut_paths

    def get_clipboard_state(self) -> tuple[list[str], bool]:
        """Consult bridge to get current clipboard (paths, is_cut)."""
        files = self._bridge.read_clipboard_files()
        if not files:
            self._is_cut = False
            self._cut_paths.clear()
            self._current_files.clear()
            return [], False

        paths = [p for p, _ in files]
        is_cut = any(cut for _, cut in files) or (self._is_cut and paths == self._current_files)
        if not is_cut:
            self._is_cut = False
            self._cut_paths.clear()
        self._current_files = paths
        return paths, is_cut

    def clear(self) -> None:
        """Clear cut paths and reset state."""
        had_changes = bool(self._cut_paths or self._current_files or self._is_cut)
        self._cut_paths.clear()
        self._current_files.clear()
        self._is_cut = False
        if had_changes:
            self.clipboard_changed.emit()
