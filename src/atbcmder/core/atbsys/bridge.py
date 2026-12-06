"""AtbSysBridge QProcess controller for atbsys subcommands.

Manages asynchronous execution, stream buffering, JSON parsing, and crash recovery
for system status streaming, disk analysis, cleanup, and app uninstallation.
All operations are non-blocking and fully integrated with the Qt event loop.
"""

from __future__ import annotations

from collections import deque
from dataclasses import replace
import json
import logging
import os
from pathlib import Path
import sys
from typing import Optional
import weakref

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QProcessEnvironment, QTimer, Signal

from atbcmder.core.atbsys.bridge_installer import AtbSysInstaller
from atbcmder.core.atbsys.recent import RecentEntry, RecentQuery, RecentSummary
from atbcmder.core.i18n import tr
from atbcmder.utils.path_utils import real_home
from atbcmder.utils.qt_utils import safe_disconnect
from atbcmder.core.atbsys.schemas import (
    AnalyzeTree,
    AppInfo,
    CleanCategory,
    CleanProgress,
    CleanResult,
    CleanScanResult,
    StatusSnapshot,
    UninstallPreview,
)

logger = logging.getLogger(__name__)


def is_auto_status_watch_allowed() -> bool:
    """Skip automatic background status watch spawning during pytest runs."""
    return "pytest" not in sys.modules and not os.environ.get("PYTEST_CURRENT_TEST")


