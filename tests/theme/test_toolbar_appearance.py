"""Raw visual migrations are independent of app version and preserve custom data."""
from copy import deepcopy
import pytest
from atbcmder.core.toolbar_appearance import normalize_visual_config, resolve_toolbar_metrics
from atbcmder.core.config import Config


@pytest.mark.parametrize("toolbar", [{}, {"icon_size": 38, "bar_size": 42}, {"icon_size": "38", "bar_size": "42", "custom_size_set": "false"}])
def test_visual_migration_defaults(toolbar):
    raw = {"toolbar": toolbar, "ui": {"font_size": 18}}
    original = deepcopy(raw)
    updated, changed = normalize_visual_config(raw)
    assert changed
    assert raw == original
    assert updated["ui"]["font_size"] == 18
    assert resolve_toolbar_metrics(updated, "stylish").icon_size == 28
    assert resolve_toolbar_metrics(updated, "classic").icon_size == 28
    assert normalize_visual_config(updated)[1] is False


@pytest.mark.parametrize("toolbar", [{"icon_size": 16, "bar_size": 20, "custom_size_set": "true"}, {"icon_size": 17, "bar_size": 31}, {"icon_size": 38, "bar_size": 42, "custom_size_set": True}])
def test_visual_migration_raw_import_and_custom_roundtrip(tmp_path, toolbar):
    definitions = [{"name": "main", "items": []}, {"name": "middle", "items": [{"item_type": "menu", "children": [{"command_id": "/bin/tool", "command_args": "--keep value", "icon_name": "/tmp/custom.png"}]}]}]
    raw = {"toolbar": toolbar, "ui": {"font_size": 18, "toolbars": definitions}}
    updated, _ = normalize_visual_config(raw)
    for theme in ("stylish", "classic"):
        metrics = resolve_toolbar_metrics(updated, theme)
        assert metrics.icon_size == int(toolbar["icon_size"])
        assert metrics.bar_size == int(toolbar["bar_size"])
    path = tmp_path / "import.xml"
    from atbcmder.core.version_manager import get_current_version
    Config.write_xml(path, raw, with_meta=False, app_version=get_current_version())
    cfg = Config()
    cfg.import_from(path)
    assert cfg.get("ui", "toolbars") == definitions
    assert cfg.get("toolbar", "icon_size") == int(toolbar["icon_size"])
    cfg.load()
    assert cfg.get("ui", "toolbars") == definitions


def test_future_visual_version_not_downgraded():
    raw = {"ui": {"default_visual_version": 9}, "toolbar": {"icon_size": 38, "bar_size": 42}}
    assert normalize_visual_config(raw) == (raw, False)


def test_migration_save_failure_keeps_original_xml(tmp_path, monkeypatch):
    import atbcmder.core.config as module
    cfg = Config()
    module._CONFIG_FILE.write_text('<ATBCmder><toolbar><icon_size Value="38"/><bar_size Value="42"/></toolbar></ATBCmder>')
    before = module._CONFIG_FILE.read_bytes()
    monkeypatch.setattr(Config, "write_xml", staticmethod(lambda *a, **kw: (_ for _ in ()).throw(OSError("read-only"))))
    cfg.load()
    assert cfg.get("toolbar", "icon_size") == 28
    assert module._CONFIG_FILE.read_bytes() == before


def test_first_launch_template_allows_stylish_defaults():
    from atbcmder.main import _initialize_configuration
    cfg = _initialize_configuration()
    assert cfg.get("ui", "default_visual_version") == 5
    assert not any(tb["name"] == "main" for tb in cfg.get("ui", "toolbars", default=[]))


def test_unedited_settings_page_does_not_mark_default_custom(qtbot):
    from atbcmder.ui.options.page_toolbar import ToolbarOptionsPage
    cfg = Config()
    page = ToolbarOptionsPage()
    qtbot.addWidget(page)
    assert page.icon_slider.value() == 28
    page.save_settings()
    assert cfg.get("toolbar", "custom_size_set") is False
    page.icon_slider.setValue(16)
    page.save_settings()
    assert cfg.get("toolbar", "custom_size_set") is True


def test_partial_legacy_custom_sizes_keep_old_missing_dimension():
    updated, _ = normalize_visual_config({"toolbar": {"icon_size": 17}})
    metrics = resolve_toolbar_metrics(updated, "stylish")
    assert (metrics.icon_size, metrics.bar_size) == (17, 42)
    updated, _ = normalize_visual_config({"toolbar": {"bar_size": 31}})
    metrics = resolve_toolbar_metrics(updated, "stylish")
    assert (metrics.icon_size, metrics.bar_size) == (38, 31)


@pytest.mark.parametrize(
    "toolbar",
    [
        {"icon_size": 34, "bar_size": 42},
        {"icon_size": "34", "bar_size": "42", "custom_size_set": "false"},
    ],
)
def test_v4_default_migrates_to_v5(toolbar):
    raw = {"ui": {"default_visual_version": 4}, "toolbar": toolbar}
    updated, changed = normalize_visual_config(raw)
    assert changed is True
    assert updated["ui"]["default_visual_version"] == 5
    assert updated["toolbar"]["custom_size_set"] is False
    metrics = resolve_toolbar_metrics(updated, "stylish")
    assert (metrics.icon_size, metrics.bar_size, metrics.button_size, metrics.height, metrics.custom) == (28, 42, 38, 50, False)
    assert normalize_visual_config(updated)[1] is False


def test_v4_explicit_custom_size_preserved():
    raw = {"ui": {"default_visual_version": 4}, "toolbar": {"icon_size": 34, "bar_size": 42, "custom_size_set": True}}
    updated, changed = normalize_visual_config(raw)
    assert changed is True
    assert updated["ui"]["default_visual_version"] == 5
    assert updated["toolbar"]["custom_size_set"] is True
    metrics = resolve_toolbar_metrics(updated, "stylish")
    assert (metrics.icon_size, metrics.bar_size, metrics.custom) == (34, 42, True)


def test_v4_partial_custom_size_keeps_v4_missing_icon():
    raw = {"ui": {"default_visual_version": 4}, "toolbar": {"bar_size": 31}}
    updated, changed = normalize_visual_config(raw)
    assert changed is True
    assert updated["ui"]["default_visual_version"] == 5
    assert updated["toolbar"]["custom_size_set"] is True
    metrics = resolve_toolbar_metrics(updated, "stylish")
    assert (metrics.icon_size, metrics.bar_size, metrics.custom) == (34, 31, True)
