import sys
import subprocess
import json
import time
from atbcmder.worker.ipc_protocol import serialize_ipc_message, IPCMessageType

def test_process_main_execution(tmp_path):
    src = tmp_path / "input.dat"
    dest = tmp_path / "output.dat"
    src.write_bytes(b"HELLO WORKER" * 5000)

    cmd = [sys.executable, "-m", "atbcmder.worker.process_main"]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={"PYTHONPATH": "src"}
    )

    start_cmd = serialize_ipc_message(
        IPCMessageType.COMMAND,
        {"cmd": "start", "sources": [str(src)], "dest": str(dest), "options": {}}
    )
    proc.stdin.write(start_cmd)
    proc.stdin.flush()

    events = []
    for line in proc.stdout:
        events.append(json.loads(line))
        if "finished" in line:
            break

    proc.terminate()
    assert dest.read_bytes() == b"HELLO WORKER" * 5000
    assert any(e["payload"].get("evt") == "finished" for e in events)
