"""Standalone Subprocess Entrypoint for File Transfer Operations."""
from __future__ import annotations

import sys
import json
import os
from atbcmder.worker.ipc_protocol import deserialize_ipc_message, serialize_ipc_message, IPCMessageType
from atbcmder.worker.io_engine import ProcessIOEngine
from atbcmder.core.copy_options import CopyOptions

def send_event(evt_type: str, **kwargs) -> None:
    payload = {"evt": evt_type, **kwargs}
    msg = serialize_ipc_message(IPCMessageType.EVENT, payload)
    sys.stdout.write(msg)
    sys.stdout.flush()

def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            _, payload = deserialize_ipc_message(line)
            cmd = payload.get("cmd")
            if cmd == "start":
                sources = payload.get("sources", [])
                dest = payload.get("dest", "")
                low_impact = payload.get("low_impact", False)
                is_remote = any(s.startswith("vfs://") or "smb" in s for s in sources) or dest.startswith("vfs://") or "smb" in dest

                def on_progress(file_path, done, total):
                    send_event("progress", file=file_path, bytes=done, total_bytes=total)

                engine = ProcessIOEngine(on_progress=on_progress, low_impact=low_impact, is_remote=is_remote)
                options = CopyOptions()

                success_all = True
                for src in sources:
                    dest_file = os.path.join(dest, os.path.basename(src)) if os.path.isdir(dest) else dest
                    ok, msg = engine.copy_file(src, dest_file, options)
                    if not ok:
                        success_all = False
                        send_event("finished", success=False, message=msg)
                        break

                if success_all:
                    send_event("finished", success=True, message="Completed successfully")
            elif cmd == "cancel":
                send_event("finished", success=False, message="Cancelled")
                sys.exit(0)
        except Exception as e:
            send_event("finished", success=False, message=str(e))
            sys.exit(1)

if __name__ == "__main__":
    main()
