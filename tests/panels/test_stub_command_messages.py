"""Running a stub shows its translated description, and plugin dead ends stay hidden."""
from __future__ import annotations

from atbcmder.core import i18n
from atbcmder.core.cmd_registry import command_display_name, get_registry
from atbcmder.ui.main_window_config_commands import ConfigCommandsMixin


def test_display_name_uses_the_registered_description() -> None:
    reg = get_registry()
    assert reg.get_info("cm_ConfigPlugins").description == "Plugins configuration"
    assert command_display_name("cm_ConfigPlugins") == i18n.tr("Plugins configuration")


def test_display_name_splits_raw_ids_without_a_translation() -> None:
    assert command_display_name("cm_SomeUnknownCommand_Two") == "Some Unknown Command Two"


def test_display_name_is_translated(monkeypatch) -> None:
    monkeypatch.setattr(i18n, "tr", lambda s: {"Plugins configuration": "插件配置"}.get(s, s))
    assert command_display_name("cm_ConfigPlugins") == "插件配置"


def test_plugin_dead_ends_are_registered_as_stubs() -> None:
    reg = get_registry()
    for name in ("cm_AddPlugin", "cm_ConfigPlugins"):
        assert name in reg.list_stubs()
        assert reg.get_info(name).description
    assert getattr(ConfigCommandsMixin.cmd_AddPlugin, "_is_stub_command", False)
    assert getattr(ConfigCommandsMixin.cmd_ConfigPlugins, "_is_stub_command", False)


def test_stub_status_message_names_the_command_not_its_id() -> None:
    shown: list[str] = []

    class _StatusBar:
        def showMessage(self, text: str, _timeout: int) -> None:
            shown.append(text)

    class _Host(ConfigCommandsMixin):
        def statusBar(self) -> _StatusBar:
            return _StatusBar()

    _Host().cmd_AddPlugin()

    assert shown == [i18n.safe_tr("%s is not yet implemented.", i18n.tr("Add Plugin"))]
    assert "cm_" not in shown[0]
