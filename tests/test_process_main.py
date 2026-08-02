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


def test_process_main_directory_copy(tmp_path):
    src_dir = tmp_path / "mydir"
    src_dir.mkdir()
    (src_dir / "file.txt").write_text("DIR FILE CONTENT")

    dest_dir = tmp_path / "dest_folder"
    dest_dir.mkdir()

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
        {"cmd": "start", "sources": [str(src_dir)], "dest": str(dest_dir), "options": {}}
    )
    proc.stdin.write(start_cmd)
    proc.stdin.flush()

    events = []
    for line in proc.stdout:
        events.append(json.loads(line))
        if "finished" in line:
            break

    proc.terminate()
    assert (dest_dir / "mydir" / "file.txt").read_text() == "DIR FILE CONTENT"
    finished_event = [e for e in events if e["payload"].get("evt") == "finished"][0]
    assert finished_event["payload"].get("success") is True


def test_process_main_move_execution(tmp_path):
    src_dir = tmp_path / "move_src_dir"
    src_dir.mkdir()
    src_file = src_dir / "move_file.txt"
    src_file.write_text("TO BE MOVED")

    dest_dir = tmp_path / "move_dest_dir"
    dest_dir.mkdir()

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
        {"cmd": "start", "sources": [str(src_dir)], "dest": str(dest_dir), "move": True, "options": {}}
    )
    proc.stdin.write(start_cmd)
    proc.stdin.flush()

    events = []
    for line in proc.stdout:
        events.append(json.loads(line))
        if "finished" in line:
            break

    proc.terminate()
    # Destination file must exist
    assert (dest_dir / "move_src_dir" / "move_file.txt").read_text() == "TO BE MOVED"
    # Source file AND directory must be deleted after move!
    assert not src_file.exists()
    assert not src_dir.exists()
    finished_event = [e for e in events if e["payload"].get("evt") == "finished"][0]
    assert finished_event["payload"].get("success") is True