class AtbSysBridge(QObject):
    """Asynchronous Qt controller for atbsys CLI binary."""

    # Real-time status update signal (emits StatusSnapshot)
    status_updated = Signal(object)

    # Disk analyze result signal (emits AnalyzeTree)
    analyze_ready = Signal(object)

    recent_items = Signal(list)
    recent_removed = Signal(list)
    recent_progress = Signal(object)
    recent_finished = Signal(object)
    recent_error = Signal(str)

    # Clean signals
    clean_scan_ready = Signal(object)  # CleanScanResult including kept paths and app identities
    clean_scan_completed = Signal(list)  # list[CleanCategory]
    clean_progress = Signal(int, int, object)  # done, total, freed_bytes (object avoids 32-bit int overflow)
    clean_result_ready = Signal(object)
    clean_completed = Signal(object)  # freed_bytes (object avoids 32-bit int overflow)

    # Uninstall signals
    uninstall_apps_loaded = Signal(list)  # list[AppInfo]
    uninstall_preview_ready = Signal(object)  # UninstallPreview
    uninstall_progress = Signal(str, int, int)  # app_name, done, total
    uninstall_result_ready = Signal(object)  # {"app_name": str, "freed_bytes": int, "success": bool, "errors": list[str]}
    uninstall_completed = Signal(str, object, bool)  # app_name, freed_bytes, success (object avoids 32-bit int overflow)

    # Scoped subsystem error & availability signals
    analyze_error = Signal(str)
    analyze_unavailable = Signal(str)
    clean_error = Signal(str)
    clean_unavailable = Signal(str)
    uninstall_error = Signal(str)
    uninstall_unavailable = Signal(str)
    status_error = Signal(str)
    status_unavailable = Signal(str)

    # Legacy shared error & availability signals (kept for backward compatibility)
    error_occurred = Signal(str)
    bridge_unavailable = Signal(str)
    bridge_built = Signal(str)  # binary_path

    _instance: AtbSysBridge | None = None

    @classmethod
    def instance(cls, binary_path: str | Path | None = None) -> AtbSysBridge:
        """Return global singleton AtbSysBridge instance."""
        if cls._instance is None:
            cls._instance = cls(binary_path=binary_path)
        return cls._instance

    def __init__(
        self,
        binary_path: str | Path | None = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._binary_path: Path | None = Path(binary_path).resolve() if binary_path else None

        # Status monitoring process state
        self._status_process: QProcess | None = None
        self._status_buffer: str = ""
        self._status_watch_requested: bool = False
        self._status_watch_consumers: set[str] = set()
        self._status_crash_retries: int = 0
        self._status_interval_sec: float = 1.0
        self._max_crash_retries: int = 3
        self._history: deque[StatusSnapshot] = deque(maxlen=120)

        # Disk analyze process state
        self._analyze_process: QProcess | None = None
        self._analyze_buffer: str = ""

        self._recent_process: QProcess | None = None
        self._recent_buffer = b""
        self._recent_summary: RecentSummary | None = None
        self._recent_exit: tuple[int, QProcess.ExitStatus] | None = None
        self._recent_cancel_requested = False
        self._recent_generation = 0
        self._recent_drain_scheduled = False
        self._recent_scanned = 0
        self._recent_files = 0
        self._recent_folders = 0
        self._recent_paths: dict[str, bool] = {}

        # Clean process state
        self._clean_process: QProcess | None = None
        self._clean_buffer: str = ""
        self._clean_is_scan: bool = False
        self._clean_plan_id: str = ""

        # Uninstall process state
        self._uninstall_process: QProcess | None = None
        self._uninstall_buffer: str = ""
        self._uninstall_action: str = ""  # "list", "preview", "execute"
        self._uninstall_target: str = ""

        # Background async build state
        self._build_process: QProcess | None = None

        app = QCoreApplication.instance()
        if app is not None:
            self_ref = weakref.ref(self)

            def _on_about_to_quit() -> None:
                obj = self_ref()
                if obj is not None:
                    try:
                        obj.shutdown(wait_ms=300)
                    except RuntimeError:
                        pass

            app.aboutToQuit.connect(_on_about_to_quit)

    def get_binary_path(self, auto_build: bool = False) -> Path | None:
        """Resolve atbsys executable path without blocking the UI thread."""
        if self._binary_path and self._binary_path.is_file() and os.access(self._binary_path, os.X_OK):
            return self._binary_path
        resolved = AtbSysInstaller.ensure_available(auto_build=auto_build)
        if resolved:
            self._binary_path = resolved
        return self._binary_path

    def build_bridge_async(self) -> bool:
        """Trigger asynchronous non-blocking compilation of atbsys.

        This method is intentionally disabled when running inside the Mac App
        Store sandbox.  Guideline 2.5.2 forbids apps from downloading or
        compiling executable code at runtime; in the MAS build the ``atbsys``
        binary is always pre-built and bundled inside the app.
        """
        from atbcmder.platform.macos_sandbox import is_sandboxed
        if is_sandboxed():
            logger.warning(
                "build_bridge_async() called inside Mac App Store sandbox — "
                "runtime compilation is not permitted (Guideline 2.5.2). "
                "Ensure atbsys is bundled in the app before submission."
            )
            return False

        if self._build_process is not None:
            logger.warning("ATBSys bridge build already in progress")
            return False

        proc = AtbSysInstaller.build_binary_async(self)
        if proc is None:
            msg = QCoreApplication.translate(
                "AtbSysBridge", "Cannot build atbsys: Go compiler or build files missing."
            )
            self.error_occurred.emit(msg)
            return False

        self._build_process = proc
        proc.finished.connect(self._on_build_finished)
        proc.errorOccurred.connect(self._on_build_error)
        proc.finished.connect(proc.deleteLater)
        return True

    def _on_build_error(self, error: QProcess.ProcessError) -> None:
        """Handle build process error."""
        proc = self._build_process
        self._build_process = None
        if proc is not None:
            proc.deleteLater()
        msg = QCoreApplication.translate(
            "AtbSysBridge", "atbsys build process error: %1"
        ).replace("%1", str(error))
        logger.error(msg)
        self.error_occurred.emit(msg)

    def _on_build_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        """Handle completion of asynchronous background build."""
        self._build_process = None
        if exit_code == 0:
            resolved = AtbSysInstaller.find_binary()
            if resolved:
                self._binary_path = resolved
                self.bridge_built.emit(str(resolved))
                return
        msg = QCoreApplication.translate("AtbSysBridge", "Background build of atbsys failed.")
        self.error_occurred.emit(msg)

    # -------------------------------------------------------------------------
    # Status Watcher (Streaming ndjson)
    # -------------------------------------------------------------------------

    def start_status_watch(self, interval_sec: float | None = None) -> bool:
        """Start long-running status stream via QProcess."""
        bin_path = self.get_binary_path()
        if not bin_path:
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys binary is unavailable or not found.")
            self.status_unavailable.emit(msg)
            self.bridge_unavailable.emit(msg)
            return False

        self._status_watch_requested = True
        if interval_sec is not None:
            self._status_interval_sec = max(0.1, float(interval_sec))
        self._status_crash_retries = 0
        return self._spawn_status_process()

    def acquire_status_watch(self, consumer: str, interval_sec: float | None = None) -> bool:
        """Register *consumer* as needing live status updates and ensure watching is active.

        If *consumer* is already registered (e.g. during a toolbar re-layout after
        a manual pause), this is a no-op so we neither respawn a healthy process
        nor override an explicit user pause.
        """
        already_registered = consumer in self._status_watch_consumers
        self._status_watch_consumers.add(consumer)
        if self.is_status_watching():
            if interval_sec is not None and max(0.1, float(interval_sec)) != self._status_interval_sec:
                return self.start_status_watch(interval_sec)
            return True
        if already_registered:
            return False
        started = self.start_status_watch(interval_sec)
        if not started:
            self._status_watch_consumers.discard(consumer)
        return started

    def release_status_watch(self, consumer: str, wait_ms: int = 0) -> None:
        """Unregister *consumer* and stop the status process when no consumers remain."""
        removed = consumer in self._status_watch_consumers
        self._status_watch_consumers.discard(consumer)
        if not self._status_watch_consumers and (removed or self.is_status_watching()):
            self.stop_status_watch(wait_ms=wait_ms)

    def stop_status_watch(self, wait_ms: int = 0) -> None:
        """Stop status watch process and disable crash recovery."""
        self._status_watch_requested = False
        if self._status_process is not None:
            proc = self._status_process
            self._status_process = None
            if wait_ms > 0:
                self._stop_process(proc, wait_ms=wait_ms)
            else:
                self._stop_process(proc)
        self._status_buffer = ""

    def is_status_watching(self) -> bool:
        """Return True if status watch is actively requested and running."""
        return self._status_watch_requested and self._status_process is not None

    def get_status_interval(self) -> int:
        """Return current status polling interval in seconds."""
        return int(round(self._status_interval_sec))

    def _spawn_status_process(self) -> bool:
        """Spawn the status streaming QProcess."""
        bin_path = self.get_binary_path()
        if not bin_path:
            return False

        if self._status_process is not None:
            proc = self._status_process
            self._status_process = None
            self._stop_process(proc)

        self._status_buffer = ""
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)

        args = ["status", "--interval", str(self._status_interval_sec), "--json"]
        proc.readyReadStandardOutput.connect(self._on_status_stdout)
        proc.readyReadStandardError.connect(self._on_status_stderr)
        proc.finished.connect(self._on_status_finished)
        proc.errorOccurred.connect(self._on_status_error)

        self._status_process = proc
        proc.start(str(bin_path), args)
        return True

    def _on_status_stdout(self) -> None:
        """Buffer and parse stdout lines from status stream."""
        if not self._status_process:
            return
        data = self._status_process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        self._status_buffer += data
        while "\n" in self._status_buffer:
            line, self._status_buffer = self._status_buffer.split("\n", 1)
            line = line.strip()
            if line:
                self._handle_status_line(line)

    def _on_status_stderr(self) -> None:
        """Capture stderr diagnostics from status stream."""
        if not self._status_process:
            return
        err = self._status_process.readAllStandardError().data().decode("utf-8", errors="replace").strip()
        if err:
            logger.warning("atbsys status stderr: %s", err)

    def _on_status_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        """Handle status process termination with automatic crash recovery up to 3 retries."""
        proc = self._status_process
        self._status_process = None
        if proc is not None:
            proc.deleteLater()

        if self._status_buffer.strip():
            self._handle_status_line(self._status_buffer.strip())
            self._status_buffer = ""

        if not self._status_watch_requested:
            # Stopped intentionally by stop_status_watch()
            return

        self._status_crash_retries += 1
        if self._status_crash_retries <= self._max_crash_retries:
            logger.warning(
                "atbsys status process exited (code %d, status %s). Auto-restart attempt %d/%d...",
                exit_code,
                exit_status,
                self._status_crash_retries,
                self._max_crash_retries,
            )
            spawned = self._spawn_status_process()
            if not spawned:
                self._status_watch_requested = False
                msg = QCoreApplication.translate(
                    "AtbSysBridge", "atbsys status restart failed; binary unavailable."
                )
                logger.error(msg)
                self.status_error.emit(msg)
                self.status_unavailable.emit(msg)
                self.error_occurred.emit(msg)
                self.bridge_unavailable.emit(msg)
        else:
            self._status_watch_requested = False
            msg = QCoreApplication.translate(
                "AtbSysBridge",
                "atbsys status monitor stopped after %1 crashes.",
            ).replace("%1", str(self._max_crash_retries))
            logger.error(msg)
            self.status_error.emit(msg)
            self.status_unavailable.emit(msg)
            self.error_occurred.emit(msg)
            self.bridge_unavailable.emit(msg)

    def _on_status_error(self, error: QProcess.ProcessError) -> None:
        """Handle status process spawn errors."""
        if error == QProcess.ProcessError.FailedToStart:
            proc = self._status_process
            self._status_process = None
            if proc is not None:
                proc.deleteLater()
            self._status_buffer = ""
            self._status_watch_requested = False
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys process failed to start.")
            logger.error(msg)
            self.status_error.emit(msg)
            self.status_unavailable.emit(msg)
            self.error_occurred.emit(msg)
            self.bridge_unavailable.emit(msg)

    def _handle_status_line(self, line: str) -> None:
        """Parse raw status JSON line into StatusSnapshot and emit signal."""
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            logger.debug("Non-JSON status output ignored: %s (%s)", line, exc)
            return

        if isinstance(payload, dict):
            # Reset retry count upon successfully receiving and parsing valid status line
            self._status_crash_retries = 0
            snapshot = StatusSnapshot.from_json(payload)
            self._history.append(snapshot)
            self.status_updated.emit(snapshot)

    def get_history(self) -> list[StatusSnapshot]:
        """Return a snapshot list of recent history (up to 120 samples)."""
        return list(self._history)

    def clear_history(self) -> None:
        """Clear all historical snapshots from the ring buffer."""
        self._history.clear()

    # -------------------------------------------------------------------------
    # Disk Analyzer (One-shot, cancel prior)
    # -------------------------------------------------------------------------

    def run_analyze(self, path: str | Path) -> bool:
        """Start disk analysis for target path. Cancels any active analyze process."""
        bin_path = self.get_binary_path()
        if not bin_path:
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys binary is unavailable or not found.")
            self.analyze_unavailable.emit(msg)
            self.bridge_unavailable.emit(msg)
            return False

        self.cancel_analyze()
        self._analyze_buffer = ""

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        args = ["analyze", str(path), "--json"]
        proc.readyReadStandardOutput.connect(self._on_analyze_stdout)
        proc.readyReadStandardError.connect(self._on_analyze_stderr)
        proc.finished.connect(self._on_analyze_finished)
        proc.errorOccurred.connect(self._on_analyze_error)

        self._analyze_process = proc
        proc.start(str(bin_path), args)
        return True

    def cancel_analyze(self, wait_ms: int = 0) -> None:
        """Cancel active disk analysis process if running."""
        if self._analyze_process is not None:
            proc = self._analyze_process
            self._analyze_process = None
            self._analyze_buffer = ""
            if wait_ms > 0:
                self._stop_process(proc, wait_ms=wait_ms)
            else:
                self._stop_process(proc)

    def _on_analyze_stdout(self) -> None:
        """Buffer stdout from disk analysis."""
        if not self._analyze_process:
            return
        data = self._analyze_process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        self._analyze_buffer += data

    def _on_analyze_stderr(self) -> None:
        """Capture analyze stderr."""
        if not self._analyze_process:
            return
        err = self._analyze_process.readAllStandardError().data().decode("utf-8", errors="replace").strip()
        if err:
            logger.warning("atbsys analyze stderr: %s", err)

    def _on_analyze_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        """Handle completion of disk analysis process."""
        proc = self._analyze_process
        self._analyze_process = None
        if proc is not None:
            proc.deleteLater()

        if (exit_code != 0 or exit_status == QProcess.ExitStatus.CrashExit) and not self._analyze_buffer.strip():
            msg = QCoreApplication.translate(
                "AtbSysBridge", "Disk analysis failed with exit code %1."
            ).replace("%1", str(exit_code))
            logger.error(msg)
            self.analyze_error.emit(msg)
            self.error_occurred.emit(msg)
            self._analyze_buffer = ""
            return

        raw_data = self._analyze_buffer.strip()
        self._analyze_buffer = ""
        if raw_data:
            self._handle_analyze_output(raw_data)

    def _on_analyze_error(self, error: QProcess.ProcessError) -> None:
        """Handle analyze process spawn errors."""
        if error == QProcess.ProcessError.FailedToStart:
            proc = self._analyze_process
            self._analyze_process = None
            if proc is not None:
                proc.deleteLater()
            self._analyze_buffer = ""
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys analyze failed to start.")
            logger.error(msg)
            self.analyze_error.emit(msg)
            self.error_occurred.emit(msg)

    def _handle_analyze_output(self, output: str) -> None:
        """Parse raw analyze JSON output and emit analyze_ready."""
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            msg = QCoreApplication.translate(
                "AtbSysBridge", "Failed to parse analyze JSON: %1"
            ).replace("%1", str(exc))
            logger.error(msg)
            self.analyze_error.emit(msg)
            self.error_occurred.emit(msg)
            return

        if isinstance(payload, dict):
            tree = AnalyzeTree.from_json(payload)
            self.analyze_ready.emit(tree)

    # -------------------------------------------------------------------------
    # Recent changes (independent, bounded NDJSON stream)
    # -------------------------------------------------------------------------

    def run_recent(self, query: RecentQuery) -> bool:
        """Start an independent scan without disturbing any other system tool."""
        if self._recent_process is not None:
            return False
        try:
            args = query.arguments()
        except ValueError:
            self.recent_error.emit("invalid_query")
            return False
        binary = self.get_binary_path()
        if not binary:
            self.recent_error.emit("unavailable")
            return False
        self._recent_generation += 1
        self._recent_buffer = b""
        self._recent_summary = None
        self._recent_exit = None
        self._recent_cancel_requested = False
        self._recent_drain_scheduled = False
        self._recent_scanned = self._recent_files = self._recent_folders = 0
        self._recent_paths.clear()
        proc = QProcess(self)
        self._recent_process = proc
        self_ref = weakref.ref(self)
        proc_ref = weakref.ref(proc)
        proc.readyReadStandardOutput.connect(
            lambda: (b := self_ref()) is not None and (p := proc_ref()) is not None and b._read_recent_stdout(p)
        )
        proc.readyReadStandardError.connect(
            lambda: (b := self_ref()) is not None and (p := proc_ref()) is not None and b._read_recent_stderr(p)
        )
        proc.finished.connect(
            lambda code, status: (
                (b := self_ref()) is not None
                and (p := proc_ref()) is not None
                and b._recent_process_finished(p, code, status)
            )
        )
        proc.errorOccurred.connect(
            lambda error: (
                (b := self_ref()) is not None
                and (p := proc_ref()) is not None
                and b._recent_process_error(p, error)
            )
        )
        proc.start(str(binary), args)
        return True

    def cancel_recent(self, discard: bool = False, wait_ms: int = 0) -> None:
        """Request a final partial stream, or detach immediately when closing."""
        proc = self._recent_process
        if proc is None:
            return
        self._recent_cancel_requested = True
        if discard:
            self._recent_process = None
            self._recent_generation += 1
            self._recent_buffer = b""
            self._recent_paths.clear()
            if wait_ms > 0:
                self._stop_process(proc, wait_ms=wait_ms)
            else:
                self._stop_process(proc)
            return
        proc.terminate()
        self_ref = weakref.ref(self)
        proc_ref = weakref.ref(proc)

        def kill_if_needed() -> None:
            bridge = self_ref()
            target = proc_ref()
            if bridge is not None and target is not None and bridge._recent_process is target:
                try:
                    if target.state() != QProcess.ProcessState.NotRunning:
                        target.kill()
                except (RuntimeError, ReferenceError):
                    pass

        QTimer.singleShot(1000, self, kill_if_needed)

    def _read_recent_stdout(self, proc: QProcess) -> None:
        if self._recent_process is proc:
            self._consume_recent_data(bytes(proc.readAllStandardOutput()))

    def _read_recent_stderr(self, proc: QProcess) -> None:
        if self._recent_process is proc:
            # Do not display untranslated OS errors or let stderr fill its pipe.
            proc.readAllStandardError()

    def _consume_recent_data(self, data: bytes) -> None:
        """Frame bytes before decoding so split UTF-8 characters remain intact."""
        self._recent_buffer += data
        if not self._recent_drain_scheduled:
            self._drain_recent_data(self._recent_generation)

    def _drain_recent_data(self, generation: int) -> None:
        if generation != self._recent_generation:
            return
        self._recent_drain_scheduled = False
        try:
            for _ in range(16):
                line, separator, rest = self._recent_buffer.partition(b"\n")
                if not separator:
                    break
                self._recent_buffer = rest
                if line.strip():
                    self._handle_recent_record(json.loads(line))
            if len(self._recent_buffer) > 16 * 1024 * 1024 and b"\n" not in self._recent_buffer:
                raise ValueError("oversized recent record")
        except (ValueError, TypeError, KeyError, UnicodeError):
            self._fail_recent("invalid_data")
            return
        if b"\n" in self._recent_buffer:
            if not self._recent_drain_scheduled:
                self._recent_drain_scheduled = True
                self_ref = weakref.ref(self)
                QTimer.singleShot(
                    0,
                    self,
                    lambda: (b := self_ref()) is not None and b._drain_recent_data(generation),
                )
        elif self._recent_exit is not None:
            self._finish_recent()

    def _handle_recent_record(self, payload: object) -> None:
        if not isinstance(payload, dict):
            raise ValueError("invalid recent record")
        kind = payload.get("type")
        if kind == "recent_items":
            rows = payload.get("items")
            if not isinstance(rows, list) or len(rows) > 128:
                raise ValueError("invalid recent batch")
            entries = [RecentEntry.from_json(row) for row in rows]
            for entry in entries:
                self._track_recent_path(entry.path, entry.is_dir)
            self.recent_items.emit(entries)
        elif kind == "recent_removed":
            paths = payload.get("paths")
            if (not isinstance(paths, list) or len(paths) > 128
                    or any(not isinstance(path, str) or not os.path.isabs(path) for path in paths)):
                raise ValueError("invalid recent removals")
            for path in paths:
                self._track_recent_path(path, None)
            self.recent_removed.emit(paths)
        elif kind == "recent_progress":
            scanned = payload.get("scanned", 0)
            path = payload.get("path", "")
            phase = payload.get("phase", "scan")
            if (type(scanned) is not int or scanned < 0 or not isinstance(path, str)
                    or phase not in ("scan", "spotlight")):
                raise ValueError("invalid recent progress")
            self._recent_scanned = scanned
            self.recent_progress.emit({"path": path, "scanned": scanned, "phase": phase})
        elif kind == "recent_finished":
            self._recent_summary = RecentSummary.from_json(payload.get("summary"))
        else:
            raise ValueError("unknown recent record")

    def _track_recent_path(self, path: str, is_dir: bool | None) -> None:
        """Count unique paths across provisional upserts and removals."""
        previous = self._recent_paths.pop(path, None)
        if previous is not None:
            self._recent_folders -= int(previous)
            self._recent_files -= int(not previous)
        if is_dir is not None:
            self._recent_paths[path] = is_dir
            self._recent_folders += int(is_dir)
            self._recent_files += int(not is_dir)

    def _recent_process_finished(self, proc: QProcess, code: int, status: QProcess.ExitStatus) -> None:
        if self._recent_process is not proc:
            return
        self._recent_exit = (code, status)
        self._read_recent_stdout(proc)

    def _recent_process_error(self, proc: QProcess, error: QProcess.ProcessError) -> None:
        if self._recent_process is proc and error == QProcess.ProcessError.FailedToStart:
            self._fail_recent("unavailable")

    def _fail_recent(self, message: str) -> None:
        self.cancel_recent(discard=True)
        self._recent_buffer = b""
        self._recent_exit = None
        self.recent_error.emit(message)

    def _finish_recent(self) -> None:
        summary = self._recent_summary
        if self._recent_buffer.strip() and not self._recent_cancel_requested:
            self._fail_recent("invalid_data")
            return
        if self._recent_cancel_requested:
            summary = replace(summary, cancelled=True, scan_status="partial") if summary else RecentSummary(
                scanned=self._recent_scanned, files=self._recent_files, folders=self._recent_folders,
                cancelled=True, scan_status="partial",
            )
        if summary is None:
            self._fail_recent("incomplete")
            return
        code, status = self._recent_exit or (0, QProcess.ExitStatus.NormalExit)
        if (code != 0 or status == QProcess.ExitStatus.CrashExit) and summary.scan_status == "complete":
            summary = replace(summary, scan_status="partial", error_code="read_error")
        proc = self._recent_process
        self._recent_process = None
        self._recent_exit = None
        self._recent_buffer = b""
        self._recent_generation += 1
        self._recent_paths.clear()
        if proc is not None:
            self._stop_process(proc)
        self.recent_finished.emit(summary)

    # -------------------------------------------------------------------------
    # System Clean (Dry-run Scan & Execution)
    # -------------------------------------------------------------------------

    @staticmethod
    def _get_running_apps_token_string() -> str:
        """Return comma-separated bundle IDs and names of running applications via NSWorkspace."""
        env_val = os.environ.get("ATBSYS_RUNNING_APPS")
        if env_val:
            return env_val
        try:
            from AppKit import NSWorkspace  # type: ignore[import-untyped]

            ws = NSWorkspace.sharedWorkspace()
            apps = ws.runningApplications()
            tokens: set[str] = set()
            for a in apps:
                bid = a.bundleIdentifier()
                if bid:
                    tokens.add(str(bid))
                name = a.localizedName()
                if name:
                    tokens.add(str(name))
            return ",".join(sorted(tokens))
        except Exception as exc:
            logger.debug("Cannot query NSWorkspace runningApplications: %s", exc)
            return ""

    @staticmethod
    def _configure_plan_storage(proc: QProcess, home_dir: str | None) -> None:
        """Keep sandbox plan writes in the container, target checks in real HOME, and pass running apps."""
        from atbcmder.platform.macos_sandbox import is_sandboxed

        plan_home = str(Path.home()) if is_sandboxed() else (home_dir or real_home())
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("ATBSYS_PLAN_HOME", plan_home)
        running_apps = AtbSysBridge._get_running_apps_token_string()
        if running_apps:
            environment.insert("ATBSYS_RUNNING_APPS", running_apps)
        proc.setProcessEnvironment(environment)

    def run_clean_scan(self, home_dir: Optional[str] = None) -> bool:
        """Run dry-run scan of cleanable system files."""
        bin_path = self.get_binary_path()
        if not bin_path:
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys binary is unavailable or not found.")
            self.clean_unavailable.emit(msg)
            self.bridge_unavailable.emit(msg)
            return False

        if self._clean_process is not None:
            logger.warning("Clean operation already in progress")
            return False

        self._clean_is_scan = True
        self._clean_plan_id = ""
        self._clean_buffer = ""
        proc = QProcess(self)
        self._configure_plan_storage(proc, home_dir)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        args = ["clean", "--dry-run", "--json"]
        target_home = home_dir if home_dir is not None else real_home()
        if target_home:
            args.extend(["--home", target_home])

        proc.readyReadStandardOutput.connect(self._on_clean_stdout)
        proc.readyReadStandardError.connect(self._on_clean_stderr)
        proc.finished.connect(self._on_clean_finished)
        proc.errorOccurred.connect(self._on_clean_error)

        self._clean_process = proc
        proc.start(str(bin_path), args)
        return True

    def run_clean_execute(self, paths: list[str], home_dir: Optional[str] = None) -> bool:
        """Execute cleanup on selected paths."""
        bin_path = self.get_binary_path()
        if not bin_path:
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys binary is unavailable or not found.")
            self.clean_unavailable.emit(msg)
            self.bridge_unavailable.emit(msg)
            return False

        if self._clean_process is not None:
            logger.warning("Clean operation already in progress")
            return False

        if not self._clean_plan_id:
            msg = tr("Scan again before continuing.")
            self.clean_error.emit(msg)
            self.error_occurred.emit(msg)
            return False

        self._clean_is_scan = False
        self._clean_buffer = ""
        proc = QProcess(self)
        self._configure_plan_storage(proc, home_dir)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        args = ["clean", "--execute", "--json"]
        target_home = home_dir if home_dir is not None else real_home()
        if target_home:
            args.extend(["--home", target_home])
        if self._clean_plan_id:
            args.extend(["--plan-id", self._clean_plan_id])
        args.extend(paths)

        proc.readyReadStandardOutput.connect(self._on_clean_stdout)
        proc.readyReadStandardError.connect(self._on_clean_stderr)
        proc.finished.connect(self._on_clean_finished)
        proc.errorOccurred.connect(self._on_clean_error)

        self._clean_process = proc
        proc.start(str(bin_path), args)
        return True

    def cancel_clean(self, wait_ms: int = 0) -> None:
        """Cancel active clean process."""
        if self._clean_process is not None:
            proc = self._clean_process
            self._clean_process = None
            self._clean_buffer = ""
            if wait_ms > 0:
                self._stop_process(proc, wait_ms=wait_ms)
            else:
                self._stop_process(proc)

    def _on_clean_stdout(self) -> None:
        """Process stdout from clean operations."""
        if not self._clean_process:
            return
        data = self._clean_process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        if self._clean_is_scan:
            self._clean_buffer += data
        else:
            self._clean_buffer += data
            while "\n" in self._clean_buffer:
                line, self._clean_buffer = self._clean_buffer.split("\n", 1)
                line = line.strip()
                if line:
                    self._handle_clean_progress_line(line)

    def _on_clean_stderr(self) -> None:
        """Capture clean stderr."""
        if not self._clean_process:
            return
        err = self._clean_process.readAllStandardError().data().decode("utf-8", errors="replace").strip()
        if err:
            logger.warning("atbsys clean stderr: %s", err)

    def _on_clean_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        """Handle completion of clean scan or execution."""
        proc = self._clean_process
        self._clean_process = None
        if proc is not None:
            proc.deleteLater()

        if exit_code != 0 or exit_status == QProcess.ExitStatus.CrashExit:
            msg = QCoreApplication.translate(
                "AtbSysBridge", "Clean operation failed with code %1."
            ).replace("%1", str(exit_code))
            logger.error(msg)
            self.clean_error.emit(msg)
            self.error_occurred.emit(msg)
            self._clean_buffer = ""
            return

        buffer = self._clean_buffer.strip()
        is_scan = self._clean_is_scan
        self._clean_buffer = ""

        if is_scan and buffer:
            self._handle_clean_scan_output(buffer)
        elif not is_scan and buffer:
            self._handle_clean_progress_line(buffer)

    def _on_clean_error(self, error: QProcess.ProcessError) -> None:
        """Handle clean process start errors."""
        if error == QProcess.ProcessError.FailedToStart:
            proc = self._clean_process
            self._clean_process = None
            if proc is not None:
                proc.deleteLater()
            self._clean_buffer = ""
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys clean failed to start.")
            logger.error(msg)
            self.clean_error.emit(msg)
            self.error_occurred.emit(msg)

    def _handle_clean_scan_output(self, output: str) -> None:
        """Parse clean dry-run output and emit clean_scan_completed."""
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            msg = QCoreApplication.translate(
                "AtbSysBridge", "Failed to parse clean scan output: %1"
            ).replace("%1", str(exc))
            logger.error(msg)
            self.clean_error.emit(msg)
            self.error_occurred.emit(msg)
            return

        categories: list[CleanCategory] = []
        if isinstance(payload, list):
            categories = [CleanCategory.from_json(item) for item in payload]
        elif isinstance(payload, dict):
            if "categories" in payload:
                scan = CleanScanResult.from_json(payload)
                self._clean_plan_id = scan.plan_id
                categories = scan.categories
            else:
                categories = [CleanCategory.from_json(payload)]
        # Signal(list) may copy the list through QVariant conversion. Emit the
        # compatibility projection first so it cannot replace the full result.
        self.clean_scan_completed.emit(categories)
        if isinstance(payload, dict) and "categories" in payload:
            self.clean_scan_ready.emit(scan)

    def _handle_clean_progress_line(self, line: str) -> None:
        """Parse streaming clean execution line."""
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            return

        if not isinstance(payload, dict):
            return

        msg_type = payload.get("type")
        if msg_type == "clean_progress":
            prog = CleanProgress.from_json(payload)
            self.clean_progress.emit(prog.done, prog.total, prog.freed_bytes)
        elif msg_type == "clean_done":
            res = CleanResult.from_json(payload)
            if res.errors or res.status != "complete":
                msg = (
                    tr("Cleanup was incomplete: %1").replace("%1", "\n".join(res.errors))
                    if res.errors else tr("Cleanup was incomplete. Scan again before retrying.")
                )
                self.clean_error.emit(msg)
                self.error_occurred.emit(msg)
            else:
                self.clean_completed.emit(res.freed_bytes)
            self._clean_plan_id = ""
            self.clean_result_ready.emit(res)

    # -------------------------------------------------------------------------
    # Application Uninstall (List, Preview & Execution)
    # -------------------------------------------------------------------------

    def run_uninstall_list(self, home_dir: Optional[str] = None) -> bool:
        """Load list of installed applications."""
        bin_path = self.get_binary_path()
        if not bin_path:
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys binary is unavailable or not found.")
            self.uninstall_unavailable.emit(msg)
            self.bridge_unavailable.emit(msg)
            return False

        if self._uninstall_process is not None:
            logger.warning("Uninstall operation already in progress")
            return False

        self._uninstall_action = "list"
        self._uninstall_target = ""
        self._uninstall_buffer = ""
        proc = QProcess(self)
        self._configure_plan_storage(proc, home_dir)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        args = ["uninstall", "--list", "--json"]
        target_home = home_dir if home_dir is not None else real_home()
        if target_home:
            args.extend(["--home", target_home])

        proc.readyReadStandardOutput.connect(self._on_uninstall_stdout)
        proc.readyReadStandardError.connect(self._on_uninstall_stderr)
        proc.finished.connect(self._on_uninstall_finished)
        proc.errorOccurred.connect(self._on_uninstall_error)

        self._uninstall_process = proc
        proc.start(str(bin_path), args)
        return True

    def run_uninstall_preview(self, app_name_or_bundle: str, home_dir: Optional[str] = None) -> bool:
        """Dry-run preview of app uninstallation and associated remnant paths."""
        bin_path = self.get_binary_path()
        if not bin_path:
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys binary is unavailable or not found.")
            self.uninstall_unavailable.emit(msg)
            self.bridge_unavailable.emit(msg)
            return False

        if self._uninstall_process is not None:
            logger.warning("Uninstall operation already in progress")
            return False

        self._uninstall_action = "preview"
        self._uninstall_target = app_name_or_bundle
        self._uninstall_buffer = ""
        proc = QProcess(self)
        self._configure_plan_storage(proc, home_dir)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        args = ["uninstall", "--dry-run", app_name_or_bundle, "--json"]
        target_home = home_dir if home_dir is not None else real_home()
        if target_home:
            args.extend(["--home", target_home])

        proc.readyReadStandardOutput.connect(self._on_uninstall_stdout)
        proc.readyReadStandardError.connect(self._on_uninstall_stderr)
        proc.finished.connect(self._on_uninstall_finished)
        proc.errorOccurred.connect(self._on_uninstall_error)

        self._uninstall_process = proc
        proc.start(str(bin_path), args)
        return True

    def run_uninstall_execute(self, app_name_or_bundle: str, remnants_only: bool = False, home_dir: Optional[str] = None, preview: UninstallPreview | None = None) -> bool:
        """Execute uninstallation of app and remnants."""
        bin_path = self.get_binary_path()
        if not bin_path:
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys binary is unavailable or not found.")
            self.uninstall_unavailable.emit(msg)
            self.bridge_unavailable.emit(msg)
            return False

        if self._uninstall_process is not None:
            logger.warning("Uninstall operation already in progress")
            return False

        if preview is None or not preview.plan_id:
            msg = tr("Scan again before continuing.")
            self.uninstall_error.emit(msg)
            self.error_occurred.emit(msg)
            return False

        self._uninstall_action = "execute"
        self._uninstall_target = app_name_or_bundle
        self._uninstall_buffer = ""
        proc = QProcess(self)
        self._configure_plan_storage(proc, home_dir)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        args = ["uninstall", "--execute", app_name_or_bundle, "--json"]
        if preview is not None and preview.plan_id:
            args.append("--plan-stdin")
        if remnants_only:
            args.append("--remnants-only")
        target_home = home_dir if home_dir is not None else real_home()
        if target_home:
            args.extend(["--home", target_home])

        proc.readyReadStandardOutput.connect(self._on_uninstall_stdout)
        proc.readyReadStandardError.connect(self._on_uninstall_stderr)
        proc.finished.connect(self._on_uninstall_finished)
        proc.errorOccurred.connect(self._on_uninstall_error)

        self._uninstall_process = proc
        proc.start(str(bin_path), args)
        if preview is not None and preview.plan_id:
            plan_data = (json.dumps(preview.to_dict(), ensure_ascii=False) + "\n").encode("utf-8")
            proc.write(plan_data)
            proc.closeWriteChannel()
        return True

    def cancel_uninstall(self, wait_ms: int = 0) -> None:
        """Cancel active uninstall process."""
        if self._uninstall_process is not None:
            proc = self._uninstall_process
            self._uninstall_process = None
            self._uninstall_buffer = ""
            if wait_ms > 0:
                self._stop_process(proc, wait_ms=wait_ms)
            else:
                self._stop_process(proc)

    def _on_uninstall_stdout(self) -> None:
        """Process stdout from uninstall operations."""
        if not self._uninstall_process:
            return
        data = self._uninstall_process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        if self._uninstall_action == "execute":
            self._uninstall_buffer += data
            while "\n" in self._uninstall_buffer:
                line, self._uninstall_buffer = self._uninstall_buffer.split("\n", 1)
                line = line.strip()
                if line:
                    self._handle_uninstall_progress_line(line)
        else:
            self._uninstall_buffer += data

    def _on_uninstall_stderr(self) -> None:
        """Capture uninstall stderr."""
        if not self._uninstall_process:
            return
        err = self._uninstall_process.readAllStandardError().data().decode("utf-8", errors="replace").strip()
        if err:
            logger.warning("atbsys uninstall stderr: %s", err)

    def _on_uninstall_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        """Handle completion of uninstall action."""
        proc = self._uninstall_process
        self._uninstall_process = None
        if proc is not None:
            proc.deleteLater()

        if exit_code != 0 or exit_status == QProcess.ExitStatus.CrashExit:
            msg = QCoreApplication.translate(
                "AtbSysBridge", "Uninstall operation failed with exit code %1."
            ).replace("%1", str(exit_code))
            logger.error(msg)
            self.uninstall_error.emit(msg)
            self.error_occurred.emit(msg)
            self._uninstall_buffer = ""
            return

        buffer = self._uninstall_buffer.strip()
        action = self._uninstall_action
        self._uninstall_buffer = ""

        if action == "list" and buffer:
            self._handle_uninstall_list_output(buffer)
        elif action == "preview" and buffer:
            self._handle_uninstall_preview_output(buffer)
        elif action == "execute" and buffer:
            self._handle_uninstall_progress_line(buffer)

    def _on_uninstall_error(self, error: QProcess.ProcessError) -> None:
        """Handle uninstall process spawn errors."""
        if error == QProcess.ProcessError.FailedToStart:
            proc = self._uninstall_process
            self._uninstall_process = None
            if proc is not None:
                proc.deleteLater()
            self._uninstall_buffer = ""
            msg = QCoreApplication.translate("AtbSysBridge", "atbsys uninstall failed to start.")
            logger.error(msg)
            self.uninstall_error.emit(msg)
            self.error_occurred.emit(msg)

    def _handle_uninstall_list_output(self, output: str) -> None:
        """Parse app list output and emit uninstall_apps_loaded."""
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            msg = QCoreApplication.translate(
                "AtbSysBridge", "Failed to parse app list JSON: %1"
            ).replace("%1", str(exc))
            logger.error(msg)
            self.uninstall_error.emit(msg)
            self.error_occurred.emit(msg)
            return

        apps: list[AppInfo] = []
        if isinstance(payload, list):
            apps = [AppInfo.from_json(item) for item in payload]
        elif isinstance(payload, dict):
            raw_apps = payload.get("apps")
            if isinstance(raw_apps, list):
                apps = [AppInfo.from_json(item) for item in raw_apps]
            else:
                apps = [AppInfo.from_json(payload)]
        self.uninstall_apps_loaded.emit(apps)

    def _handle_uninstall_preview_output(self, output: str) -> None:
        """Parse uninstall dry-run preview and emit uninstall_preview_ready."""
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            msg = QCoreApplication.translate(
                "AtbSysBridge", "Failed to parse uninstall preview: %1"
            ).replace("%1", str(exc))
            logger.error(msg)
            self.uninstall_error.emit(msg)
            self.error_occurred.emit(msg)
            return

        if isinstance(payload, dict):
            preview = UninstallPreview.from_json(payload)
            self.uninstall_preview_ready.emit(preview)

    def _handle_uninstall_progress_line(self, line: str) -> None:
        """Parse streaming uninstall execution progress or completion."""
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            return

        if not isinstance(payload, dict):
            return

        msg_type = payload.get("type")
        if msg_type == "uninstall_progress":
            app_name = str(payload.get("app_name", self._uninstall_target))
            done = int(payload.get("done", 0))
            total = int(payload.get("total", 0))
            self.uninstall_progress.emit(app_name, done, total)
        elif msg_type in ("uninstall_done", "uninstall_completed"):
            app_name = str(payload.get("app_name", self._uninstall_target))
            freed_bytes = int(payload.get("freed_bytes", 0))
            success = bool(payload.get("success", False))
            raw_errors = payload.get("errors") or []
            errors = (
                [str(error) for error in raw_errors]
                if isinstance(raw_errors, (list, tuple))
                else [str(raw_errors)]
            )
            self.uninstall_result_ready.emit(
                {
                    "app_name": app_name,
                    "freed_bytes": freed_bytes,
                    "success": success,
                    "errors": errors,
                }
            )
            self.uninstall_completed.emit(app_name, freed_bytes, success)

    # -------------------------------------------------------------------------
    # Lifecycle & Cleanup
    # -------------------------------------------------------------------------

    def stop_all(self, wait_ms: int = 0) -> None:
        """Stop all running processes (status, analyze, clean, uninstall, build)."""
        self._status_watch_consumers.clear()
        if wait_ms > 0:
            self.stop_status_watch(wait_ms=wait_ms)
            self.cancel_analyze(wait_ms=wait_ms)
            self.cancel_recent(discard=True, wait_ms=wait_ms)
            self.cancel_clean(wait_ms=wait_ms)
            self.cancel_uninstall(wait_ms=wait_ms)
        else:
            self.stop_status_watch()
            self.cancel_analyze()
            self.cancel_recent(discard=True)
            self.cancel_clean()
            self.cancel_uninstall()
        if self._build_process is not None:
            proc = self._build_process
            self._build_process = None
            if wait_ms > 0:
                self._stop_process(proc, wait_ms=wait_ms)
            else:
                self._stop_process(proc)

    def shutdown(self, wait_ms: int = 300) -> None:
        """Stop all running processes, waiting up to *wait_ms* for clean exit."""
        self.stop_all(wait_ms=wait_ms)

    def _stop_process(self, proc: QProcess | None, timeout_ms: int = 1000, wait_ms: int = 0) -> None:
        """Safely terminate a QProcess, non-blocking at runtime or bounded-wait on shutdown."""
        if proc is None:
            return

        for sig in (
            proc.readyReadStandardOutput,
            proc.readyReadStandardError,
            proc.finished,
            proc.errorOccurred,
        ):
            safe_disconnect(sig)

        if proc.state() == QProcess.ProcessState.NotRunning:
            proc.deleteLater()
            return

        if wait_ms > 0:
            proc.terminate()
            if not proc.waitForFinished(wait_ms):
                proc.kill()
                proc.waitForFinished(100)
            proc.deleteLater()
            return

        proc_ref = weakref.ref(proc)

        def _kill_if_running() -> None:
            target = proc_ref()
            if target is None:
                return
            try:
                if target.state() != QProcess.ProcessState.NotRunning:
                    target.kill()
            except (RuntimeError, ReferenceError):
                pass

        proc.finished.connect(proc.deleteLater)
        proc.terminate()
        QTimer.singleShot(timeout_ms, _kill_if_running)


# Backward compatibility alias
MoleBridge = AtbSysBridge
