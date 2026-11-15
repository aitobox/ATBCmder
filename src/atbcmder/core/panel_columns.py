"""User-configurable file panel columns: order and visibility (issue #237).

The Name column is never configurable: it is always visible and pinned first.
Path (flat view) and Tag (macOS colour tags) manage their own visibility and
are not part of the user layout either.
"""
from __future__ import annotations

from typing import Any

CONFIGURABLE_COLUMNS: tuple[str, ...] = ("ext", "size", "modified", "permissions", "owner")
DEFAULT_ORDER: list[str] = list(CONFIGURABLE_COLUMNS)
DEFAULT_VISIBLE: dict[str, bool] = {key: True for key in CONFIGURABLE_COLUMNS}

ORDER_KEY = "panel_column_order"
VISIBLE_KEY = "panel_column_visible"


def normalize_order(raw: Any) -> list[str]:
    """Return a complete, duplicate-free column order.

    Unknown keys are dropped and any configurable column missing from *raw*
    is appended in default order, so a hand-edited config can never lose one.
    """
    order: list[str] = []
    if isinstance(raw, (list, tuple)):
        for key in raw:
            if key in CONFIGURABLE_COLUMNS and key not in order:
                order.append(key)
    order.extend(key for key in DEFAULT_ORDER if key not in order)
    return order


def normalize_visible(raw: Any) -> dict[str, bool]:
    """Return visibility for every configurable column (missing keys -> visible)."""
    visible = dict(DEFAULT_VISIBLE)
    if isinstance(raw, dict):
        for key in CONFIGURABLE_COLUMNS:
            value = raw.get(key)
            if isinstance(value, bool):
                visible[key] = value
    return visible


def load_column_config(cfg: Any) -> tuple[list[str], dict[str, bool]]:
    """Read and normalize the column layout from a ``Config`` instance."""
    order = normalize_order(cfg.get("view", ORDER_KEY, default=DEFAULT_ORDER))
    visible = normalize_visible(cfg.get("view", VISIBLE_KEY, default=DEFAULT_VISIBLE))
    return order, visible
