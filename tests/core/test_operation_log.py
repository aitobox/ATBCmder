"""Tests for Double Commander compatible operation logging."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from atbcmder.core.config import Config, resolve_config_directory
from atbcmder.core.operation_log import (
    LogCategory,
    LogStatus,
    actual_log_path,
    log_operation,
    write_log,
)


@pytest.fixture(autouse=True)
def _isolate_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    import atbcmder.core.config as config_module

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    Config._instance = None
    yield
    Config._instance = None


def _enable_log(path: str) -> Config:
    cfg = Config()
    cfg.set("log", "enabled", True)
    cfg.set("log", "filename", path)
    return cfg


def test_log_defaults_match_double_commander_with_renamed_file() -> None:
    cfg = Config()
    assert cfg.get("log", "enabled") is True
    assert cfg.get("log", "filename") == "%ATBCMDER_CONFIG_PATH%/atbcmder.log"
    assert cfg.get("log", "include_date") is False
    assert cfg.get("log", "file_count") == 0
    assert cfg.get("log", "rotation_enabled") is True
    assert cfg.get("log", "rotation_size_mb") == 10
    assert cfg.get("log", "rotation_file_count") == 5
    assert cfg.get("log", "copy_move_link") is True
    assert cfg.get("log", "delete") is True
    assert cfg.get("log", "directory_operations") is True
    assert cfg.get("log", "pack_unpack") is True
    assert cfg.get("log", "filesystem_plugins") is True
    assert cfg.get("log", "start_shutdown") is True
    assert cfg.get("log", "command_line_execution") is True
    assert cfg.get("log", "success") is True
    assert cfg.get("log", "errors") is True
    assert cfg.get("log", "information") is True


def test_disabled_log_does_not_create_file(tmp_path: Path) -> None:
    path = tmp_path / "disabled.log"
    Config().set("log", "enabled", False)
    Config().set("log", "filename", str(path))
    assert write_log("Program start") is False
    assert not path.exists()


def test_operation_log_writes_timestamp_and_original_prefix(tmp_path: Path) -> None:
    path = tmp_path / "atbcmder.log"
    _enable_log(str(path))
    moment = datetime(2026, 7, 16, 10, 11, 12)

    assert write_log(
        "Copy file /source -> /target",
        categories=[LogCategory.COPY_MOVE_LINK],
        status=LogStatus.SUCCESS,
        add_status_prefix=True,
        now=moment,
    )

    assert path.read_text(encoding="utf-8") == (
        f"{moment.strftime('%x %X')} Done: Copy file /source -> /target\n"
    )


def test_operation_requires_every_category_and_status(tmp_path: Path) -> None:
    path = tmp_path / "atbcmder.log"
    cfg = _enable_log(str(path))
    cfg.set("log", "directory_operations", False)

    assert not log_operation(
        "Remove directory /tmp/example",
        [LogCategory.DELETE, LogCategory.DIRECTORY_OPERATIONS],
        LogStatus.SUCCESS,
    )
    assert not path.exists()

    cfg.set("log", "directory_operations", True)
    cfg.set("log", "success", False)
    assert not log_operation(
        "Remove directory /tmp/example",
        [LogCategory.DELETE, LogCategory.DIRECTORY_OPERATIONS],
        LogStatus.SUCCESS,
    )
    assert not path.exists()

    cfg.set("log", "success", True)
    assert log_operation(
        "Remove directory /tmp/example",
        [LogCategory.DELETE, LogCategory.DIRECTORY_OPERATIONS],
        LogStatus.SUCCESS,
    )
    assert "Done: Remove directory /tmp/example" in path.read_text(encoding="utf-8")


def test_start_shutdown_ignores_information_status_like_original(tmp_path: Path) -> None:
    path = tmp_path / "atbcmder.log"
    cfg = _enable_log(str(path))
    cfg.set("log", "information", False)

    assert write_log(
        "Program start (user/host)",
        categories=[LogCategory.START_SHUTDOWN],
        status=LogStatus.INFORMATION,
        respect_status_filter=False,
    )
    assert "Program start (user/host)" in path.read_text(encoding="utf-8")


def test_actual_log_path_expands_config_macro_and_date(tmp_path: Path) -> None:
    cfg = Config()
    cfg.set("log", "filename", "%ATMCMDER_CONFIG_PATH%/atbcmder.log")
    cfg.set("log", "include_date", True)

    path = actual_log_path(now=datetime(2026, 7, 16), config=cfg)
    assert path == tmp_path / "atbcmder_2026-07-16.log"


def test_macos_default_config_path_sets_environment(tmp_path: Path) -> None:
    environment: dict[str, str] = {}
    path = resolve_config_directory(
        environment,
        platform_name="darwin",
        home=tmp_path,
    )

    expected = tmp_path / "Library" / "Preferences" / "atbcmder"
    assert path == expected
    assert environment["ATMCMDER_CONFIG_PATH"] == str(expected)


def test_explicit_config_environment_path_takes_precedence(tmp_path: Path) -> None:
    custom_path = tmp_path / "custom-config"
    environment = {"ATMCMDER_CONFIG_PATH": str(custom_path)}

    path = resolve_config_directory(
        environment,
        platform_name="darwin",
        home=tmp_path / "unused-home",
    )

    assert path == custom_path
    assert environment["ATMCMDER_CONFIG_PATH"] == str(custom_path)


def test_date_log_rotation_keeps_configured_count(tmp_path: Path) -> None:
    cfg = _enable_log(str(tmp_path / "atbcmder.log"))
    cfg.set("log", "include_date", True)
    cfg.set("log", "file_count", 2)
    (tmp_path / "atbcmder_2026-07-13.log").write_text("old", encoding="utf-8")
    (tmp_path / "atbcmder_2026-07-14.log").write_text("old", encoding="utf-8")

    assert write_log("Program start", now=datetime(2026, 7, 16))

    names = sorted(path.name for path in tmp_path.glob("atbcmder_*.log"))
    assert names == ["atbcmder_2026-07-14.log", "atbcmder_2026-07-16.log"]


def test_size_rotation_keeps_current_file_and_numbered_history(tmp_path: Path) -> None:
    log_path = tmp_path / "atbcmder.log"
    cfg = _enable_log(str(log_path))
    cfg.set("log", "rotation_enabled", True)
    cfg.set("log", "rotation_size_mb", 1)
    cfg.set("log", "rotation_file_count", 3)
    threshold = 1024 * 1024
    (tmp_path / "atbcmder.log.9").write_text("stale", encoding="utf-8")

    log_path.write_bytes(b"A" * threshold)
    assert write_log("first rotation")
    log_path.write_bytes(b"B" * threshold)
    assert write_log("second rotation")
    log_path.write_bytes(b"C" * threshold)
    assert write_log("third rotation")

    assert "third rotation" in log_path.read_text(encoding="utf-8")
    assert (tmp_path / "atbcmder.log.1").read_bytes()[:1] == b"C"
    assert (tmp_path / "atbcmder.log.2").read_bytes()[:1] == b"B"
    assert not (tmp_path / "atbcmder.log.3").exists()
    assert not (tmp_path / "atbcmder.log.9").exists()
    assert len(list(tmp_path.glob("atbcmder.log*"))) == 3


def test_size_rotation_count_one_retains_only_current_file(tmp_path: Path) -> None:
    log_path = tmp_path / "atbcmder.log"
    cfg = _enable_log(str(log_path))
    cfg.set("log", "rotation_enabled", True)
    cfg.set("log", "rotation_size_mb", 1)
    cfg.set("log", "rotation_file_count", 1)
    log_path.write_bytes(b"A" * (1024 * 1024))

    assert write_log("new current file")

    assert "new current file" in log_path.read_text(encoding="utf-8")
    assert not (tmp_path / "atbcmder.log.1").exists()


def test_disabled_size_rotation_continues_appending(tmp_path: Path) -> None:
    log_path = tmp_path / "atbcmder.log"
    cfg = _enable_log(str(log_path))
    cfg.set("log", "rotation_enabled", False)
    cfg.set("log", "rotation_size_mb", 1)
    log_path.write_bytes(b"A" * (1024 * 1024))

    assert write_log("rotation disabled")

    assert log_path.stat().st_size > 1024 * 1024
    assert not (tmp_path / "atbcmder.log.1").exists()


def test_rotation_limit_is_enforced_before_size_threshold(tmp_path: Path) -> None:
    log_path = tmp_path / "atbcmder.log"
    cfg = _enable_log(str(log_path))
    cfg.set("log", "rotation_enabled", True)
    cfg.set("log", "rotation_size_mb", 10)
    cfg.set("log", "rotation_file_count", 3)
    log_path.write_text("current", encoding="utf-8")
    for index in range(1, 7):
        (tmp_path / f"atbcmder.log.{index}").write_text(
            str(index),
            encoding="utf-8",
        )

    assert write_log("enforce retention")

    assert (tmp_path / "atbcmder.log.1").exists()
    assert (tmp_path / "atbcmder.log.2").exists()
    assert not (tmp_path / "atbcmder.log.3").exists()
    assert len(list(tmp_path.glob("atbcmder.log*"))) == 3


def test_file_workers_and_helpers_write_operation_entries(tmp_path: Path) -> None:
    from atbcmder.core.file_ops import (
        CopyMoveWorker,
        DeleteWorker,
        make_directory,
        rename_file,
    )

    log_path = tmp_path / "atbcmder.log"
    _enable_log(str(log_path))
    source_dir = tmp_path / "source"
    target_dir = tmp_path / "target"
    source_dir.mkdir()
    target_dir.mkdir()
    source = source_dir / "example.txt"
    source.write_text("content", encoding="utf-8")

    CopyMoveWorker([str(source)], str(target_dir)).run()
    copied = target_dir / source.name
    renamed = target_dir / "renamed.txt"
    assert rename_file(str(copied), str(renamed)).success
    created_dir = target_dir / "created"
    assert make_directory(str(created_dir)).success
    DeleteWorker([str(renamed), str(created_dir)], use_trash=False).run()

    content = log_path.read_text(encoding="utf-8")
    assert f"Done: Copy file {source} -> {copied}" in content
    assert f"Done: Move file {copied} -> {renamed}" in content
    assert f"Done: Create directory {created_dir}" in content
    assert f"Done: Delete file {renamed}" in content
    assert f"Done: Remove directory {created_dir}" in content


def test_archive_workers_write_pack_and_unpack_entries(tmp_path: Path) -> None:
    from atbcmder.ui.archive_dlg import ExtractWorker, PackWorker

    log_path = tmp_path / "atbcmder.log"
    _enable_log(str(log_path))
    source = tmp_path / "example.txt"
    source.write_text("archive content", encoding="utf-8")
    archive = tmp_path / "example.zip"
    extract_dir = tmp_path / "extracted"
    extract_dir.mkdir()

    PackWorker([str(source)], str(archive)).run()
    ExtractWorker(str(archive), str(extract_dir)).run()

    content = log_path.read_text(encoding="utf-8")
    assert f"Done: Pack to file {archive}" in content
    assert f"Done: Extract file {archive} -> {extract_dir}" in content
    assert (extract_dir / source.name).read_text(encoding="utf-8") == "archive content"


def test_log_page_dependencies_and_save(qtbot: Any, tmp_path: Path) -> None:
    from atbcmder.ui.options.page_log import LogPage

    page = LogPage()
    qtbot.addWidget(page)
    assert page._filename_edit.text() == "%ATBCMDER_CONFIG_PATH%/atbcmder.log"
    assert page._enabled_check.isChecked()
    assert page._include_date_check.isEnabled()
    assert not page._file_count_check.isEnabled()
    assert not page._file_count_spin.isEnabled()

    page._include_date_check.setChecked(True)
    assert page._file_count_check.isEnabled()
    assert page._file_count_spin.isEnabled()

    assert page._rotation_check.isChecked()
    assert page._rotation_size_spin.value() == 10
    assert page._rotation_count_spin.value() == 5
    assert page._rotation_size_spin.isEnabled()
    assert page._rotation_count_spin.isEnabled()
    page._rotation_check.setChecked(False)
    assert not page._rotation_size_spin.isEnabled()
    assert not page._rotation_count_spin.isEnabled()
    page._rotation_check.setChecked(True)

    page._file_count_check.setChecked(True)
    assert page._file_count_spin.value() == 7
    page._file_count_check.setChecked(False)
    assert page._file_count_spin.value() == 0

    log_path = tmp_path / "custom.log"
    page._filename_edit.setText(str(log_path))
    page._file_count_check.setChecked(True)
    page._success_check.setChecked(False)
    page._rotation_size_spin.setValue(2)
    page._rotation_count_spin.setValue(3)
    page.save_settings()

    cfg = Config()
    assert cfg.get("log", "enabled") is True
    assert cfg.get("log", "include_date") is True
    assert cfg.get("log", "file_count") == 7
    assert cfg.get("log", "filename") == str(log_path)
    assert cfg.get("log", "success") is False
    assert cfg.get("log", "rotation_enabled") is True
    assert cfg.get("log", "rotation_size_mb") == 2
    assert cfg.get("log", "rotation_file_count") == 3


def test_options_dialog_registers_log_page_and_apply_does_not_close(
    qtbot: Any,
) -> None:
    from PySide6.QtWidgets import QDialog

    from unittest.mock import patch
    from atbcmder.ui.options.options_dialog import OptionsDialog

    with patch("atbcmder.core.hotkeys.HotkeyManager.save_user_hotkeys"):
        dialog = OptionsDialog()
        qtbot.addWidget(dialog)
        assert "Log" in dialog._get_page_titles()
        dialog.log_page._enabled_check.setChecked(True)
        dialog._on_apply()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert Config().get("log", "enabled") is True


def test_setup_app_logging_records_errors_and_excepthook(tmp_path: Path) -> None:
    import logging
    import sys
    from atbcmder.core.operation_log import setup_app_logging, ATBCmderLogHandler

    log_path = tmp_path / "atbcmder.log"
    _enable_log(str(log_path))

    # Remove existing handler if any to re-bind
    root_logger = logging.getLogger()
    root_logger.handlers = [h for h in root_logger.handlers if not isinstance(h, ATBCmderLogHandler)]

    original_excepthook = sys.excepthook
    try:
        setup_app_logging()

        logger = logging.getLogger("test_module")
        logger.error("Test error logging")

        assert log_path.exists()
        content = log_path.read_text(encoding="utf-8")
        assert "Error: [test_module] ERROR: Test error logging" in content

        # Test global excepthook
        sys.excepthook(RuntimeError, RuntimeError("Simulated crash"), None)

        content_after = log_path.read_text(encoding="utf-8")
        assert "Unhandled Exception (RuntimeError): Simulated crash" in content_after
    finally:
        # Restore the original excepthook to avoid polluting subsequent tests
        sys.excepthook = original_excepthook
        root_logger.handlers = [h for h in root_logger.handlers if not isinstance(h, ATBCmderLogHandler)]

