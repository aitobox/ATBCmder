import json
from pathlib import Path

import pytest

import atbcmder.core.config as config_mod
from atbcmder.core.fav_tab_config import FavTabConfig


@pytest.fixture(autouse=True)
def mock_config_path(tmp_path: Path):
    orig_dir = config_mod._CONFIG_DIR
    config_mod._CONFIG_DIR = tmp_path

    # Reset singletons
    FavTabConfig._instance = None

    yield

    config_mod._CONFIG_DIR = orig_dir
    FavTabConfig._instance = None


def test_fav_tab_config_defaults():
    cfg = FavTabConfig()
    assert cfg.get_sets() == []
    assert cfg.get_last_loaded() == ""


def test_fav_tab_config_save_and_load():
    cfg = FavTabConfig()

    sample_sets = [
        {
            "name": "Test Set",
            "left_tabs": [{"path": "/tmp/left", "lock_mode": "normal"}],
            "right_tabs": [{"path": "/tmp/right", "lock_mode": "normal"}],
        }
    ]
    cfg.set_sets(sample_sets)
    cfg.set_last_loaded("Test Set")
    cfg.save()

    # Reset singleton and reload
    FavTabConfig._instance = None
    cfg2 = FavTabConfig()
    assert cfg2.get_last_loaded() == "Test Set"
    assert cfg2.get_sets() == sample_sets


def test_fav_tab_config_json_migration(tmp_path: Path):
    tabs_dir = tmp_path / "tabs"
    tabs_dir.mkdir(parents=True, exist_ok=True)
    legacy_json = tabs_dir / "LegacySet.json"
    legacy_json.write_text(
        json.dumps({"tabs": [{"path": "/home/user/code", "lock_mode": "normal"}]}),
        encoding="utf-8",
    )

    FavTabConfig._instance = None
    cfg = FavTabConfig()

    sets = cfg.get_sets()
    assert len(sets) == 1
    assert sets[0]["name"] == "LegacySet"
    assert sets[0]["left_tabs"] == [{"path": "/home/user/code", "lock_mode": "normal"}]
    assert sets[0]["right_tabs"] == []
    assert (tmp_path / "atbfavtab.xml").exists()
