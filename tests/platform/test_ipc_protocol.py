from atbcmder.worker.ipc_protocol import serialize_ipc_message, deserialize_ipc_message, IPCMessageType

def test_ipc_message_serialization():
    payload = {"cmd": "start", "sources": ["/tmp/a.txt"], "dest": "/tmp/b.txt"}
    line = serialize_ipc_message(IPCMessageType.COMMAND, payload)
    assert line.endswith("\n")
    
    msg_type, data = deserialize_ipc_message(line)
    assert msg_type == IPCMessageType.COMMAND
    assert data["cmd"] == "start"
    assert data["sources"] == ["/tmp/a.txt"]
