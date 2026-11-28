"""Transfer Dispatcher selecting between QThread and Subprocess Worker."""
from __future__ import annotations

import logging
import sys
import subprocess
import os
import threading
import time

logger = logging.getLogger(__name__)
from PySide6.QtCore import QThread, Signal
from atbcmder.core.file_ops import CopyMoveWorker, validate_rename_to
from atbcmder.core.copy_options import CopyOptions, from_config
from atbcmder.platform.macos_xattr import is_network_filesystem
from atbcmder.utils.qt_utils import safe_qthread_cleanup
from atbcmder.worker.ipc_protocol import serialize_ipc_message, deserialize_ipc_message, IPCMessageType

LARGE_FILE_THRESHOLD_BYTES = 100 * 1024 * 1024  # 100 MB
# Seconds a cancelled child may take to stop on its own before it is terminated.
CANCEL_GRACE_SECONDS = 3.0

def should_use_process_worker(
    sources: list[str],
    dest_dir: str,
    total_size: int = 0,
    low_impact: bool = False,
) -> bool:
    for s in sources + [dest_dir]:
        if s.startswith("vfs://") or "://" in s:
            return False
    if low_impact:
        return True
    if total_size >= LARGE_FILE_THRESHOLD_BYTES:
        return True
    for s in sources + [dest_dir]:
        if "smb" in s.lower() or "/volumes/" in s.lower() or is_network_filesystem(s):
            return True
    return False

