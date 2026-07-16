"""
Tests for main.py language resolution helper.

Importing ``atbcmder.main`` triggers QApplication construction only inside
``main()``, not at import time, so the helper ``_resolve_language`` is
testable headlessly.
"""
from __future__ import annotations

from atbcmder.main import _initialize_configuration, _resolve_language


class _StubConfig:
    def __init__(self, value):
        self._value = value

    def get(self, *keys, default=None):
        assert keys == ("language", "po_file")
        return self._value if self._value is not None else default


def test_resolve_language_none_for_unset():
    cfg = _StubConfig(None)
    assert _resolve_language(cfg) is None


def test_resolve_language_none_for_empty():
    cfg = _StubConfig("")
    assert _resolve_language(cfg) is None


def test_resolve_language_none_for_auto():
    cfg = _StubConfig("auto")
    assert _resolve_language(cfg) is None


def test_resolve_language_returns_real_code():
    cfg = _StubConfig("zh_CN")
    assert _resolve_language(cfg) == "zh_CN"


def test_initialize_configuration_uses_shared_macos_path(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module
    from atbcmder.core.operation_log import actual_log_path

    config_dir = tmp_path / "Library" / "Preferences" / "atbcmder"
    monkeypatch.setattr(config_module, "_CONFIG_DIR", config_dir)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", config_dir / "atbcmder.xml")
    monkeypatch.setenv("ATMCMDER_CONFIG_PATH", str(config_dir))
    config_module.Config._instance = None

    cfg = _initialize_configuration()

    assert config_dir.is_dir()
    assert config_module.config_file_path() == config_dir / "atbcmder.xml"
    assert config_module.config_file_path().is_file()
    assert cfg.get("log", "enabled") is True
    assert actual_log_path(config=cfg) == config_dir / "atbcmder.log"
    config_module.Config._instance = None
