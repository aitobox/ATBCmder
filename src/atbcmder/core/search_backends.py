"""
Search backends for ATBCmder.
Provides a unified interface for file searching, including native Spotlight support on macOS
and a cross-platform fallback using os.walk.
"""
from __future__ import annotations

import datetime
import errno
import fnmatch
import io
import os
import re
import stat
import subprocess
import sys
import threading
import time
from typing import IO

from PySide6.QtCore import QThread, Signal

from .i18n import safe_tr, tr


class BaseSearchWorker(QThread):
    """Base interface for search workers."""
    file_found = Signal(str)      # filepath (individual, backward-compatible)
    batch_found = Signal(list)    # batch of filepaths (list[str])
    progress = Signal(str)        # status message
    finished_search = Signal(int, bool)  # total count, cancelled flag

    def __init__(
        self,
        start_dir: str,
        pattern: str,
        content_text: str = "",
        case_sensitive: bool = False,
        min_size: int = 0,
        max_size: int = -1,
        days_old: int = -1,
        is_regex: bool = False,
    ) -> None:
        super().__init__()
        self.start_dir = start_dir
        self.pattern = pattern
        self.content_text = content_text
        self.case_sensitive = case_sensitive
        self.min_size = min_size
        self.max_size = max_size
        self.days_old = days_old
        self.is_regex = is_regex
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True


def compile_search_regex(pattern: str) -> tuple[re.Pattern | None, str | None]:
    """Compile a search pattern into a regular expression object.

    If pattern is empty, '*', or '.*', returns (None, None) meaning match all files.
    If direct regex compilation fails due to unescaped glob wildcards (*, ? or ;)
    such as ``*hotkeys*``, ``*.py``, or ``*.py; *.txt``, attempts graceful normalization
    so that typical file patterns work seamlessly even in regex mode.

    Returns:
        tuple[re.Pattern | None, str | None]: (compiled_regex, error_msg)
    """
    clean = pattern.strip() if pattern else ""
    if not clean or clean in ("*", ".*"):
        return None, None

    first_err_msg = ""
    try:
        return re.compile(clean, re.IGNORECASE), None
    except re.error as e:
        first_err_msg = str(e)

    # Graceful fallback for glob-like wildcards (* -> .*, ? -> ., ; -> |)
    fixed = re.sub(r"(?<![.\\])\*", ".*", clean)
    fixed = re.sub(r"(?<![.\\(?])\?", ".", fixed)
    if ";" in fixed:
        fixed = "|".join(f"(?:{p.strip()})" for p in fixed.split(";") if p.strip())

    try:
        return re.compile(fixed, re.IGNORECASE), None
    except re.error:
        pass

    return None, first_err_msg


def _open_regular_text(filepath: str) -> IO[str]:
    """Open *filepath* for UTF-8 text reading, refusing FIFOs and special files."""
    if open is io.open and hasattr(os, "O_NONBLOCK"):
        fd = os.open(filepath, os.O_RDONLY | os.O_NONBLOCK)
        try:
            fst = os.fstat(fd)
            if not stat.S_ISREG(fst.st_mode):
                raise OSError(errno.EINVAL, "Not a regular file", filepath)
        except BaseException:
            os.close(fd)
            raise
        return os.fdopen(fd, "r", encoding="utf-8", errors="ignore")
    return open(filepath, "r", encoding="utf-8", errors="ignore")


class DeepScanWorker(BaseSearchWorker):
    """Background worker for recursive directory search using os.walk."""
    def run(self) -> None:
        count = 0
        now = datetime.datetime.now()

        if not os.path.isdir(self.start_dir):
            self.progress.emit(safe_tr("Directory not found: %s", self.start_dir))
            self.finished_search.emit(0, False)
            return

        regex = None
        patterns: list[str] = []
        if self.pattern and self.pattern != "*":
            if self.is_regex:
                regex, err = compile_search_regex(self.pattern)
                if err:
                    self.progress.emit(safe_tr("Invalid regular expression: %s", err))
                    self.finished_search.emit(0, False)
                    return
            else:
                raw_patterns = [p.strip() for p in self.pattern.split(";") if p.strip()]
                # If a pattern doesn't contain * or ?, wrap with * for fuzzy substring search
                patterns = [p if ("*" in p or "?" in p) else f"*{p}*" for p in raw_patterns]
        # Lower-case once here rather than per file inside the walk.
        patterns_lower = [p.lower() for p in patterns]
        # Only size/date/content filters need the stat() result.
        needs_stat = (
            self.min_size > 0 or self.max_size >= 0 or self.days_old > 0 or bool(self.content_text)
        )

        batch: list[str] = []
        last_emit_time = time.time()
        last_progress_time = 0.0

        for root, dirs, files in os.walk(self.start_dir):
            if self._cancelled:
                break
                
            now_time = time.time()
            if now_time - last_progress_time >= 0.15:
                self.progress.emit(safe_tr("Scanning: %s", root))
                last_progress_time = now_time
            
            # If content_text is empty, match both files and directories
            candidates: list[tuple[str, bool]] = [(f, False) for f in files]
            if not self.content_text:
                candidates.extend((d, True) for d in dirs)

            for name, is_dir in candidates:
                if self._cancelled:
                    break
                    
                # Match pattern
                if self.is_regex:
                    if regex is not None and not regex.search(name):
                        continue
                elif patterns_lower:
                    name_lower = name.lower()
                    matched = any(fnmatch.fnmatchcase(name_lower, p) for p in patterns_lower)
                    if not matched:
                        continue
                        
                filepath = os.path.join(root, name)
                
                try:
                    st = os.stat(filepath) if needs_stat else None
                    if st is not None and not is_dir:
                        # Size filter (files only)
                        if self.min_size > 0 and st.st_size < self.min_size:
                            continue
                        if self.max_size >= 0 and st.st_size > self.max_size:
                            continue
                        
                    # Date filter
                    if st is not None and self.days_old > 0:
                        item_date = datetime.datetime.fromtimestamp(st.st_mtime)
                        if (now - item_date).days > self.days_old:
                            continue
                            
                    # Content text filter (regular files only)
                    if st is not None and self.content_text:
                        if is_dir or not stat.S_ISREG(st.st_mode):
                            continue
                        found_content = False
                        target = self.content_text if self.case_sensitive else self.content_text.lower()
                        target_len = len(target)
                        overlap_size = target_len - 1
                        try:
                            with _open_regular_text(filepath) as f:
                                chunk_size = 65536
                                carry = ""
                                bytes_read = 0
                                max_bytes = 50 * 1024 * 1024  # Scan up to 50MB
                                while bytes_read < max_bytes:
                                    if self._cancelled:
                                        break
                                    chunk = f.read(chunk_size)
                                    if not chunk:
                                        break
                                    # ASCII text is one byte per char: skip the re-encode.
                                    bytes_read += (
                                        len(chunk) if chunk.isascii()
                                        else len(chunk.encode("utf-8", errors="ignore"))
                                    )
                                    text = carry + chunk
                                    search_in = text if self.case_sensitive else text.lower()
                                    if target in search_in:
                                        found_content = True
                                        break
                                    carry = text[-overlap_size:] if overlap_size > 0 else ""
                        except OSError:
                            pass
                        if self._cancelled:
                            break
                        if not found_content:
                            continue
                            
                    self.file_found.emit(filepath)
                    batch.append(filepath)
                    count += 1
                    
                    now_check = time.time()
                    if len(batch) >= 150 or (now_check - last_emit_time >= 0.05):
                        self.batch_found.emit(batch)
                        batch = []
                        last_emit_time = now_check
                    
                except OSError:
                    pass

        if batch and not self._cancelled:
            self.batch_found.emit(batch)
                    
        self.finished_search.emit(count, self._cancelled)


