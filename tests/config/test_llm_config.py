"""Tests for LlmConfig singleton and default_llm.xml resource."""
import pytest
from pathlib import Path
from atbcmder.core.llm_config import LlmConfig, DEFAULT_LLM_CONFIG


def test_llm_config_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.llm_config.config_directory", lambda: tmp_path)
    LlmConfig._reset_instance()
    cfg = LlmConfig()
    
    assert cfg.get("ai_enabled") is True
    assert cfg.get("provider") == "gemini"
    assert cfg.get("gemini_model") == "gemini-3.1-flash-lite"
    assert cfg.get("ai_timeout_seconds") == 20
    assert cfg.get("openai_model") == "gpt-4.1-mini"
    assert cfg.get("deepseek_model") == "deepseek-chat"


def test_llm_config_singleton(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.llm_config.config_directory", lambda: tmp_path)
    LlmConfig._reset_instance()
    cfg1 = LlmConfig()
    cfg2 = LlmConfig()
    assert cfg1 is cfg2

    LlmConfig._reset_instance()
    cfg3 = LlmConfig()
    assert cfg3 is not cfg1


def test_llm_config_get_set(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.llm_config.config_directory", lambda: tmp_path)
    LlmConfig._reset_instance()
    cfg = LlmConfig()

    # Direct get/set
    cfg.set("provider", "openai")
    assert cfg.get("provider") == "openai"

    # Compatibility with "llm" prefix in get/set
    assert cfg.get("llm", "provider") == "openai"
    cfg.set("llm", "provider", "deepseek")
    assert cfg.get("provider") == "deepseek"

    # Default fallback
    assert cfg.get("non_existent_key", default="fallback_val") == "fallback_val"


def test_llm_config_save_load(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET
    monkeypatch.setattr("atbcmder.core.llm_config.config_directory", lambda: tmp_path)
    LlmConfig._reset_instance()
    cfg = LlmConfig()

    cfg.set("provider", "groq")
    cfg.set("groq_api_key", "sk-test-key")
    cfg.save()

    target_xml = tmp_path / "atbllm.xml"
    assert target_xml.exists()

    tree = ET.parse(target_xml)
    root = tree.getroot()
    assert "app_version" in root.attrib

    LlmConfig._reset_instance()
    cfg_loaded = LlmConfig()
    assert cfg_loaded.get("provider") == "groq"
    assert cfg_loaded.get("groq_api_key") == "sk-test-key"


def test_llm_config_update(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.llm_config.config_directory", lambda: tmp_path)
    LlmConfig._reset_instance()
    cfg = LlmConfig()

    cfg.update({"provider": "openrouter", "openrouter_model": "anthropic/claude-3.5-sonnet"})
    assert cfg.get("provider") == "openrouter"
    assert cfg.get("openrouter_model") == "anthropic/claude-3.5-sonnet"


def test_initialize_llm_config_migration(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.config.config_directory", lambda: tmp_path)
    monkeypatch.setattr("atbcmder.core.llm_config.config_directory", lambda: tmp_path)

    from atbcmder.core.config import Config
    Config._instance = None
    LlmConfig._reset_instance()

    cfg = Config()
    cfg.set("semantic_filter", "openai_api_key", "sk-test-12345")
    cfg.set("semantic_filter", "provider", "openai")
    cfg.save()

    from atbcmder.main import _initialize_llm_config
    _initialize_llm_config()

    llm_cfg = LlmConfig()
    assert llm_cfg.get("openai_api_key") == "sk-test-12345"
    assert llm_cfg.get("provider") == "openai"
    assert (tmp_path / "atbllm.xml").exists()

    cfg_after = Config()
    assert "openai_api_key" not in (cfg_after.get("semantic_filter") or {})
    assert "provider" not in (cfg_after.get("semantic_filter") or {})


def test_initialize_llm_config_clean_install(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.config.config_directory", lambda: tmp_path)
    monkeypatch.setattr("atbcmder.core.llm_config.config_directory", lambda: tmp_path)

    from atbcmder.core.config import Config
    Config._instance = None
    LlmConfig._reset_instance()

    from atbcmder.main import _initialize_llm_config
    _initialize_llm_config()

    target_xml = tmp_path / "atbllm.xml"
    assert target_xml.exists()
    llm_cfg = LlmConfig()
    assert llm_cfg.get("ai_enabled") is True
    assert llm_cfg.get("provider") == "gemini"

