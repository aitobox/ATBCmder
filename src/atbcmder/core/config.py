"""
Application configuration management.
Stores and retrieves settings from an XML config file compatible with atbcmder.xml.
"""
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import threading

logger = logging.getLogger(__name__)
from collections.abc import MutableMapping
from datetime import datetime
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

from defusedxml import DefusedXmlException
import defusedxml.ElementTree as defused_ET
from .version_manager import get_current_version
from .toolbar_appearance import normalize_visual_config
from .config_migrations import (
    DEFAULT_DOWNLOAD_PAGE_URL,
    DEFAULT_GITHUB_MANIFEST_URL,
    LEGACY_CDN_CHECK_URL,
    _parse_version,
    migrate_legacy_theme,
    migrate_legacy_upgrade_urls,
    run_migrations,
)


_CONFIG_PATH_ENV = "ATBCMDER_CONFIG_PATH"
_LEGACY_CONFIG_PATH_ENV = "ATMCMDER_CONFIG_PATH"


def default_config_directory(
    *,
    platform_name: str | None = None,
    home: Path | None = None,
) -> Path:
    active_platform = platform_name or sys.platform
    home_directory = home or Path.home()
    if active_platform == "darwin":
        return home_directory / "Library" / "Preferences" / "atbcmder"
    return home_directory / ".config" / "atbcmder"


def resolve_config_directory(
    environment: MutableMapping[str, str] | None = None,
    *,
    platform_name: str | None = None,
    home: Path | None = None,
) -> Path:
    active_environment = environment if environment is not None else os.environ
    configured_path = (
        active_environment.get(_CONFIG_PATH_ENV, "").strip()
        or active_environment.get(_LEGACY_CONFIG_PATH_ENV, "").strip()
    )
    if configured_path:
        path = Path(os.path.expandvars(configured_path)).expanduser()
    else:
        path = default_config_directory(platform_name=platform_name, home=home)
    active_environment[_CONFIG_PATH_ENV] = str(path)
    active_environment[_LEGACY_CONFIG_PATH_ENV] = str(path)
    return path


_CONFIG_DIR = resolve_config_directory()

_CONFIG_FILE = _CONFIG_DIR / "atbcmder.xml"


def _default_panel_path() -> str:
    """Return a safe default path for file panels.

    In the macOS App Sandbox the user's home directory is not accessible
    without an explicit security-scoped bookmark.  If the real user home
    directory is already readable (via a restored bookmark), return it;
    otherwise return the sandbox container ``Data`` directory which is
    always readable/writable without any entitlements.  Outside the
    sandbox, fall back to ``Path.home()`` as before.
    """
    if sys.platform == "darwin" and (
        "APP_SANDBOX_CONTAINER_ID" in os.environ
        or "/Library/Containers/" in os.environ.get("HOME", "")
    ):
        try:
            from ..utils.path_utils import real_home
            from ..platform.macos_sandbox import is_dir_readable
            real = real_home()
            if real and is_dir_readable(real):
                return real
        except Exception:
            logger.debug("Real home lookup failed; falling back to container home", exc_info=True)
        container = os.path.expanduser("~")
        if os.path.isdir(container):
            return container
    return str(Path.home())


