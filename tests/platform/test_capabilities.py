"""Platform capability layer: which features each OS offers (Linux port, epic #420)."""

from __future__ import annotations

import pytest

from atbcmder.platform import capabilities
from atbcmder.platform.capabilities import (
    ALL_FEATURES,
    feature_available,
    notify_feature_unavailable,
)

_LINUX_HIDDEN = (
    "system_clean",
    "app_uninstall",
    "finder_color_tags",
    "quicklook",
    "iwork_quicklook",
    "share_sheet",
    "airdrop",
    "app_sandbox",
    "storekit_licensing",
    "smb_mount",
    "spotlight_search",
)


def _no_udisks(_name: str) -> str | None:
    return None


def _udisks(name: str) -> str | None:
    return "/usr/bin/udisksctl" if name == "udisksctl" else None


@pytest.mark.parametrize("feature", sorted(ALL_FEATURES))
def test_every_feature_available_on_macos(feature: str) -> None:
    assert feature_available(feature, platform_name="darwin", which=_no_udisks) is True


@pytest.mark.parametrize("feature", _LINUX_HIDDEN)
def test_macos_only_features_hidden_on_linux(feature: str) -> None:
    assert feature_available(feature, platform_name="linux", which=_udisks) is False


def test_volume_eject_on_linux_follows_udisksctl() -> None:
    assert feature_available("volume_eject", platform_name="linux", which=_udisks) is True
    assert feature_available("volume_eject", platform_name="linux", which=_no_udisks) is False


def test_recent_changes_on_linux() -> None:
    assert feature_available("recent_changes", platform_name="linux") is True


def test_feature_list_is_complete() -> None:
    assert set(_LINUX_HIDDEN) | {"volume_eject", "recent_changes"} == set(ALL_FEATURES)


def test_unknown_feature_raises() -> None:
    with pytest.raises(ValueError):
        feature_available("quick_look", platform_name="darwin")


def test_notify_without_application_only_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(QApplication, "instance", staticmethod(lambda: None))
    notify_feature_unavailable(None, "AirDrop")  # must not raise


def test_notify_shows_translated_message(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    calls: list[tuple[object, str, str]] = []

    def fake_information(parent, title, text, *args, **kwargs):
        calls.append((parent, title, text))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "information", staticmethod(fake_information))
    notify_feature_unavailable(None, "AirDrop")
    assert calls == [(None, "Feature Unavailable", "AirDrop is not available on Linux.")]


def test_platform_flags_are_exclusive() -> None:
    assert not (capabilities.IS_MACOS and capabilities.IS_LINUX)


def test_is_packaged_build_detects_nuitka_marker_and_not_source_checkout(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr("sys.frozen", raising=False)
    assert capabilities.is_packaged_build(tmp_path, is_compiled=False) is False
    assert capabilities.is_packaged_build(tmp_path, is_compiled=True) is True
    (tmp_path / "install_source").write_text("deb\n", encoding="utf-8")
    assert capabilities.is_packaged_build(tmp_path, is_compiled=False) is True