class ProcessTransferWorker(QThread):
    progress = Signal(str, object, object)
    progress_detailed = Signal(str, float, float, int, int, float, float)
    finished = Signal(bool, str)
    conflict_detected = Signal(str, str)
    dir_conflict_detected = Signal(str, str)

    def __init__(
        self,
        sources: list[str],
        dest_dir: str,
        move: bool = False,
        options: CopyOptions | None = None,
        low_impact: bool = False,
        rename_to: str = "",
    ) -> None:
        super().__init__()
        self.process: subprocess.Popen | None = None
        self._stdin_closed = False
        self._stdin_lock = threading.Lock()
        # Terminates a child that ignores "cancel" (e.g. stuck in blocked I/O).
        # Set before validation: __del__ -> _cleanup_process reads it.
        self._cancel_watchdog: threading.Timer | None = None
        validate_rename_to(rename_to)
        self.sources = sources
        self.dest_dir = dest_dir
        self.move = move
        self.options = options or from_config()
        self.low_impact = low_impact
        self.rename_to = rename_to
        # Set by cancel(); honoured even before the child process exists.
        self._cancelled = False
        # The child expects "start" as its first command; cancel is sent only after it.
        self._start_sent = False
        # Set by pause(); re-sent right after "start" if it arrived earlier.
        self._paused = False

        self._last_emit_time = 0.0

    def __del__(self) -> None:
        """C2-1: Ensure the child subprocess is cleaned up on GC and QThread is safe.

        If the QThread is garbage-collected before run() finishes (e.g. when
        the caller drops the reference), the Popen child would otherwise become
        an orphan zombie. We attempt a graceful SIGTERM then SIGKILL, followed
        by safe QThread lifecycle cleanup to prevent QThread destroyed while running crashes.
        """
        if sys.is_finalizing():
            return
        self._cleanup_process()
        safe_qthread_cleanup(self, wait_ms=300)

    def _cleanup_process(self) -> None:
        """Terminate the child process and reap it, idempotently."""
        with self._stdin_lock:
            watchdog, self._cancel_watchdog = self._cancel_watchdog, None
        if watchdog is not None:
            watchdog.cancel()
        with self._stdin_lock:
            proc = self.process
            if proc is None:
                return
            self._stdin_closed = True
            if proc.stdin is not None:
                try:
                    proc.stdin.close()
                except OSError:  # best-effort teardown; the process/stream may already be gone
                    pass
        if proc.poll() is None:  # still running
            try:
                proc.terminate()
            except OSError:  # best-effort teardown; the process/stream may already be gone
                pass
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except OSError:  # best-effort teardown; the process/stream may already be gone
                    pass
                try:
                    proc.wait(timeout=2)
                except Exception as exc:
                    logger.debug("Worker wait after kill failed: %s", exc)  # worker may already have exited
        # Close remaining pipes to avoid ResourceWarning
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:  # best-effort teardown; the process/stream may already be gone
                    pass

    def run(self) -> None:
        is_python = os.path.basename(sys.executable).lower().startswith("python")
        if is_python:
            cmd = [sys.executable, "-m", "atbcmder.worker.process_main"]
        else:
            cmd = [sys.executable, "--worker"]

        env = dict(os.environ)
        # Ensure PYTHONPATH includes project src directory regardless of cwd
        src_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        existing_pythonpath = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pythonpath}" if existing_pythonpath else src_dir
        env["PYTHONIOENCODING"] = "utf-8"
        from atbcmder.core.i18n import current_language
        lang = current_language()
        if lang:
            env["ATBCMDER_LANG"] = lang

        if self._cancelled:
            self.finished.emit(False, "Cancelled")
            return

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=env,
            )
            with self._stdin_lock:
                self.process = proc
                self._stdin_closed = False
                self._start_sent = False
        except Exception as e:
            self.finished.emit(False, f"Failed to spawn transfer worker process: {e}")
            return

        try:
            # cancel() may have run while Popen was starting, when there was no
            # process to notify yet: stop before any file is touched.
            if self._cancelled:
                self.finished.emit(False, "Cancelled")
                return
            self._run_transfer()
        finally:
            # C2-1: Always clean up the child process when this thread exits,
            # regardless of success, error, or cancellation.
            self._cleanup_process()

    def _run_transfer(self) -> None:
        """Inner transfer loop — reads IPC events from the child process."""
        proc = self.process
        if proc is None:
            return
        # Drain stderr concurrently: if the child fills the stderr pipe while we
        # block on stdout, both sides would wait on each other forever.
        stderr_chunks: list[str] = []
        stderr_thread: threading.Thread | None = None
        if proc.stderr is not None:
            stderr_pipe = proc.stderr

            def _drain_stderr() -> None:
                try:
                    for chunk in iter(lambda: stderr_pipe.read(65536), ""):
                        stderr_chunks.append(chunk)
                        # Keep only the tail: it carries the actual error.
                        if len(stderr_chunks) > 4:
                            del stderr_chunks[0]
                except (OSError, ValueError):  # stderr closed: the poll loop sees the exit and reports it
                    pass

            stderr_thread = threading.Thread(target=_drain_stderr, name="transfer-stderr", daemon=True)
            stderr_thread.start()

        # Send the 'start' command to the worker process via stdin.
        start_msg = serialize_ipc_message(
            IPCMessageType.COMMAND,
            {
                "cmd": "start",
                "sources": self.sources,
                "dest": self.dest_dir,
                "move": self.move,
                "low_impact": self.low_impact,
                "options": self.options.to_dict() if self.options else None,
                "rename_to": self.rename_to,
            }
        )
        with self._stdin_lock:
            cur_proc = self.process
            if not self._stdin_closed and cur_proc is not None and cur_proc.stdin is not None:
                try:
                    cur_proc.stdin.write(start_msg)
                    cur_proc.stdin.flush()
                    self._start_sent = True
                except (OSError, ValueError):  # stdin closed: the poll loop sees the exit and reports it
                    pass
            if self._cancelled and self._start_sent:  # cancel() ran before "start" went out
                self._write_command_locked({"cmd": "cancel"})
            elif self._paused and self._start_sent:  # pause() ran before "start" went out
                self._write_command_locked({"cmd": "pause"})

        finished_emitted = False
        start_time = time.time()
        for line in self.process.stdout:
            try:
                _, payload = deserialize_ipc_message(line)
                evt = payload.get("evt")
                if evt == "progress":
                    now = time.time()
                    if now - self._last_emit_time >= 0.1:  # 100ms Rate Limit
                        self._last_emit_time = now
                        file_path = payload.get("file", "")
                        bytes_done = payload.get("bytes", 0)
                        total_bytes = payload.get("total_bytes", 0)

                        elapsed = now - start_time
                        if elapsed > 0.05 and bytes_done > 0:
                            speed = bytes_done / elapsed
                            remaining = max(0, total_bytes - bytes_done)
                            eta = remaining / speed if speed > 0 else 0.0
                        else:
                            speed = 0.0
                            eta = 0.0

                        files_done = int(payload.get("files_done", 1))
                        files_total = int(payload.get("files_total", 1))
                        self.progress.emit(file_path, bytes_done, total_bytes)
                        self.progress_detailed.emit(
                            file_path,
                            float(bytes_done),
                            float(total_bytes),
                            files_done,
                            files_total,
                            float(speed),
                            float(eta),
                        )
                elif evt == "conflict":
                    self.conflict_detected.emit(payload.get("src", ""), payload.get("dest", ""))
                elif evt == "dir_conflict":
                    self.dir_conflict_detected.emit(payload.get("src", ""), payload.get("dest", ""))
                elif evt == "finished":
                    finished_emitted = True
                    success = payload.get("success", False)
                    msg = payload.get("message", "")
                    self.finished.emit(success, msg)
                    break
            except Exception as e:
                finished_emitted = True
                self.finished.emit(False, str(e))
                break

        if not finished_emitted and self._cancelled:
            self.finished.emit(False, "Cancelled")
        elif not finished_emitted:
            err_msg = ""
            if stderr_thread is not None:
                stderr_thread.join(timeout=5)
                err_msg = "".join(stderr_chunks).strip()[-4000:]
            self.finished.emit(False, err_msg or "Transfer process terminated unexpectedly")

    def cancel(self) -> None:
        with self._stdin_lock:
            self._cancelled = True
            if self._start_sent:
                self._write_command_locked({"cmd": "cancel"})
            proc = self.process
            if proc is not None and proc.poll() is None and self._cancel_watchdog is None:
                # The child normally stops on "cancel"; if it is blocked in I/O it
                # never reads the command, so terminate it after a grace period.
                self._cancel_watchdog = threading.Timer(
                    CANCEL_GRACE_SECONDS, self._terminate_after_cancel, args=(proc,),
                )
                self._cancel_watchdog.daemon = True
                self._cancel_watchdog.start()

    @staticmethod
    def _terminate_after_cancel(proc: subprocess.Popen) -> None:
        """Watchdog: stop a cancelled child that did not exit on its own."""
        if proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except OSError:  # best-effort teardown; the process/stream may already be gone
                pass
        except OSError:  # best-effort teardown; the process/stream may already be gone
            pass

    def _write_command_locked(self, payload: dict) -> None:
        """Write one IPC command while ``self._stdin_lock`` is held."""
        proc = self.process
        if not self._stdin_closed and proc is not None and proc.stdin is not None and proc.poll() is None:
            try:
                proc.stdin.write(serialize_ipc_message(IPCMessageType.COMMAND, payload))
                proc.stdin.flush()
            except Exception as exc:
                logger.debug("IPC write to worker failed: %s", exc)  # worker pipe may be closed; the process is being torn down

    def _send_command(self, payload: dict) -> None:
        """Write one IPC command to the child process, if it is still running."""
        with self._stdin_lock:
            self._write_command_locked(payload)

    def pause(self) -> None:
        with self._stdin_lock:
            self._paused = True
            if self._start_sent:
                self._write_command_locked({"cmd": "pause"})

    def resume(self) -> None:
        with self._stdin_lock:
            self._paused = False
            if self._start_sent:
                self._write_command_locked({"cmd": "resume"})

    def resolve_conflict(self, resolution: str) -> None:
        self._send_command({"cmd": "resolve_conflict", "resolution": resolution})

    def resolve_dir_conflict(self, resolution: str) -> None:
        self._send_command({"cmd": "resolve_dir_conflict", "resolution": resolution})

class TransferDispatcher:
    """Dispatcher selecting between in-process QThread worker and subprocess ProcessTransferWorker."""

    @staticmethod
    def should_use_process(
        sources: list[str],
        dest_dir: str,
        total_size: int = 0,
        low_impact: bool = False,
    ) -> bool:
        return should_use_process_worker(sources, dest_dir, total_size, low_impact)

    @staticmethod
    def create_worker(
        sources: list[str],
        dest_dir: str,
        move: bool = False,
        options: CopyOptions | None = None,
        low_impact: bool = False,
        total_size: int = 0,
        rename_to: str = "",
    ) -> QThread:
        kwargs = {"rename_to": rename_to} if rename_to else {}
        if should_use_process_worker(sources, dest_dir, total_size, low_impact):
            return ProcessTransferWorker(sources, dest_dir, move=move, options=options, low_impact=low_impact, **kwargs)
        return CopyMoveWorker(sources, dest_dir, move=move, options=options, **kwargs)
