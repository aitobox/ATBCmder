from datetime import datetime, timezone
import xml.etree.ElementTree as ET

from atbcmder.core.semantic_history import HISTORY_FILENAME, SemanticCommandHistory


def test_history_persists_recent_commands_and_trims_to_limit(tmp_path) -> None:
    path = tmp_path / HISTORY_FILENAME
    history = SemanticCommandHistory(path)

    assert history.record(
        "select files larger than 1MB",
        2,
        executed_at=datetime(2026, 7, 16, 10, 0, tzinfo=timezone.utc),
    )
    assert history.record(
        "show images",
        2,
        executed_at=datetime(2026, 7, 16, 10, 1, tzinfo=timezone.utc),
    )
    assert history.record(
        "select audio files",
        2,
        executed_at=datetime(2026, 7, 16, 10, 2, tzinfo=timezone.utc),
    )

    assert [entry.command for entry in history.entries()] == [
        "select audio files",
        "show images",
    ]
    root = ET.parse(path).getroot()
    assert root.tag == "SemanticCommandHistory"
    assert [node.get("Text") for node in root.findall("Command")] == [
        "select audio files",
        "show images",
    ]


def test_history_uses_active_config_directory(tmp_path, monkeypatch) -> None:
    import atbcmder.core.config as config_module

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    history = SemanticCommandHistory()

    assert history.path == tmp_path / HISTORY_FILENAME


def test_invalid_history_file_is_ignored_and_replaced(tmp_path) -> None:
    path = tmp_path / HISTORY_FILENAME
    path.write_text("<SemanticCommandHistory>", encoding="utf-8")
    history = SemanticCommandHistory(path)

    assert history.entries() == []
    assert history.record("show images", 100)
    assert [entry.command for entry in history.entries()] == ["show images"]
