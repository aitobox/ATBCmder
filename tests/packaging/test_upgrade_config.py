"""Tests for upgrade configuration defaults and legacy CDN URL migration."""

from atbcmder.core.config import _DEFAULTS
from atbcmder.core.config_migrations import (
    DEFAULT_DOWNLOAD_PAGE_URL,
    DEFAULT_GITHUB_MANIFEST_URL,
    LEGACY_CDN_CHECK_URL,
    migrate_legacy_upgrade_urls,
)


def test_upgrade_config_defaults():
    assert "upgrade" in _DEFAULTS
    assert _DEFAULTS["upgrade"]["check_url"] == DEFAULT_GITHUB_MANIFEST_URL
    assert _DEFAULTS["upgrade"]["fallback_url"] == LEGACY_CDN_CHECK_URL
    assert _DEFAULTS["upgrade"]["download_page_url"] == DEFAULT_DOWNLOAD_PAGE_URL
    assert _DEFAULTS["upgrade"]["download_dir"] == ""
    assert _DEFAULTS["upgrade"]["auto_check_on_startup"] is False


def test_migrate_legacy_upgrade_urls_upgrades_old_default_cdn():
    cfg = {
        "upgrade": {
            "check_url": LEGACY_CDN_CHECK_URL,
            "download_dir": "",
        }
    }
    assert migrate_legacy_upgrade_urls(cfg) is True
    assert cfg["upgrade"]["check_url"] == DEFAULT_GITHUB_MANIFEST_URL
    assert cfg["upgrade"]["fallback_url"] == LEGACY_CDN_CHECK_URL
    assert cfg["upgrade"]["download_page_url"] == DEFAULT_DOWNLOAD_PAGE_URL


def test_migrate_legacy_upgrade_urls_preserves_custom_url():
    cfg = {
        "upgrade": {
            "check_url": "https://mirror.example.com/atbcmder",
            "fallback_url": "",
        }
    }
    assert migrate_legacy_upgrade_urls(cfg) is False
    assert cfg["upgrade"]["check_url"] == "https://mirror.example.com/atbcmder"
    assert cfg["upgrade"]["fallback_url"] == ""
