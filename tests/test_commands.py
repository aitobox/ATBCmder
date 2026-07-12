from atbcmder.core.cmd_registry import CommandRegistry

def test_command_registry():
    reg = CommandRegistry()
    called = []
    reg.register("cm_Test", lambda x: called.append(x))
    reg.execute("cm_Test", "hello")
    assert called == ["hello"]
