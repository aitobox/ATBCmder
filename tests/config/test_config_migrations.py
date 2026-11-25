"""Tests for config_migrations module."""

import pytest
from atbcmder.core.config_migrations import run_migrations, _parse_version, _MIGRATION_REGISTRY


def test_parse_version() -> None:
    assert _parse_version("1.0.0") == (1, 0, 0)
    assert _parse_version("1.2") == (1, 2, 0)
    assert _parse_version("invalid") == (0, 0, 0)


def test_run_migrations(monkeypatch: pytest.MonkeyPatch) -> None:
    # Mock registry
    def migrate_1_0_0_to_1_1_0(data: dict) -> dict:
        data["new_key"] = "added"
        return data

    def migrate_1_1_0_to_1_2_0(data: dict) -> dict:
        data["new_key_2"] = "added_2"
        return data

    monkeypatch.setattr(
        "atbcmder.core.config_migrations._MIGRATION_REGISTRY",
        {
            (1, 1, 0): migrate_1_0_0_to_1_1_0,
            (1, 2, 0): migrate_1_1_0_to_1_2_0,
        },
    )

    # Test full upgrade
    data: dict = {}
    migrated = run_migrations(data, "1.0.0", "1.2.0")
    assert migrated["new_key"] == "added"
    assert migrated["new_key_2"] == "added_2"

    # Test partial upgrade
    data2: dict = {}
    migrated2 = run_migrations(data2, "1.1.0", "1.2.0")
    assert "new_key" not in migrated2
    assert migrated2["new_key_2"] == "added_2"

    # Test no upgrade needed
    data3: dict = {}
    migrated3 = run_migrations(data3, "1.2.0", "1.2.0")
    assert not migrated3
