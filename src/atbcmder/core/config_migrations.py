"""Configuration migration registry and runner.

Handles versioned schema/setting migrations for configuration files.
"""

from typing import Any, Callable

# Registry mapping target_version tuple to migration function
_MIGRATION_REGISTRY: dict[tuple[int, ...], Callable[[dict[str, Any]], dict[str, Any]]] = {
    # e.g. (1, 1, 0): migrate_to_1_1_0
}

LEGACY_CDN_CHECK_URL = "https://storage.aitobox.com/@s/bNAshV6G/ATBCmder"
DEFAULT_GITHUB_MANIFEST_URL = "https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json"
DEFAULT_DOWNLOAD_PAGE_URL = "https://github.com/aitobox/ATBCmder/releases/latest"


def migrate_legacy_upgrade_urls(config_data: dict[str, Any]) -> bool:
    """Migrate the legacy default CDN ``upgrade.check_url`` to GitHub Releases + CDN fallback.

    Preserves custom user-configured update URLs untouched. Runs on every load and import
    regardless of app version; returns True when it modified ``config_data``.
    """
    upgrade = config_data.get("upgrade")
    if not isinstance(upgrade, dict):
        return False
    current_check = str(upgrade.get("check_url") or "").strip()
    if current_check != LEGACY_CDN_CHECK_URL:
        return False
    upgrade["check_url"] = DEFAULT_GITHUB_MANIFEST_URL
    if not str(upgrade.get("fallback_url") or "").strip():
        upgrade["fallback_url"] = LEGACY_CDN_CHECK_URL
    if not str(upgrade.get("download_page_url") or "").strip():
        upgrade["download_page_url"] = DEFAULT_DOWNLOAD_PAGE_URL
    return True


def migrate_legacy_theme(config_data: dict[str, Any]) -> bool:
    """Map the retired qdarktheme themes onto ``stylish`` with a forced appearance.

    ``ui/theme = dark`` becomes ``stylish`` + ``ui/appearance = dark`` (likewise ``light``).
    Runs on every load and import regardless of version; returns True when it changed data.
    """
    ui = config_data.get("ui")
    if not isinstance(ui, dict):
        return False
    theme = str(ui.get("theme") or "").strip().lower()
    if theme not in ("dark", "light"):
        return False
    ui["theme"] = "stylish"
    ui["appearance"] = theme
    return True


def _parse_version(version_str: str) -> tuple[int, ...]:
    """Parse a semantic version string into an integer tuple (major, minor, patch).

    Args:
        version_str: Version string (e.g. "1.0.0", "v1.2", "invalid").

    Returns:
        3-element integer tuple representing version, or (0, 0, 0) if invalid.
    """
    try:
        parts = [int(x) for x in version_str.replace("v", "").split(".")]
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts[:3])
    except (ValueError, AttributeError):
        return (0, 0, 0)


def run_migrations(config_data: dict[str, Any], loaded_version: str, current_version: str) -> dict[str, Any]:
    """Run all applicable migrations on config_data from loaded_version to current_version.

    Args:
        config_data: The configuration dictionary to migrate in-place / transform.
        loaded_version: Version of the saved configuration being loaded.
        current_version: Current application target version.

    Returns:
        The migrated configuration dictionary.
    """
    loaded = _parse_version(loaded_version)
    current = _parse_version(current_version)

    if loaded >= current:
        return config_data

    # Sort registry by target version
    sorted_migrations = sorted(_MIGRATION_REGISTRY.items(), key=lambda x: x[0])

    # Run migrations that are strictly greater than loaded, up to and including current
    for target_version, migration_func in sorted_migrations:
        if loaded < target_version <= current:
            config_data = migration_func(config_data)

    return config_data
