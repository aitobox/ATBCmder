"""Tests for upgrade manager core parsing and comparison logic."""

from atbcmder.core.upgrade_manager import (
    VersionInfo,
    compare_versions,
    parse_version_from_filename,
)


def test_version_info_dataclass():
    info = VersionInfo(
        version="1.2.3",
        download_url="https://example.com/ATBCmder-1.2.3.dmg",
        filename="ATBCmder-1.2.3.dmg",
    )
    assert info.version == "1.2.3"
    assert info.download_url == "https://example.com/ATBCmder-1.2.3.dmg"
    assert info.filename == "ATBCmder-1.2.3.dmg"


def test_parse_version():
    assert parse_version_from_filename("ATBCmder-1.2.3.dmg") == "1.2.3"
    assert parse_version_from_filename("ATBCmder_1.2.3_macOS.dmg") == "1.2.3"
    assert parse_version_from_filename("atbcmder-0.1.0-arm64.dmg") == "0.1.0"
    assert parse_version_from_filename("random_file.zip") is None
    assert parse_version_from_filename("ATBCmder-1.2.dmg") is None
    assert parse_version_from_filename("") is None


def test_compare_versions():
    assert compare_versions("1.2.3", "1.2.3") == 0
    assert compare_versions("1.2.4", "1.2.3") == 1
    assert compare_versions("1.2.3", "1.3.0") == -1
    assert compare_versions("2.0.0", "1.9.9") == 1
    assert compare_versions("1.2.3.1", "1.2.3") == 1
    assert compare_versions("1.2.3", "1.2.3.1") == -1