_DEFAULTS: dict[str, Any] = {
    "window": {
        "width": 1200,
        "height": 800,
        "x": -1,
        "y": -1,
        "maximized": False,
        "splitter_ratio": 0.5,
    },
    "auto_refresh": {
        "watch_file_name_change": True,
        "watch_attributes_change": True,
        "watch_only_foreground": False,
        "watch_exclude_dirs": False,
        "exclude_dirs_list": "",
        "attr_poll_interval": 30,
    },
    "panels": {
        "left_path": _default_panel_path(),
        "right_path": _default_panel_path(),
        "left_tabs": [],
        "right_tabs": [],
        "active_panel": "left",
    },
    "view": {
        "show_hidden": False,
        "custom_file_mask": "",  # last Show > Show Custom Files mask (Issue #181)
        "sort_column": "name",
        "sort_reverse": False,
        "show_icons": True,
        "icon_size": 16,
        "date_format": "%Y-%m-%d %H:%M",
        # Secondary panel columns (Name is always first and visible), issue #237.
        "panel_column_order": ["ext", "size", "modified", "permissions", "owner"],
        "panel_column_visible": {
            "ext": True, "size": True, "modified": True, "permissions": True, "owner": True,
        },
        "column_widths_left": {},
        "column_widths_right": {},
        "auto_fit_mode": "average",
        "auto_fit_padding": 1.0,
        "sort_case_sensitive": False,
        "sort_natural": False,
        "sort_special": False,
        "sort_folder_mode": "folders_first",
        "new_files_position": "sorted",
        "updated_files_position": "no_change",
        "datetime_format_long": "%Y-%m-%d %H:%M:%S",
        "datetime_format_sync": "%Y.%m.%d %H:%M:%S",
        "show_color_tags": False,
        "color_tag_sync_interval_ms": 30000,
        "trackpad_swipe_navigation": False,
        "open_focused_in_opposite_panel": False,
    },
    "operations": {
        "confirm_delete": True,
        "confirm_overwrite": True,
        "use_trash": True,
        "copy_buffer_size": 1048576,
        "conflict_file": "ask",
        "conflict_dir": "ask",
        "conflict_attr": "ask",
        "check_free_space": True,
        "reserve_space": True,
        "follow_links": True,
        "correct_links": False,
        "copy_attributes": True,
        "drop_readonly": False,
        "copy_date_time": True,
        "copy_ownership": False,
        "exclude_empty_dirs": True,
        "verify": False,
        "verify_algorithm": "sha256",
    },
    "ui": {
        "theme": "stylish",  # stylish (macOS Native), classic
        "appearance": "system",  # stylish appearance: system, light, dark
        "font_size": 14,
        "default_visual_version": 5,
        "toolbar_visible": True,
        "statusbar_visible": True,
        "status_widget_visible": True,
        "cmdline_visible": False,
        "function_keys_visible": True,
        "drive_bar_visible": True,
        "tabs_position": "top",
        "minimize_to_tray": False,
        "global_hotkey": "Ctrl+Alt+H",
        "sidebar_split_ratio": 0.5,
        "sidebar_width": 220,
        "sidebar_collapsed_sections": [],
    },
    "tools": {
        "viewer": "",
        "viewer_enabled": False,
        "viewer_params": "",
        "viewer_run_in_terminal": False,
        "editor": "",
        "editor_enabled": False,
        "editor_params": "",
        "editor_run_in_terminal": False,
        "differ": "",
        "differ_enabled": False,
        "differ_params": "",
        "differ_run_in_terminal": False,
        "terminal": "",
        # "auto": pre-fill (do not run) in sandboxed builds, run elsewhere; or true/false.
        "terminal_auto_execute": "auto",
    },
    "language": {
        "po_file": "auto",
        "help_lang": "en",
    },
    "toolbar": {
        "bar_size": 42,
        "icon_size": 28,
        "custom_size_set": False,
        "flat_buttons": True,
        "show_captions": False,
    },
    "middle_toolbar": {
        "show_toolbar": True,
        "use_classic_splitter": False,
        "bar_size": 24,
        "icon_size": 24,
        "flat_buttons": True,
        "show_captions": False,
    },
    "packer": {
        "default_format": "zip",
        "seven_zip_path": "7z",
        "tar_path": "tar",
        "gzip_path": "gzip",
        "bzip2_path": "bzip2",
        "xz_path": "xz",
        "zip_path": "zip",
        "rar_path": "rar",
        "compression_level": 5,
        "default_archive_dir": "",
        "encrypt_header": False,
        "repeat_password": True,
        "extract_overwrite": False,
    },
    "viewer": {
        "wrap_text": False,
        "tab_size": 8,
        "max_text_width": 1024,
        "left_margin": 4,
        "show_caret": True,
        "auto_copy": False,
        "font_name": "Menlo",
        "font_size": 14,
        "image_stretch": False,
        "image_exif_rotate": True,
        "image_stretch_only_large": True,
        "image_show_transparency": False,
        "image_center": True,
        "latency_log": False,
        "image_prefetch_mb": 128,
        "remote_preview_mb": 16,
        "remote_confirm_mb": 100,
    },
    "editor": {
        "tab_width": 8,
        "right_edge": 80,
        "block_indent": 2,
        "find_word_at_cursor": True,
        "word_wrap": False,
        "font_name": "Menlo",
        "font_size": 14,
        "auto_indent": True,
    },
    "quick_search": {
        "match_beginning": True,
        "match_ending": True,
        "case_sensitive": False,
        "items": "files_and_directories",
        "diacritics": True,
        "filter_only": False,
        "pinyin_search": True,
    },
    "quick_filter": {
        "auto_hide": True,
        "save_session": False,
    },
    "semantic_filter": {
        "enabled": True,
        "templates_enabled": True,
        "completion_limit": 8,
        "history_limit": 1000,
        "ai_enabled": True,
        "provider": "gemini",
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
        "ai_timeout_seconds": 20,
        "mdfind_timeout_seconds": 30,
        "max_results": 5000,
    },
    "plugins": {
        "filename_style": "absolute",
        "path_relative_to": "%COMMANDER_PATH%",
        "auto_tweak": False,
        "wcx_config_view_mode": "by_plugin",
        "dsx_list": [],
        "wcx_list": [],
        "wdx_list": [],
        "wfx_list": [],
        "wlx_list": [],
    },
    "tabs": {
        "always_visible": True,
        "confirm_close_all": True,
        "confirm_close_locked": True,
        "activate_panel_on_click": True,
        "close_on_doubleclick": True,
        "reuse_tab_when_possible": True,
        "open_new_near_current": True,
        "show_asterisk_for_locked": True,
        "limit": 32,
        "position": "top",
        "action_on_double_click": "favorite_tabs",
    },
    "flat_view": {
        "exclude_dirs": [],
        "soft_cap": 50000,
        "batch_size": 400,
    },
    "log": {
        "enabled": True,
        "filename": "%ATBCMDER_CONFIG_PATH%/atbcmder.log",
        "include_date": False,
        "file_count": 0,
        "rotation_enabled": True,
        "rotation_size_mb": 10,
        "rotation_file_count": 5,
        "copy_move_link": True,
        "delete": True,
        "directory_operations": True,
        "pack_unpack": True,
        "filesystem_plugins": True,
        "start_shutdown": True,
        "command_line_execution": True,
        "success": True,
        "errors": True,
        "information": True,
    },
    "upgrade": {
        "check_url": DEFAULT_GITHUB_MANIFEST_URL,
        "fallback_url": LEGACY_CDN_CHECK_URL,
        "download_page_url": DEFAULT_DOWNLOAD_PAGE_URL,
        "download_dir": "",
        "auto_check_on_startup": False,
    },
    "tutorial": {
        "completed": False,
        "welcome_shown": False,
    },
    "history_size": 50,
}



