"""
Tests for tutorial configuration schema and persistence.
"""
from pathlib import Path
import pytest
from atbcmder.core.config import Config


def test_tutorial_config_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", tmp_path / "atbcmder.xml")
    monkeypatch.setattr("atbcmder.core.config.resolve_config_directory", lambda: tmp_path)
    Config._instance = None

    cfg = Config()
    assert cfg.get("tutorial", "completed", default=False) is False
    assert cfg.get("tutorial", "welcome_shown", default=False) is False

    cfg.set("tutorial", "completed", True)
    cfg.set("tutorial", "welcome_shown", True)
    assert cfg.get("tutorial", "completed") is True
    assert cfg.get("tutorial", "welcome_shown") is True


def test_tutorial_config_inherent_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", tmp_path / "atbcmder.xml")
    monkeypatch.setattr("atbcmder.core.config.resolve_config_directory", lambda: tmp_path)
    Config._instance = None

    cfg = Config()
    # Inherent defaults from _DEFAULTS without passing default argument
    assert cfg.get("tutorial", "completed") is False
    assert cfg.get("tutorial", "welcome_shown") is False
    assert cfg.get("tutorial") == {"completed": False, "welcome_shown": False}


def test_tutorial_config_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "atbcmder.xml"
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_file)
    monkeypatch.setattr("atbcmder.core.config.resolve_config_directory", lambda: tmp_path)
    Config._instance = None

    cfg = Config()
    cfg.set("tutorial", "completed", True)
    cfg.set("tutorial", "welcome_shown", True)
    cfg.save()
    assert cfg_file.exists()

    Config._instance = None
    cfg2 = Config()
    assert cfg2.get("tutorial", "completed") is True
    assert cfg2.get("tutorial", "welcome_shown") is True


def test_tutorial_config_partial_xml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "atbcmder.xml"
    cfg_file.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<CONFIG>
  <tutorial>
    <completed Value="true"/>
  </tutorial>
</CONFIG>""",
        encoding="utf-8",
    )
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_file)
    monkeypatch.setattr("atbcmder.core.config.resolve_config_directory", lambda: tmp_path)
    Config._instance = None

    cfg = Config()
    assert cfg.get("tutorial", "completed") is True
    assert cfg.get("tutorial", "welcome_shown") is False
