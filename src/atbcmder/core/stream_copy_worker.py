"""
StreamCopyWorker: Streaming file transfer worker based on fsspec Virtual File System.
Supports chunked reading/writing for large files across local and network VFS implementations.
"""

from __future__ import annotations

import os
from typing import Callable, Optional, TYPE_CHECKING

from PySide6.QtCore import QObject, QThread, Signal

from atbcmder.vfs.vfs_manager import VFSManager

if TYPE_CHECKING:
    from fsspec.spec import AbstractFileSystem


def stream_copy_file(
    src_fs: AbstractFileSystem,
    src_path: str,
    dst_fs: AbstractFileSystem,
    dst_path: str,
    chunk_size: int = 4 * 1024 * 1024,
    progress_callback: Optional[Callable[[int], None]] = None,
) -> None:
    """
    Copy a single file from src_fs at src_path to dst_fs at dst_path in streaming chunks.

    :param src_fs: Source fsspec filesystem instance.
    :param src_path: Path on source filesystem.
    :param dst_fs: Destination fsspec filesystem instance.
    :param dst_path: Path on destination filesystem.
    :param chunk_size: Buffer size for streaming read/write in bytes.
    :param progress_callback: Optional callback invoked with the number of bytes copied per chunk.
    """
    dst_dir = os.path.dirname(dst_path)
    if dst_dir and not dst_fs.exists(dst_dir):
        dst_fs.makedirs(dst_dir, exist_ok=True)

    with src_fs.open(src_path, "rb") as sf, dst_fs.open(dst_path, "wb") as df:
        while True:
            chunk = sf.read(chunk_size)
            if not chunk:
                break
            df.write(chunk)
            if progress_callback:
                progress_callback(len(chunk))


class StreamCopyWorker(QThread):
    """
    Background worker thread performing streaming file/directory copies or moves across VFS backends.
    """

    progress_updated = Signal(int, int, str)  # (copied_bytes, total_bytes, current_file)
    progress_detailed = Signal(str, float, float, int, int, float, float)  # (current_file, bytes_done, total_bytes, f_done, f_total, speed, eta)
    operation_completed = Signal(bool, str)   # (success, message)
    operation_failed = Signal(str)            # (error_msg)
    finished = Signal(bool, str)              # (success, message) - standard Qt worker signal

    def __init__(
        self,
        sources: list[str],
        dest_dir: str,
        is_move: bool = False,
        chunk_size: int = 4 * 1024 * 1024,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.sources = sources
        self.dest_dir = dest_dir
        self.is_move = is_move
        self.chunk_size = chunk_size
        self._cancelled = False
        self._paused = False

    def pause(self) -> None:
        """Pause transfer operation."""
        self._paused = True

    def resume(self) -> None:
        """Resume transfer operation."""
        self._paused = False

    def cancel(self) -> None:
        """Request immediate cancellation of the transfer operation."""
        self._cancelled = True

    def _calculate_total_bytes(self) -> int:
        """Calculate total byte count across all source files and directories."""
        vm = VFSManager.get_instance()
        total_bytes = 0

        for src_url in self.sources:
            try:
                src_fs, clean_src = vm.get_fs(src_url)
                if src_fs.isfile(clean_src):
                    total_bytes += src_fs.size(clean_src)
                elif src_fs.isdir(clean_src):
                    files_info = src_fs.find(clean_src, detail=True)
                    if isinstance(files_info, dict):
                        for f_path, info in files_info.items():
                            if isinstance(info, dict) and info.get("type") == "file":
                                total_bytes += info.get("size", 0)
                            elif src_fs.isfile(f_path):
                                total_bytes += src_fs.size(f_path)
                    elif isinstance(files_info, list):
                        for f_path in files_info:
                            if src_fs.isfile(f_path):
                                total_bytes += src_fs.size(f_path)
            except Exception:
                # If sizing fails for an entry, continue without raising to allow best-effort estimate
                pass

        return total_bytes

    def run(self) -> None:
        """Execute the streaming copy/move operation."""
        try:
            vm = VFSManager.get_instance()
            dst_fs, clean_dest_dir = vm.get_fs(self.dest_dir)

            if clean_dest_dir and not dst_fs.exists(clean_dest_dir):
                dst_fs.makedirs(clean_dest_dir, exist_ok=True)

            total_bytes = self._calculate_total_bytes()
            copied_bytes = 0

            for src_url in self.sources:
                if self._cancelled:
                    break

                src_fs, clean_src = vm.get_fs(src_url)
                item_name = os.path.basename(clean_src.rstrip("/"))
                if not item_name:
                    item_name = "item"

                target_item_path = os.path.join(clean_dest_dir, item_name.lstrip("/"))

                if src_fs.isfile(clean_src):
                    def on_progress(chunk_len: int) -> None:
                        nonlocal copied_bytes
                        copied_bytes += chunk_len
                        self.progress_updated.emit(copied_bytes, total_bytes, item_name)

                    self.progress_updated.emit(copied_bytes, total_bytes, item_name)
                    stream_copy_file(
                        src_fs,
                        clean_src,
                        dst_fs,
                        target_item_path,
                        chunk_size=self.chunk_size,
                        progress_callback=on_progress,
                    )

                    if self.is_move and not self._cancelled:
                        src_fs.rm(clean_src)

                elif src_fs.isdir(clean_src):
                    target_base_dir = target_item_path
                    dst_fs.makedirs(target_base_dir, exist_ok=True)

                    for root, dirs, files in src_fs.walk(clean_src):
                        if self._cancelled:
                            break

                        rel_path = os.path.relpath(root, clean_src)
                        if rel_path == ".":
                            curr_dst_dir = target_base_dir
                        else:
                            curr_dst_dir = os.path.join(target_base_dir, rel_path.lstrip("/"))

                        for d in dirs:
                            dst_fs.makedirs(os.path.join(curr_dst_dir, d.lstrip("/")), exist_ok=True)

                        for f in files:
                            if self._cancelled:
                                break

                            s_file = os.path.join(root, f.lstrip("/"))
                            d_file = os.path.join(curr_dst_dir, f.lstrip("/"))
                            display_name = os.path.join(item_name, os.path.relpath(s_file, clean_src))

                            def on_progress(chunk_len: int, d_name: str = display_name) -> None:
                                nonlocal copied_bytes
                                copied_bytes += chunk_len
                                self.progress_updated.emit(copied_bytes, total_bytes, d_name)

                            self.progress_updated.emit(copied_bytes, total_bytes, display_name)
                            stream_copy_file(
                                src_fs,
                                s_file,
                                dst_fs,
                                d_file,
                                chunk_size=self.chunk_size,
                                progress_callback=on_progress,
                            )

                    if self.is_move and not self._cancelled:
                        src_fs.rm(clean_src, recursive=True)

            if self._cancelled:
                self.operation_failed.emit("Operation cancelled")
                self.finished.emit(False, "Operation cancelled")
                self.operation_completed.emit(False, "Operation cancelled")
            else:
                self.finished.emit(True, "Transfer completed successfully")
                self.operation_completed.emit(True, "Transfer completed successfully")

        except Exception as e:
            self.operation_failed.emit(str(e))
            self.finished.emit(False, str(e))
            self.operation_completed.emit(False, str(e))