def _discover_list_tags(d: Any) -> set[str]:
    tags = set()
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, list):
                tags.add(k)
            elif isinstance(v, dict):
                tags.update(_discover_list_tags(v))
    return tags


_LIST_TAGS = _discover_list_tags(_DEFAULTS)
_LIST_TAGS.update(["left_tabs", "right_tabs", "toolbars", "items", "children"])


def is_valid_tag(name: str) -> bool:
    return bool(re.match(r'^[a-zA-Z_][a-zA-Z0-9._-]*$', name))


def parse_value(val_str: str) -> Any:
    if val_str.lower() == "true":
        return True
    if val_str.lower() == "false":
        return False
    try:
        if "." in val_str:
            return float(val_str)
        return int(val_str)
    except ValueError:
        return val_str


def _leaf_value(text: str, default: Any) -> Any:
    """Keep *text* as written when the default is a string; otherwise guess its type."""
    return text if isinstance(default, str) else parse_value(text)


def xml_to_dict(element: ET.Element, defaults: Any = None) -> Any:
    """Parse a settings element into dicts, lists and scalars.

    *defaults* is the matching defaults structure. A leaf whose default is a string
    keeps its text, so ``"00"`` or ``"TRUE"`` is not reformatted on reload. Leaves
    without a default, including every list item, are parsed with ``parse_value``.
    """
    tag = element.tag
    child_defaults = defaults if isinstance(defaults, dict) else {}
    if len(element) == 0:
        if "Value" in element.attrib:
            return _leaf_value(element.attrib["Value"], defaults)
        if element.attrib:
            if "Key" in element.attrib and len(element.attrib) == 2 and "Value" in element.attrib:
                return _leaf_value(element.attrib["Value"], defaults)
            return {k: _leaf_value(v, child_defaults.get(k)) for k, v in element.attrib.items()}
        if tag in _LIST_TAGS:
            return []
        return ""

    if all("Key" in child.attrib for child in element):
        d = {}
        for child in element:
            k = child.attrib["Key"]
            d[k] = xml_to_dict(child, child_defaults.get(k))
        return d

    is_list = False
    if all(child.tag == "Item" and "Key" not in child.attrib for child in element):
        is_list = True
    elif tag in _LIST_TAGS:
        is_list = True

    if is_list:
        lst = []
        for child in element:
            lst.append(xml_to_dict(child))
        return lst
    else:
        d = {}
        for child in element:
            d[child.tag] = xml_to_dict(child, child_defaults.get(child.tag))
        return d