class SpotlightSearchWorker(BaseSearchWorker):
    """Background worker for searching using macOS Spotlight (mdfind)."""
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._process: subprocess.Popen | None = None
        self._proc_lock = threading.Lock()

    @staticmethod
    def _terminate_process(proc: subprocess.Popen) -> None:
        try:
            if proc.poll() is None:
                proc.terminate()
        except OSError:
            pass

    def cancel(self) -> None:
        with self._proc_lock:
            self._cancelled = True
            proc = self._process
        if proc is not None:
            self._terminate_process(proc)

    def run(self) -> None:
        count = 0
        if sys.platform != "darwin":
            self.finished_search.emit(count, self._cancelled)
            return

        if not os.path.isdir(self.start_dir):
            self.progress.emit(safe_tr("Directory not found: %s", self.start_dir))
            self.finished_search.emit(0, False)
            return

        from ..platform.macos import build_mdfind_query

        regex = None
        if self.is_regex:
            regex, err = compile_search_regex(self.pattern)
            if err:
                self.progress.emit(safe_tr("Invalid regular expression: %s", err))
                self.finished_search.emit(0, False)
                return

        if self._cancelled:
            self.finished_search.emit(0, True)
            return

        query_str = build_mdfind_query(
            self.pattern,
            self.content_text,
            self.min_size,
            self.max_size,
            self.days_old,
            is_regex=self.is_regex,
        )
        
        cmd = ["mdfind", "-onlyin", self.start_dir]
        if query_str:
            cmd.append(query_str)
        else:
            cmd.append("kMDItemDisplayName == '*'")
            
        self.progress.emit(tr("Searching Spotlight..."))
        
        try:
            with self._proc_lock:
                if self._cancelled:
                    self.finished_search.emit(0, True)
                    return

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )

            cancelled_during_start = False
            with self._proc_lock:
                self._process = proc
                if self._cancelled:
                    cancelled_during_start = True

            if cancelled_during_start:
                self._terminate_process(proc)
                try:
                    proc.wait(timeout=1.0)
                except (OSError, subprocess.SubprocessError):
                    pass
                self.finished_search.emit(0, True)
                return

            if proc.stdout is None:
                self.finished_search.emit(0, self._cancelled)
                return

            batch: list[str] = []
            last_emit_time = time.time()
            
            for line in proc.stdout:
                if self._cancelled:
                    self._terminate_process(proc)
                    break
                    
                filepath = line.strip()
                if filepath:
                    if not os.path.exists(filepath):
                        continue
                    if regex is not None:
                        filename = os.path.basename(filepath)
                        if not regex.search(filename):
                            continue
                    self.file_found.emit(filepath)
                    batch.append(filepath)
                    count += 1
                    
                    now_check = time.time()
                    if len(batch) >= 150 or (now_check - last_emit_time >= 0.05):
                        self.batch_found.emit(batch)
                        batch = []
                        last_emit_time = now_check
                    
            if batch and not self._cancelled:
                self.batch_found.emit(batch)

            proc.wait()
        except (FileNotFoundError, OSError):
            pass
        finally:
            with self._proc_lock:
                proc_to_clean = self._process
                self._process = None
            if proc_to_clean is not None:
                if proc_to_clean.poll() is None:
                    try:
                        proc_to_clean.kill()
                    except OSError:
                        pass
                close_stdout = getattr(proc_to_clean.stdout, "close", None)
                if callable(close_stdout):
                    try:
                        close_stdout()
                    except OSError:
                        pass
            
        self.finished_search.emit(count, self._cancelled)

