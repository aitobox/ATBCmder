"""Keep user-controlled names from forging additional operation log records."""

from pathlib import Path

from atbcmder.core.atbsys import audit


def test_uninstall_name_cannot_inject_log_record(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "operations.log"
    monkeypatch.setattr(audit, "get_operations_log_path", lambda: path)
    audit.log_uninstall_operation("Fixture\n[FORGED]", "org.fixture.app", "/fixture\tapp", 0, 0, False, False)
    lines = path.read_text().splitlines()
    assert len(lines) == 1
    assert "\\n[FORGED]" in lines[0]
    assert "\\tapp" in lines[0]