# Characters XML 1.0 cannot hold, not even as a character reference: C0 controls
# other than tab, LF and CR, lone surrogates, U+FFFE and U+FFFF.
_XML_ILLEGAL_RE = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def to_xml_bytes(root: ET.Element) -> bytes:
    """Serialize *root* as UTF-8 XML with a declaration, dropping characters XML cannot hold.

    A settings file holding one of them (a pasted ESC, a folder name with \\x08) does not
    parse, and the loaders then fall back to defaults for every setting in it. Every
    settings writer goes through here, so one odd value loses only those characters.
    """
    for elem in root.iter():
        for key, value in elem.attrib.items():
            if isinstance(value, str):
                elem.attrib[key] = _XML_ILLEGAL_RE.sub("", value)
        if isinstance(elem.text, str):
            elem.text = _XML_ILLEGAL_RE.sub("", elem.text)
        if isinstance(elem.tail, str):
            elem.tail = _XML_ILLEGAL_RE.sub("", elem.tail)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def dict_to_xml(d: Any, parent_tag: str) -> ET.Element:
    elem = ET.Element(parent_tag)
    if isinstance(d, dict):
        all_valid = all(isinstance(k, str) and is_valid_tag(k) for k in d.keys())
        if all_valid:
            for k, v in d.items():
                child = dict_to_xml(v, k)
                elem.append(child)
        else:
            for k, v in d.items():
                child = dict_to_xml(v, "Item")
                child.set("Key", str(k))
                elem.append(child)
    elif isinstance(d, list):
        for item in d:
            child = dict_to_xml(item, "Item")
            elem.append(child)
    else:
        if isinstance(d, bool):
            elem.set("Value", str(d).lower())
        else:
            elem.set("Value", str(d))
    return elem


def coerce_types(parsed: Any, default: Any) -> Any:
    if isinstance(default, dict) and isinstance(parsed, dict):
        coerced = {}
        for k, v in default.items():
            if k in parsed:
                coerced[k] = coerce_types(parsed[k], v)
            else:
                coerced[k] = _deep_copy(v)
        for k, v in parsed.items():
            if k not in coerced:
                coerced[k] = v
        return coerced
    elif isinstance(default, list):
        if parsed == "":
            return []
        if isinstance(parsed, list):
            return parsed
        return [parsed]
    elif isinstance(default, dict):
        if parsed == "":
            return {}
        if not isinstance(parsed, dict):
            # A scalar where a section is expected (hand-edited / corrupt file):
            # keep the defaults instead of letting callers crash on ``.get()``.
            logger.warning("Config: expected a section, got %r; using defaults", parsed)
            return _deep_copy(default)
        return parsed
    else:
        if isinstance(default, bool) and not isinstance(parsed, bool):
            if isinstance(parsed, str):
                return parsed.lower() in ("true", "1", "yes")
            return bool(parsed)
        if isinstance(default, int) and not isinstance(parsed, int):
            try:
                return int(parsed)
            except (ValueError, TypeError):
                logger.warning("Config: invalid integer %r; using default %r", parsed, default)
                return default
        if isinstance(default, float) and not isinstance(parsed, float):
            try:
                return float(parsed)
            except (ValueError, TypeError):
                logger.warning("Config: invalid number %r; using default %r", parsed, default)
                return default
        if isinstance(default, str) and not isinstance(parsed, str):
            return str(parsed)
        return parsed


class Singleton(type):
    """Metaclass for singleton classes."""
    _lock = threading.Lock()

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        if getattr(cls, "_instance", None) is None:
            with cls._lock:
                if getattr(cls, "_instance", None) is None:
                    cls._instance = super().__call__(*args, **kwargs)
        return cls._instance


