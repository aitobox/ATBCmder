"""Standalone Subprocess Entrypoint for File Transfer Operations."""
from __future__ import annotations

import logging
import sys
import os

logger = logging.getLogger(__name__)
from atbcmder.worker.ipc_protocol import deserialize_ipc_message, serialize_ipc_message, IPCMessageType
from atbcmder.worker.io_engine import ProcessIOEngine
from atbcmder.core.copy_options import CopyOptions, from_config
from atbcmder.core.i18n import safe_tr
from atbcmder.platform.macos_xattr import is_network_filesystem

import threading

def send_event(evt_type: str, **kwargs) -> None:
    payload = {"evt": evt_type, **kwargs}
    msg = serialize_ipc_message(IPCMessageType.EVENT, payload)
    sys.stdout.write(msg)
    sys.stdout.flush()

def main() -> None:
    # In macOS App Sandbox (TestFlight / App Store), restore persisted Security-Scoped Bookmarks
    # so the child process has access permission to sandboxed directories and Samba mounts.
    try:
        from atbcmder.platform.macos_sandbox import is_sandboxed, get_bookmark_manager
        if is_sandboxed():
            get_bookmark_manager().restore_all()
    except Exception as exc:
        logger.debug("Sandbox bookmark restore skipped in worker: %s", exc)

    # Ensure stdin and stdout use UTF-8
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")

    lang = os.environ.get("ATBCMDER_LANG", "").strip()
    if lang:
        try:
            from atbcmder.core.i18n import setup as setup_i18n
            setup_i18n(language=lang)
        except Exception as exc:
            logger.debug("Worker i18n setup skipped: %s", exc)

    # State shared between reader thread and main thread
    state = {"engine": None, "should_exit": False}

    def stdin_reader():
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                _, payload = deserialize_ipc_message(line)
                cmd = payload.get("cmd")
                if cmd == "start":
                    # This script is designed for single-shot execution currently,
                    # so we will just run the copy in a new thread or let the main thread do it.
                    # Wait, if we use a thread for reading stdin, we can do the copy in the main thread.
                    pass # Handled by main thread reading first line
                elif cmd == "cancel":
                    if state["engine"]:
                        state["engine"].cancelled = True
                    break
                elif cmd == "pause":
                    if state["engine"]:
                        state["engine"].paused = True
                elif cmd == "resume":
                    if state["engine"]:
                        state["engine"].paused = False
                elif cmd == "resolve_conflict":
                    if state["engine"]:
                        state["engine"].resolution = payload.get("resolution")
                elif cmd == "resolve_dir_conflict":
                    if state["engine"]:
                        state["engine"].dir_resolution = payload.get("resolution")

            except Exception as exc:
                logger.debug("Ignoring malformed worker IPC command: %s", exc)
        else:
            # stdin hit EOF: the GUI is gone (it never closes our stdin mid-transfer), so nobody
            # can answer a pending conflict prompt. Cancel instead of waiting forever.
            if state["engine"]:
                state["engine"].cancelled = True

    # Read the first command synchronously to get 'start' parameters
    first_line = sys.stdin.readline().strip()
    if not first_line:
        sys.exit(1)
        
    try:
        _, payload = deserialize_ipc_message(first_line)
        cmd = payload.get("cmd")
        if cmd == "start":
            sources = payload.get("sources", [])
            dest = payload.get("dest", "")
            move = payload.get("move", False)
            low_impact = payload.get("low_impact", False)
            rename_to = payload.get("rename_to", "") or ""
            if rename_to and (
                not isinstance(rename_to, str)
                or rename_to in (".", "..")
                or "/" in rename_to
                or "\\" in rename_to
                or "\0" in rename_to
            ):
                send_event("finished", success=False, message="rename_to must be a single filename")
                return
            is_remote = (
                is_network_filesystem(dest)
                or any(is_network_filesystem(s) for s in sources)
                or any("smb" in s.lower() for s in sources)
                or "smb" in dest.lower()
            )

            def on_progress(file_path, done, total):
                eng = state.get("engine")
                fdone = eng.files_copied if eng is not None else 1
                ftotal = max(eng.total_files, fdone, 1) if eng is not None else 1
                send_event(
                    "progress",
                    file=file_path,
                    bytes=done,
                    total_bytes=total,
                    files_done=fdone,
                    files_total=ftotal,
                )

            def on_conflict(src, dest):
                send_event("conflict", src=src, dest=dest)

            def on_dir_conflict(src, dest):
                send_event("dir_conflict", src=src, dest=dest)

            engine = ProcessIOEngine(
                on_progress=on_progress,
                on_conflict=on_conflict,
                on_dir_conflict=on_dir_conflict,
                low_impact=low_impact,
                is_remote=is_remote,
            )
            state["engine"] = engine

            
            # Start reader thread to listen for "cancel" commands
            reader_thread = threading.Thread(target=stdin_reader, daemon=True)
            reader_thread.start()

            total_files = 0
            total_bytes = 0
            for s in sources:
                fc, bc = engine.scan_stats(s)
                total_files += fc
                total_bytes += bc
            engine.total_files = total_files
            engine.total_bytes = total_bytes

            options_data = payload.get("options")
            if options_data and isinstance(options_data, dict):
                options = CopyOptions.from_dict(options_data)
            else:
                options = from_config()

            # Pre-check free space if enabled
            if options.check_free_space and engine.total_bytes > 0:
                is_same_fs_move = False
                if move and sources:
                    try:
                        src_stat = os.stat(sources[0])
                        dest_stat = os.stat(dest)
                        if src_stat.st_dev == dest_stat.st_dev:
                            is_same_fs_move = True
                    except OSError:
                        pass
                if not is_same_fs_move:
                    try:
                        check_target = dest if os.path.exists(dest) else os.path.dirname(dest)
                        if check_target and os.path.exists(check_target):
                            import shutil
                            disk = shutil.disk_usage(check_target)
                            if disk.free < engine.total_bytes:
                                send_event(
                                    "finished",
                                    success=False,
                                    message=safe_tr(
                                        "Insufficient space: need %d bytes, have %d bytes",
                                        engine.total_bytes,
                                        disk.free,
                                    ),
                                )
                                return
                    except OSError:
                        pass

            # Determine whether `dest` is a container directory or a literal
            # file path for the copy target.
            #
            # dest is a container when:
            #   - multiple sources are given  (always need a dir to hold them)
            #   - single source is a directory (copy dir into dest/)
            #   - dest already exists as a directory
            #
            # dest is a literal file path when:
            #   - single file source AND dest doesn't already exist as a dir
            #   (e.g.  cp input.dat /tmp/output.dat  →  output.dat is the file)
            has_rename = bool(rename_to and len(sources) == 1)
            single_src_is_dir = (
                len(sources) == 1
                and os.path.isdir(sources[0].rstrip(os.sep))
            )
            dest_is_container = (
                has_rename
                or len(sources) > 1
                or single_src_is_dir
                or os.path.isdir(dest)
            )

            if dest_is_container and not os.path.exists(dest):
                try:
                    os.makedirs(dest, exist_ok=True)
                except OSError:
                    pass  # copy_path will surface the error

            success_all = True
            for src in sources:
                if engine.cancelled:
                    break
                clean_src = src.rstrip(os.sep)
                src_name = os.path.basename(clean_src) or clean_src
                if has_rename:
                    dest_path = os.path.join(dest, rename_to)
                elif dest_is_container:
                    dest_path = os.path.join(dest, src_name)
                else:
                    # Single-file copy to a literal target path
                    dest_path = dest
                ok, msg = engine.copy_path(src, dest_path, options, is_move=move)
                if not ok:
                    success_all = False
                    send_event("finished", success=False, message=msg)
                    break


            if engine.cancelled:
                send_event("finished", success=False, message="Cancelled")
            elif success_all and engine.errors:
                send_event("finished", success=False, message="\n".join(engine.errors))
            elif success_all:
                send_event("finished", success=True, message="Completed successfully")
    except Exception as e:
        send_event("finished", success=False, message=str(e))
        sys.exit(1)

if __name__ == "__main__":
    main()
