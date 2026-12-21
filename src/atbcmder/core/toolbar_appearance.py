"""Lossless visual-default migration and read-only toolbar geometry."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Mapping


_DEFAULT_VISUAL_VERSION = 5
_DEFAULT_ICON_SIZE = 28
_DEFAULT_BAR_SIZE = 42


def _integer(value: Any, fallback: int) -> int:
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return fallback


def _boolean(value: Any) -> bool:
    return (isinstance(value, (bool, int, float)) and value == 1) or (isinstance(value, str) and value.strip().lower() in ("true", "1", "yes"))


def normalize_visual_config(raw: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    """Inspect persisted keys before defaults can hide their absence."""
    result = deepcopy(dict(raw))
    ui = result.get("ui", {})
    if not isinstance(ui, dict):
        ui = {}
    version = _integer(ui.get("default_visual_version"), 0)
    if version >= _DEFAULT_VISUAL_VERSION:
        return result, False
    toolbar = result.get("toolbar", {})
    if not isinstance(toolbar, dict):
        toolbar = {}
    explicit = _boolean(toolbar.get("custom_size_set"))
    absent = "icon_size" not in toolbar and "bar_size" not in toolbar
    sizes = (_integer(toolbar.get("icon_size"), -1), _integer(toolbar.get("bar_size"), -1))
    legacy = (
        sizes == (38, 42)
        or (version == 2 and sizes == (22, 36))
        or (version == 4 and sizes == (34, 42))
    )
    if not explicit and (absent or legacy):
        toolbar.update(icon_size=_DEFAULT_ICON_SIZE, bar_size=_DEFAULT_BAR_SIZE, custom_size_set=False)
    else:
        toolbar.setdefault("icon_size", 34 if version == 4 else 38)
        toolbar.setdefault("bar_size", _DEFAULT_BAR_SIZE)
        toolbar["custom_size_set"] = True
    ui["default_visual_version"] = _DEFAULT_VISUAL_VERSION
    result["ui"], result["toolbar"] = ui, toolbar
    return result, result != raw


@dataclass(frozen=True, slots=True)
class ToolbarMetrics:
    icon_size: int
    bar_size: int
    button_size: int
    height: int
    custom: bool


def resolve_toolbar_metrics(config: Mapping[str, Any], theme: str, *, captions: bool = False) -> ToolbarMetrics:
    toolbar, ui = config.get("toolbar", {}), config.get("ui", {})
    toolbar = toolbar if isinstance(toolbar, Mapping) else {}
    ui = ui if isinstance(ui, Mapping) else {}
    icon = max(8, min(128, _integer(toolbar.get("icon_size"), _DEFAULT_ICON_SIZE)))
    bar = max(8, min(128, _integer(toolbar.get("bar_size"), _DEFAULT_BAR_SIZE)))
    default = (not _boolean(toolbar.get("custom_size_set")) and
               _integer(ui.get("default_visual_version"), 0) == _DEFAULT_VISUAL_VERSION and (icon, bar) == (_DEFAULT_ICON_SIZE, _DEFAULT_BAR_SIZE))
    button = max(32, icon + 10, bar - 4)
    height = max(44, bar + 8, icon + 14)
    if captions:
        height = max(height, icon + max(30, _integer(ui.get("font_size"), 14) * 2 + 8))
    return ToolbarMetrics(icon, bar, button, height, not default)