class Config:
    """Application configuration singleton."""

    _instance: "Config | None" = None
    _lock = threading.RLock()

    def __new__(cls) -> "Config":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._data = {}
                    try:
                        instance._load()
                    except Exception:
                        # Never publish a half-initialised singleton and never
                        # crash at launch: run on pure defaults for this session
                        # without saving, so the user's file stays untouched.
                        logger.exception("Failed to load configuration; using defaults")
                        instance._data = _deep_copy(_DEFAULTS)
                    cls._instance = instance
        return cls._instance

    def _load(self) -> None:
        """Load config from disk, merging with defaults."""
        with self._lock:
            self._data = _deep_copy(_DEFAULTS)
            needs_save = False
            if _CONFIG_FILE.exists():
                try:
                    tree = defused_ET.parse(_CONFIG_FILE)
                    root = tree.getroot()
                    loaded_version = root.attrib.get("app_version", "0.0.0")
                    current_version = get_current_version()
                    
                    saved = xml_to_dict(root, _DEFAULTS)
                    if isinstance(saved, dict):
                        saved, visual_changed = normalize_visual_config(saved)
                        needs_save |= visual_changed
                        needs_save |= migrate_legacy_theme(saved)
                        needs_save |= migrate_legacy_upgrade_urls(saved)
                        # Run migrations if older version
                        if _parse_version(loaded_version) < _parse_version(current_version):
                            saved = run_migrations(saved, loaded_version, current_version)
                            needs_save = True

                        coerced = coerce_types(saved, _DEFAULTS)
                        _deep_merge(self._data, coerced)
                except Exception as exc:
                    logger.error("Failed to parse config XML %s: %s", _CONFIG_FILE, exc)
                    try:
                        import shutil, time
                        backup_path = _CONFIG_FILE.with_suffix(f".xml.bak.{int(time.time())}")
                        shutil.copy2(_CONFIG_FILE, backup_path)
                        logger.warning("Corrupt config backed up to %s", backup_path)
                    except Exception as backup_exc:
                        logger.error("Failed to backup corrupt config: %s", backup_exc)

                # Migration: before 40c01f8d user bindings lived in a ``hotkeys``
                # block of atbcmder.xml; they now live in atbcmder_hotkeys.xml.
                # Move them there before dropping the block so nothing is lost.
                if "hotkeys" in self._data:
                    if _migrate_legacy_hotkeys(self._data["hotkeys"]):
                        del self._data["hotkeys"]
                        needs_save = True

                # Migration: auto_fit_columns -> auto_fit_mode
                view_data = self._data.get("view", {})
                if "auto_fit_columns" in view_data:
                    legacy_val = view_data["auto_fit_columns"]
                    if legacy_val is True:
                        view_data["auto_fit_mode"] = "average"
                    elif legacy_val is False:
                        view_data["auto_fit_mode"] = "fixed"
                    del view_data["auto_fit_columns"]
                    needs_save = True

                # Migration: drop the never-read columns_left/columns_right stubs
                # (superseded by panel_column_order/panel_column_visible, #237).
                if isinstance(view_data, dict):
                    for legacy_key in ("columns_left", "columns_right"):
                        if legacy_key in view_data:
                            del view_data[legacy_key]
                            needs_save = True

                # Migration: attr_poll_interval <= 1 -> 30
                auto_refresh = self._data.get("auto_refresh", {})
                poll_interval = auto_refresh.get("attr_poll_interval", 30) if isinstance(auto_refresh, dict) else 30
                if isinstance(poll_interval, (int, float)) and poll_interval <= 1:
                    auto_refresh["attr_poll_interval"] = 30
                    needs_save = True

                # Migration: color_tag_sync_interval_ms == 2000 -> 30000
                if isinstance(view_data, dict) and view_data.get("color_tag_sync_interval_ms") == 2000:
                    view_data["color_tag_sync_interval_ms"] = 30000
                    needs_save = True
                
                if needs_save:
                    try:
                        self.save()
                    except OSError as exc:
                        logger.warning("Visual configuration kept in memory; could not save %s: %s", _CONFIG_FILE, exc)

    def load(self) -> None:
        """Load config from disk (alias for _load)."""
        self._load()

    def save(self) -> None:
        """Persist current config to disk in XML format."""
        with self._lock:
            _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            self.write_xml(_CONFIG_FILE, self._data, with_meta=False, app_version=get_current_version())

    def export_to(self, path: str | Path) -> None:
        """Export the full configuration to an XML file at *path*.

        A metadata comment recording the app version and export date is
        prepended so the backup is self-identifying. The on-disk config
        file is not touched.
        """
        with self._lock:
            self.write_xml(Path(path), self._data, with_meta=True, app_version=get_current_version())

    def import_from(self, path: str | Path) -> None:
        """Replace the current configuration with the contents of *path*.

        The file is parsed, type-coerced against the defaults, and then
        used to replace ``self._data``. The result is immediately
        persisted to the active config file.
        """
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Config file not found: {p}")
        tree = defused_ET.parse(p)
        root = tree.getroot()
        loaded_version = root.attrib.get("app_version", "0.0.0")
        current_version = get_current_version()
        
        saved = xml_to_dict(root, _DEFAULTS)
        if not isinstance(saved, dict):
            raise ValueError("Config file does not contain a valid config structure")
            
        saved, _ = normalize_visual_config(saved)
        migrate_legacy_theme(saved)
        migrate_legacy_upgrade_urls(saved)
        if _parse_version(loaded_version) < _parse_version(current_version):
            saved = run_migrations(saved, loaded_version, current_version)
            
        coerced = coerce_types(saved, _DEFAULTS)
        with self._lock:
            self._data = _deep_copy(_DEFAULTS)
            _deep_merge(self._data, coerced)
            self.save()

    def export_all_to_zip(
        self,
        zip_path: str | Path,
        include_credentials: bool = False,
        credential_password: str | None = None,
        allow_plaintext_credentials: bool = False,
    ) -> None:
        """Export all XML configuration files (and optionally Keychain credentials) to a ZIP archive.

        Exporting credentials without *credential_password* requires
        *allow_plaintext_credentials* (the user's explicit consent).
        """
        # Collect credentials before creating the archive so a refused or
        # failed credential export does not leave a partial ZIP behind.
        cred_payload: dict[str, Any] | None = None
        if include_credentials:
            from atbcmder.core.credential_backup import export_credentials
            cred_payload = export_credentials(
                credential_password, allow_plaintext=allow_plaintext_credentials
            )
        with self._lock:
            self.save()
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for xml_file in _CONFIG_DIR.glob("*.xml"):
                    if xml_file.name == "atbllm.xml" and not include_credentials:
                        # API keys land here in plaintext when the keyring is
                        # unavailable; they must not leave without consent.
                        from atbcmder.core.llm_config import redacted_llm_xml
                        try:
                            redacted = redacted_llm_xml(xml_file)
                        except (ET.ParseError, DefusedXmlException, OSError) as exc:
                            logging.warning("Leaving %s out of the export: %s", xml_file.name, exc)
                            continue
                        if redacted is not None:
                            zf.writestr(xml_file.name, redacted)
                            continue
                    zf.write(xml_file, xml_file.name)
                if cred_payload is not None:
                    zf.writestr("credentials.json", json.dumps(cred_payload, indent=2))

    def inspect_zip_archive(self, zip_path: str | Path) -> dict[str, Any]:
        """Inspect a configuration ZIP archive without extracting or altering settings.

        Returns:
            dict with keys:
                - xml_files: list of xml filenames
                - has_credentials: bool
                - credentials_encrypted: bool
        """
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            xmls = [n for n in names if n.endswith(".xml") and "/" not in n and "\\" not in n and ".." not in n]
            has_creds = "credentials.json" in names
            is_enc = False
            if has_creds:
                try:
                    payload = json.loads(zf.read("credentials.json").decode("utf-8"))
                    is_enc = bool(payload.get("encrypted", False))
                except Exception:
                    logger.debug("Could not inspect credentials.json in backup archive", exc_info=True)
            return {
                "xml_files": xmls,
                "has_credentials": has_creds,
                "credentials_encrypted": is_enc,
            }

    def import_all_from_zip(
        self,
        zip_path: str | Path,
        import_credentials: bool = True,
        credential_password: str | None = None,
    ) -> dict[str, Any]:
        """Import all configuration files from a ZIP archive and reload, optionally restoring credentials.

        Returns:
            dict with keys:
                - passwords_count: number of imported/merged connection passwords
                - tokens_count: number of imported/merged cloud tokens
        """
        with self._lock:
            credentials_summary = {"passwords_count": 0, "tokens_count": 0}
            decoded_credentials: tuple[dict[str, Any], dict[str, Any]] | None = None
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_dir_path = Path(tmpdir)
                with zipfile.ZipFile(zip_path, "r") as zf:
                    for name in zf.namelist():
                        # Validate safe XML filename without directory traversal
                        if name.endswith(".xml") and "/" not in name and "\\" not in name and ".." not in name:
                            zf.extract(name, path=tmp_dir_path)

                    # Validate everything before applying anything: a bad
                    # credentials payload or wrong password must not leave
                    # the live config half-replaced (and vice versa).
                    if import_credentials and "credentials.json" in zf.namelist():
                        from atbcmder.core.credential_backup import decode_credentials
                        try:
                            payload = json.loads(zf.read("credentials.json").decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                            raise ValueError(f"Malformed credentials.json: {exc}") from exc
                        decoded_credentials = decode_credentials(payload, credential_password)

                extracted_xmls = list(tmp_dir_path.glob("*.xml"))
                if not extracted_xmls:
                    raise ValueError("No valid XML configuration files found in archive")
                for xml_file in extracted_xmls:
                    try:
                        defused_ET.parse(xml_file)
                    except (ET.ParseError, DefusedXmlException) as exc:
                        raise ValueError(f"Invalid XML in archive ({xml_file.name}): {exc}") from exc

                _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
                for xml_file in extracted_xmls:
                    shutil.copy2(xml_file, _CONFIG_DIR / xml_file.name)

            if decoded_credentials is not None:
                from atbcmder.core.credential_backup import merge_credentials
                num_pwds, num_tokens = merge_credentials(*decoded_credentials)
                credentials_summary["passwords_count"] = num_pwds
                credentials_summary["tokens_count"] = num_tokens
            self.load()
            return credentials_summary

    @staticmethod
    def write_xml(
        path: Path,
        data: dict[str, Any],
        *,
        with_meta: bool,
        app_version: str | None = None,
        root_tag: str = "CONFIG",
    ) -> None:
        """Serialise *data* to *path* as pretty-printed XML."""
        path.parent.mkdir(parents=True, exist_ok=True)
        root_elem = dict_to_xml(data, root_tag)
        version_str = app_version if app_version is not None else get_current_version()
        if version_str:
            root_elem.set("app_version", version_str)
        ET.indent(root_elem, space="  ")
        pretty_xml = to_xml_bytes(root_elem) + b"\n"
        if with_meta:
            from atbcmder import __version__, __app_name__
            meta = (
                f"  <!-- {__app_name__} {__version__} "
                f"exported {datetime.now().isoformat(timespec='seconds')} -->\n"
            ).encode("utf-8")
            first_newline = pretty_xml.index(b"\n") + 1
            pretty_xml = pretty_xml[:first_newline] + meta + pretty_xml[first_newline:]
        temp_path = path.with_suffix(f"{path.suffix}.tmp")
        try:
            with open(temp_path, "wb") as f:
                # C1-4 fix: restrict temp file to owner-only before writing config
                # data (which may contain API keys). Prevents other users on shared
                # systems from reading credentials during the write window.
                os.chmod(temp_path, 0o600)
                f.write(pretty_xml)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, path)
        except BaseException:
            # Never leave a partial ``.tmp`` (possibly holding secrets) behind.
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    _NO_DEFAULT = object()

    def get(self, *keys: str, default: Any = _NO_DEFAULT) -> Any:
        with self._lock:
            if not keys:
                return None if default is self._NO_DEFAULT else default

            # Case 1: Caller explicitly supplied default keyword argument
            if default is not self._NO_DEFAULT:
                # First check if the full key path is directly in self._data (e.g. "System/LastVersion")
                if len(keys) == 1 and keys[0] in self._data:
                    return self._data[keys[0]]

                # Otherwise traverse by keys
                parts: list[str] = []
                for k in keys:
                    if isinstance(k, str) and "/" in k:
                        parts.extend(k.split("/"))
                    else:
                        parts.append(k)

                node = self._data
                for p in parts:
                    if not isinstance(node, dict) or p not in node:
                        return default
                    node = node[p]
                return node

            # Case 2: No keyword default supplied. Check positional forms.
            if len(keys) == 1:
                k = keys[0]
                if k in self._data:
                    return self._data[k]
                if isinstance(k, str) and "/" in k:
                    parts = k.split("/")
                    node = self._data
                    for p in parts:
                        if not isinstance(node, dict) or p not in node:
                            return None
                        node = node[p]
                    return node
                return None

            if len(keys) == 2:
                k1, k2 = keys
                # Nested in self._data?
                if k1 in self._data:
                    if isinstance(self._data[k1], dict):
                        if k2 in self._data[k1]:
                            return self._data[k1][k2]
                    else:
                        # k1 was a flat key and matched, k2 was positional default
                        return self._data[k1]
                # Nested in _DEFAULTS?
                if k1 in _DEFAULTS and isinstance(_DEFAULTS[k1], dict) and k2 in _DEFAULTS[k1]:
                    return _DEFAULTS[k1][k2]
                # k1 not found, k2 is positional default
                return k2

            # len(keys) > 2
            node = self._data
            for p in keys:
                if not isinstance(node, dict) or p not in node:
                    return None
                node = node[p]
            return node

    def set(self, *keys_and_value: Any) -> None:
        """set('section', 'key', value)"""
        *keys, value = keys_and_value
        with self._lock:
            node = self._data
            for k in keys[:-1]:
                node = node.setdefault(k, {})
            node[keys[-1]] = value

    def update(self, overrides: dict[str, Any]) -> None:
        """Recursively update configuration with a dictionary of changes."""
        with self._lock:
            _deep_merge(self._data, overrides)

    @property
    def clipboard_service(self) -> Any:
        """Lazy-instantiated ClipboardService singleton access point."""
        if not hasattr(self, "_clipboard_service"):
            from atbcmder.core.clipboard_service import ClipboardService
            self._clipboard_service = ClipboardService()
        return self._clipboard_service



