"""
LLM / AI API configuration management singleton.
Stores and retrieves LLM API settings from atbllm.xml.
"""
from __future__ import annotations

import importlib.resources
import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .config import Config, _deep_copy, _deep_merge, coerce_types, config_directory, get_current_version, xml_to_dict

DEFAULT_LLM_CONFIG: dict[str, Any] = {
    "ai_enabled": True,
    "provider": "gemini",
    "ai_timeout_seconds": 20,
    "gemini_model": "gemini-3.1-flash-lite",
    "gemini_api_key": "",
    "gemini_base_url": "https://generativelanguage.googleapis.com/v1beta",
    "openai_model": "gpt-4.1-mini",
    "openai_api_key": "",
    "openai_base_url": "https://api.openai.com/v1",
    "deepseek_model": "deepseek-chat",
    "deepseek_api_key": "",
    "deepseek_base_url": "https://api.deepseek.com/v1",
    "github_model": "gpt-4.1-mini",
    "github_api_key": "",
    "github_base_url": "https://models.github.ai/inference",
    "groq_model": "llama-3.3-70b-versatile",
    "groq_api_key": "",
    "groq_base_url": "https://api.groq.com/openai/v1",
    "openrouter_model": "deepseek/deepseek-chat",
    "openrouter_api_key": "",
    "openrouter_base_url": "https://openrouter.ai/api/v1",
    "custom_model": "",
    "custom_api_key": "",
    "custom_base_url": "",
}


class LlmConfig:
    """Singleton managing <config_dir>/atbllm.xml."""

    _instance: LlmConfig | None = None

    def __new__(cls) -> LlmConfig:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._data = {}
            cls._instance._load()
        return cls._instance

    @classmethod
    def _reset_instance(cls) -> None:
        """Reset singleton instance (useful for testing)."""
        cls._instance = None

    def _get_file_path(self) -> Path:
        return config_directory() / "atbllm.xml"

    def _load(self) -> None:
        self._data = _deep_copy(DEFAULT_LLM_CONFIG)
        path = self._get_file_path()

        if path.exists():
            try:
                tree = ET.parse(path)
                saved = xml_to_dict(tree.getroot())
                if isinstance(saved, dict):
                    if "llm" in saved and isinstance(saved["llm"], dict):
                        saved = saved["llm"]
                    coerced = coerce_types(saved, self._data)
                    self._data.update(coerced)
            except Exception as e:
                logging.warning("Failed to load LLM config from %s: %s", path, e)
        else:
            try:
                ref = importlib.resources.files("atbcmder.resources").joinpath("default_llm.xml")
                if hasattr(ref, "exists") and ref.exists():
                    with importlib.resources.as_file(ref) as res_path:
                        if res_path.exists():
                            tree = ET.parse(res_path)
                            saved = xml_to_dict(tree.getroot())
                            if isinstance(saved, dict):
                                if "llm" in saved and isinstance(saved["llm"], dict):
                                    saved = saved["llm"]
                                coerced = coerce_types(saved, self._data)
                                self._data.update(coerced)
            except Exception as e:
                logging.debug("No default_llm.xml resource loaded: %s", e)

    def load(self) -> None:
        self._load()

    def save(self) -> None:
        path = self._get_file_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        Config.write_xml(path, self._data, with_meta=False, app_version=get_current_version())

    def get(self, *args: Any, default: Any = None) -> Any:
        if not args:
            return self._data
        keys = list(args)
        if keys[0] == "llm" or keys[0] == "semantic_filter":
            keys.pop(0)
            if not keys:
                return self._data

        node: Any = self._data
        for i, k in enumerate(keys):
            if isinstance(node, dict) and k in node:
                node = node[k]
            else:
                if i == len(keys) - 1 and not isinstance(node, dict):
                    return node
                elif i == len(keys) - 2:
                    return default if default is not None else keys[-1]
                else:
                    return default
        return node

    def set(self, *keys_and_value: Any) -> None:
        if not keys_and_value:
            return
        *keys, value = keys_and_value
        if not keys:
            return
        if keys[0] == "llm" or keys[0] == "semantic_filter":
            keys = keys[1:]
            if not keys:
                if isinstance(value, dict):
                    self._data.update(value)
                return

        node = self._data
        for k in keys[:-1]:
            node = node.setdefault(k, {})
        node[keys[-1]] = value

    def update(self, overrides: dict[str, Any]) -> None:
        _deep_merge(self._data, overrides)
