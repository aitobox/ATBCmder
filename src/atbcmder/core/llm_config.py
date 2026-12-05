"""
LLM / AI API configuration management singleton.
Stores LLM API settings in atbllm.xml; API keys live in the OS keyring.
"""
from __future__ import annotations

import importlib.resources
import json
import logging
from pathlib import Path
from typing import Any

import defusedxml.ElementTree as defused_ET

from .config import (
    Config, _deep_copy, _deep_merge, coerce_types, config_directory, get_current_version, to_xml_bytes, xml_to_dict,
)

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

# API keys are kept out of atbllm.xml (and therefore out of config backups)
# and persisted as one JSON blob in the OS keyring.
SECRET_KEYS: tuple[str, ...] = tuple(k for k in DEFAULT_LLM_CONFIG if k.endswith("_api_key"))
KEYRING_SERVICE = "ATBCmder_LLM"
KEYRING_USER = "LLM_API_Keys_JSON"


def _keyring() -> Any:
    """Return the keyring module, or ``None`` when it is not installed."""
    try:
        import keyring
    except ImportError:
        return None
    return keyring


def _load_secrets() -> dict[str, str] | None:
    """Read the stored API keys; ``None`` means the keyring could not be read."""
    kr = _keyring()
    if kr is None:
        return None
    try:
        raw = kr.get_password(KEYRING_SERVICE, KEYRING_USER)
        loaded = json.loads(raw) if raw else {}
        if not isinstance(loaded, dict):
            raise ValueError("LLM key blob is not a JSON object")
    except Exception as e:
        logging.error("Failed to read LLM API keys from keyring: %s", e)
        return None
    return {k: v for k, v in loaded.items() if k in SECRET_KEYS and isinstance(v, str) and v}


def _store_secrets(secrets: dict[str, str]) -> bool:
    """Persist *secrets* to the keyring; return ``False`` if that failed."""
    kr = _keyring()
    if kr is None:
        return False
    try:
        if secrets:
            kr.set_password(KEYRING_SERVICE, KEYRING_USER, json.dumps(secrets, sort_keys=True))
        else:
            try:
                kr.delete_password(KEYRING_SERVICE, KEYRING_USER)
            except Exception:
                # Either nothing was stored or deletion is not permitted;
                # overwrite with an empty blob so cleared keys cannot reappear.
                kr.set_password(KEYRING_SERVICE, KEYRING_USER, "{}")
    except Exception as e:
        logging.warning("Failed to store LLM API keys in keyring: %s", e)
        return False
    return True


class LlmConfig:
    """Singleton managing <config_dir>/atbllm.xml (API keys in the keyring)."""

    _instance: LlmConfig | None = None

    def __new__(cls) -> LlmConfig:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._data = {}
            cls._instance._stored_secrets = None
            cls._instance._keys_in_plaintext = False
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
                tree = defused_ET.parse(path)
                saved = xml_to_dict(tree.getroot(), self._data)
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
                            tree = defused_ET.parse(res_path)
                            saved = xml_to_dict(tree.getroot(), self._data)
                            if isinstance(saved, dict):
                                if "llm" in saved and isinstance(saved["llm"], dict):
                                    saved = saved["llm"]
                                coerced = coerce_types(saved, self._data)
                                self._data.update(coerced)
            except Exception as e:
                logging.debug("No default_llm.xml resource loaded: %s", e)

        self._load_secret_keys()

    def _current_secrets(self) -> dict[str, str]:
        return {k: v for k in SECRET_KEYS if isinstance(v := self._data.get(k), str) and v}

    def _load_secret_keys(self) -> None:
        """Merge keyring API keys into memory and migrate plaintext keys out of the XML."""
        plaintext = self._current_secrets()  # legacy / hand-edited keys from atbllm.xml
        stored = _load_secrets()
        self._stored_secrets = stored
        if stored is None:
            return  # keyring unreadable: keep whatever the XML had, never overwrite the blob
        for k, v in stored.items():
            if not plaintext.get(k):
                self._data[k] = v
        if plaintext and self._get_file_path().exists():
            # The XML copy is the only one we can be sure the user meant; save()
            # moves it into the keyring and rewrites the XML without it.
            self.save()

    def load(self) -> None:
        self._load()

    def save(self) -> None:
        path = self._get_file_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = _deep_copy(self._data)
        if self._persist_secret_keys():
            self._keys_in_plaintext = False
            for k in SECRET_KEYS:
                if k in data:
                    data[k] = ""
        else:
            self._keys_in_plaintext = bool(self._current_secrets())
        Config.write_xml(path, data, with_meta=False, app_version=get_current_version())

    @property
    def keys_stored_in_plaintext(self) -> bool:
        """``True`` if the last :meth:`save` had to leave API keys unencrypted in the XML."""
        return self._keys_in_plaintext

    def _persist_secret_keys(self) -> bool:
        """Sync API keys to the keyring; return ``True`` if the XML may omit them."""
        if self._stored_secrets is None:
            # The earlier read failed, so an empty in-memory key does not mean
            # "cleared". Retry and keep stored keys the user has not replaced.
            stored = _load_secrets()
            if stored is None:
                # Still unreadable: only keys typed in this session are known;
                # keep them in the XML rather than lose them.
                return not self._current_secrets()
            for k, v in stored.items():
                if not self._data.get(k):
                    self._data[k] = v
            self._stored_secrets = stored
        secrets = self._current_secrets()
        if secrets == self._stored_secrets:
            return True
        if not _store_secrets(secrets):
            return False
        self._stored_secrets = secrets
        return True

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


def redacted_llm_xml(path: Path | None = None) -> bytes | None:
    """Return *path* (an ``atbllm.xml``) with every API key emptied.

    Defaults to ``config_directory() / "atbllm.xml"`` when *path* is ``None``.
    Returns ``None`` when the file holds no API key (or when *path* was omitted
    and no ``atbllm.xml`` exists), so callers can copy it unchanged. Raises
    :class:`ET.ParseError` for a malformed file; callers must then leave it out
    rather than copy keys they could not remove.
    """
    if path is None:
        path = config_directory() / "atbllm.xml"
        if not path.exists():
            return None
    root = defused_ET.parse(path).getroot()
    if root is None:
        return None
    found = False
    for elem in root.iter():
        if elem.tag in SECRET_KEYS or elem.attrib.get("Key") in SECRET_KEYS:
            if (elem.text or "").strip():
                elem.text = ""
                found = True
            for attr_key in ("Value", "value"):
                if attr_key in elem.attrib and (elem.attrib[attr_key] or "").strip():
                    elem.attrib[attr_key] = ""
                    found = True
    if not found:
        return None
    return to_xml_bytes(root) + b"\n"
