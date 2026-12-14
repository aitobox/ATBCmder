"""First-run defaults, hotkeys and terminal keys on Linux (#424)."""

from __future__ import annotations

from pathlib import Path

import defusedxml.ElementTree as ET
import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from atbcmder.core import config as cfg_mod
from atbcmder.core.config import Config
from atbcmder.core.fav_tab_config import FavTabConfig
from atbcmder.core.hotkeys import HotkeyManager, apply_linux_default_overrides
from atbcmder.core.hotlist_config import HotlistConfig
from atbcmder.platform import linux_defaults
from atbcmder.platform.linux_defaults import LINUX_FAVTAB_SET_NAME, monospace_family


@pytest.fixture
def linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "linux")


@pytest.fixture
def fresh_config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A config directory with no files, as on first launch."""
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    monkeypatch.setattr(FavTabConfig, "_instance", None, raising=False)
    Config._instance = None
    HotlistConfig._reset_instance()
    return tmp_path


def test_linux_first_run_uses_home_and_monospace_font(linux, fresh_config_dir: Path, qapp) -> None:
    from atbcmder.main import _initialize_configuration

    cfg = _initialize_configuration()
    home = str(Path.home())
    assert cfg.get("panels", "left_path") == home
    assert cfg.get("panels", "right_path") == home
    assert cfg.get("viewer", "font_name") != "Menlo"
    assert cfg.get("editor", "font_name") == cfg.get("viewer", "font_name")
    assert cfg.get("hotlist") is None
    text = (fresh_config_dir / "atbcmder.xml").read_text(encoding="utf-8")
    assert "/Volumes" not in text
    assert "/System/Volumes" not in text


def test_macos_first_run_keeps_bundled_defaults(fresh_config_dir: Path, monkeypatch) -> None:
    monkeypatch.setattr("sys.platform", "darwin")
    from atbcmder.main import _initialize_configuration

    cfg = _initialize_configuration()
    assert cfg.get("panels", "left_path") == "/Volumes"
    assert cfg.get("viewer", "font_name") == "Menlo"


def test_existing_linux_config_is_left_alone(linux, fresh_config_dir: Path) -> None:
    from atbcmder.main import _initialize_configuration

    cfg = Config()
    cfg.set("panels", "left_path", "/srv/data")
    cfg.save()
    Config._instance = None
    assert _initialize_configuration().get("panels", "left_path") == "/srv/data"


def test_linux_first_run_seeds_linux_hotlist(linux, fresh_config_dir: Path) -> None:
    from atbcmder.main import _initialize_configuration, _initialize_hotlist_config

    _initialize_configuration()
    _initialize_hotlist_config()
    paths = [item["path"] for item in HotlistConfig().get("hotlist", "items")]
    for expected in ("~/", "~/Desktop", "~/Downloads", "~/Documents", "/home", "/media", "/mnt", "/tmp"):
        assert expected in paths
    joined = " ".join(paths)
    assert "Library" not in joined
    assert "/System/Volumes" not in joined
    assert "/Applications" not in joined


def test_linux_first_run_seeds_linux_favorite_tabs(linux, fresh_config_dir: Path) -> None:
    from atbcmder.main import _initialize_favtab_config

    _initialize_favtab_config()
    root = ET.parse(fresh_config_dir / "atbfavtab.xml").getroot()
    assert root.find("last_loaded").get("Value") == LINUX_FAVTAB_SET_NAME
    xml = (fresh_config_dir / "atbfavtab.xml").read_text(encoding="utf-8")
    assert "/Volumes" not in xml
    assert "CloudStorage" not in xml
    assert "/media" in xml


def test_monospace_family_prefers_installed_linux_font(qapp, monkeypatch) -> None:
    monkeypatch.setattr(
        "PySide6.QtGui.QFontDatabase.families", staticmethod(lambda *a: ["Cantarell", "DejaVu Sans Mono"])
    )
    assert monospace_family("linux") == "DejaVu Sans Mono"
    assert monospace_family("darwin") == "Menlo"


def test_monospace_family_without_qt_app_uses_fontconfig_alias(monkeypatch) -> None:
    monkeypatch.setattr("PySide6.QtGui.QGuiApplication.instance", staticmethod(lambda: None))
    assert linux_defaults.monospace_family("linux") == "Monospace"


def test_linux_default_hotkeys_avoid_super_key(linux) -> None:
    main = HotkeyManager.get_default_bindings()["Main"]
    assert not [key for key in main if key.startswith("Meta+")]
    assert main["Ctrl+Q"] == "cm_QuickView"
    assert main["Alt+X"] == "cm_Exit"
    assert main["Ctrl+Shift+Q"] == "cm_Exit"
    for dropped in ("Meta+Q", "Meta+Shift+F12", "Meta+Shift+M", "Meta+Shift+U"):
        assert dropped not in main


def test_macos_default_hotkeys_unchanged(monkeypatch) -> None:
    monkeypatch.setattr("sys.platform", "darwin")
    main = HotkeyManager.get_default_bindings()["Main"]
    assert main["Meta+Q"] == "cm_QuickView"
    assert main["Ctrl+Q"] == "cm_Exit"


def test_linux_override_keeps_user_taken_ctrl_keys() -> None:
    defaults = {"Main": {"Meta+Shift+F12": "cm_CompareFiles", "Ctrl+Shift+F12": "cm_Other"}}
    apply_linux_default_overrides(defaults)
    assert defaults["Main"] == {"Ctrl+Shift+F12": "cm_Other"}


@pytest.mark.parametrize("key", [Qt.Key.Key_C, Qt.Key.Key_D, Qt.Key.Key_L, Qt.Key.Key_U, Qt.Key.Key_W, Qt.Key.Key_R])
def test_linux_terminal_keeps_ctrl_keys_from_window_shortcuts(linux, qtbot, key) -> None:
    from atbcmder.ui.terminal_widget import TerminalDisplay

    display = TerminalDisplay()
    qtbot.addWidget(display)
    event = QKeyEvent(QEvent.Type.ShortcutOverride, key, Qt.KeyboardModifier.ControlModifier)
    assert display.event(event) is True
    assert event.isAccepted()


def test_linux_terminal_leaves_toggle_shortcut_to_window(linux, qtbot) -> None:
    from atbcmder.ui.terminal_widget import terminal_owns_shortcut

    toggle = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier)
    plain = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_F5, Qt.KeyboardModifier.NoModifier)
    assert terminal_owns_shortcut(toggle) is False
    assert terminal_owns_shortcut(plain) is False


def test_macos_terminal_does_not_claim_ctrl_keys(monkeypatch) -> None:
    from atbcmder.ui.terminal_widget import terminal_owns_shortcut

    monkeypatch.setattr("sys.platform", "darwin")
    event = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert terminal_owns_shortcut(event) is False


def test_linux_terminal_sends_control_characters(linux, qtbot) -> None:
    from atbcmder.ui.terminal_widget import TerminalDisplay

    display = TerminalDisplay()
    qtbot.addWidget(display)
    sent: list[str] = []
    display.input_submitted.connect(sent.append)
    display.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier))
    assert sent == ["\x04"]


def test_wayland_session_skips_global_hotkeys() -> None:
    from atbcmder.ui.main_window_hotkeys import _linux_global_hotkeys_unsupported

    assert _linux_global_hotkeys_unsupported({"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"})
    assert _linux_global_hotkeys_unsupported({"WAYLAND_DISPLAY": "wayland-0"})
    assert _linux_global_hotkeys_unsupported({})
    assert not _linux_global_hotkeys_unsupported({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"})


def test_pynput_display_error_disables_hotkeys_once(linux, monkeypatch, caplog) -> None:
    import builtins

    from atbcmder.ui import main_window_hotkeys as hk

    monkeypatch.setattr(hk, "_linux_global_hotkeys_unsupported", lambda: False)
    monkeypatch.setattr(hk, "_WARNED", set())
    real_import = builtins.__import__

    def failing_import(name, *args, **kwargs):
        if name.startswith("pynput"):
            raise RuntimeError("Can't connect to display")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", failing_import)
    hk._load_pynput_hotkeys.cache_clear()
    try:
        assert hk._load_pynput_hotkeys() is None
        hk._load_pynput_hotkeys.cache_clear()
        assert hk._load_pynput_hotkeys() is None
    finally:
        hk._load_pynput_hotkeys.cache_clear()
    assert len([r for r in caplog.records if "listener disabled" in r.getMessage()]) == 1
