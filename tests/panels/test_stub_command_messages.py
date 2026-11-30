"""Running a stub shows its translated description instead of the raw command ID."""
from __future__ import annotations

from atbcmder.core import i18n
from atbcmder.core.cmd_registry import command_display_name, get_registry, stub_command


def test_display_name_uses_the_registered_description() -> None:
    reg = get_registry()
    assert reg.get_info("cm_Benchmark").description == "Hash Benchmark"
    assert command_display_name("cm_Benchmark") == i18n.tr("Hash Benchmark")


def test_display_name_splits_raw_ids_without_a_translation() -> None:
    assert command_display_name("cm_SomeUnknownCommand_Two") == "Some Unknown Command Two"


def test_display_name_is_translated(monkeypatch) -> None:
    monkeypatch.setattr(i18n, "tr", lambda s: {"Hash Benchmark": "哈希基准测试"}.get(s, s))
    assert command_display_name("cm_Benchmark") == "哈希基准测试"


def test_stub_status_message_names_the_command_not_its_id() -> None:
    shown: list[str] = []
    get_registry().register_stub("cm_FakePlaceholder", description="Fake Placeholder")

    class _StatusBar:
        def showMessage(self, text: str, _timeout: int) -> None:
            shown.append(text)

    class _Host:
        def statusBar(self) -> _StatusBar:
            return _StatusBar()

        @stub_command
        def cmd_FakePlaceholder(self) -> None:
            pass

    try:
        _Host().cmd_FakePlaceholder()
    finally:
        get_registry()._commands.pop("cm_FakePlaceholder", None)

    assert shown == [i18n.safe_tr("%s is not yet implemented.", i18n.tr("Fake Placeholder"))]
    assert "cm_" not in shown[0]