def _migrate_legacy_hotkeys(legacy: Any) -> bool:
    """Write a legacy ``{context: {key: command}}`` block to atbcmder_hotkeys.xml.

    Returns True when the legacy block may be dropped from atbcmder.xml: it was
    migrated, held nothing usable, or a standalone hotkey file already exists
    (which always wins). Returns False if writing failed, so the block is kept
    for a later attempt instead of being lost.
    """
    target = _CONFIG_DIR / "atbcmder_hotkeys.xml"
    if target.exists():
        return True
    if not isinstance(legacy, dict):
        return True
    contexts: dict[str, dict[str, str]] = {}
    for ctx, bindings in legacy.items():
        if not isinstance(ctx, str) or not isinstance(bindings, dict):
            continue
        clean = {
            str(key).strip(): ("" if cmd is None else str(cmd)).strip()
            for key, cmd in bindings.items()
            if str(key).strip()
        }
        if clean:
            contexts[ctx] = clean
    if not contexts:
        return True
    root = ET.Element("atbcmder_hotkeys", version="1.0", app_version=get_current_version())
    for ctx in sorted(contexts):
        ctx_elem = ET.SubElement(root, "context", name=ctx)
        for key in sorted(contexts[ctx]):
            ET.SubElement(ctx_elem, "shortcut", key=key, command=contexts[ctx][key])
    ET.indent(root, space="  ")
    tmp = target.with_suffix(".xml.tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(to_xml_bytes(root) + b"\n")
        os.replace(tmp, target)
    except OSError as exc:
        logger.error("Could not migrate legacy hotkeys to %s: %s", target, exc)
        return False
    logger.info("Migrated legacy hotkeys from atbcmder.xml to %s", target)
    return True


def config_directory() -> Path:
    return _CONFIG_DIR


def config_file_path() -> Path:
    return _CONFIG_FILE


def ensure_config_directory() -> Path:
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    os.environ[_CONFIG_PATH_ENV] = str(_CONFIG_DIR)
    return _CONFIG_DIR


def _deep_copy(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _deep_copy(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_deep_copy(v) for v in obj]
    return obj


def _deep_merge(base: dict, override: dict) -> None:
    for key, val in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(val, dict):
            _deep_merge(base[key], val)
        else:
            base[key] = val
