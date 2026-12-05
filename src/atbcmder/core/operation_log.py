"""Double Commander compatible file-operation logging."""
from __future__ import annotations

import logging
import re
import sys
import threading
import traceback
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Iterable

from atbcmder.core.config import Config
from atbcmder.utils.path_utils import expand_path as _expand_path_base, _PERCENT_VAR_RE


class LogCategory(str, Enum):
    COPY_MOVE_LINK = "copy_move_link"
    DELETE = "delete"
    DIRECTORY_OPERATIONS = "directory_operations"
    PACK_UNPACK = "pack_unpack"
    FILESYSTEM_PLUGINS = "filesystem_plugins"
    START_SHUTDOWN = "start_shutdown"
    COMMAND_LINE_EXECUTION = "command_line_execution"


class LogStatus(str, Enum):
    INFORMATION = "information"
    SUCCESS = "success"
    ERROR = "errors"


_STATUS_PREFIX = {
    LogStatus.INFORMATION: "Info: ",
    LogStatus.SUCCESS: "Done: ",
    LogStatus.ERROR: "Error: ",
}
_WRITE_LOCK = threading.RLock()


def expand_log_filename(filename: str) -> str:
    """Expand all path variables in a log filename, including %TODAYSDATE%."""
    # Expand the log-specific %TODAYSDATE% token before handing off to the
    # shared expand_path utility (which handles all other built-in variables).
    todays_date = datetime.now().strftime("%Y-%m-%d")

    def _replace_date(match: re.Match[str]) -> str:
        name = match.group(1).upper()
        if name == "TODAYSDATE":
            return todays_date
        return match.group(0)  # leave others for expand_path

    filename = _PERCENT_VAR_RE.sub(_replace_date, filename)
    return _expand_path_base(filename)


def actual_log_path(
    *,
    now: datetime | None = None,
    config: Config | None = None,
) -> Path:
    cfg = config or Config()
    raw_name = str(
        cfg.get("log", "filename", default="%ATMCMDER_CONFIG_PATH%/atbcmder.log")
    )
    path = Path(expand_log_filename(raw_name))
    if not cfg.get("log", "include_date", default=False):
        return path

    stamp = (now or datetime.now()).strftime("%Y-%m-%d")
    suffix = path.suffix
    if suffix:
        return path.with_name(f"{path.stem}_{stamp}{suffix}")
    return path.with_name(f"{path.name}_{stamp}")


def _categories_enabled(cfg: Config, categories: Iterable[LogCategory]) -> bool:
    return all(cfg.get("log", category.value, default=True) for category in categories)


def _status_enabled(cfg: Config, status: LogStatus) -> bool:
    return bool(cfg.get("log", status.value, default=True))


def _rotation_backup_path(path: Path, index: int) -> Path:
    return path.with_name(f"{path.name}.{index}")


def _delete_rotation_backups(path: Path, minimum_index: int = 1) -> None:
    try:
        candidates = path.parent.glob(f"{path.name}.*")
        for candidate in candidates:
            index = candidate.name.removeprefix(f"{path.name}.")
            if index.isdecimal() and int(index) >= minimum_index:
                try:
                    candidate.unlink()
                except OSError:
                    pass
    except OSError:
        pass


# (log path, maximum_files) last pruned by write_log(); globbing the log
# directory on every line is wasted I/O once the backups are in range.
_last_backup_prune: tuple[Path, int] | None = None


def _prune_backups_once(path: Path, maximum_files: int) -> None:
    """Drop out-of-range rotation backups when the log or its limit changes."""
    global _last_backup_prune
    state = (path, maximum_files)
    if state == _last_backup_prune:
        return
    _delete_rotation_backups(path, maximum_files)
    _last_backup_prune = state


def _delete_log_family(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass
    _delete_rotation_backups(path)


def _rotate_size_log(path: Path, maximum_files: int) -> bool:
    maximum_files = max(1, maximum_files)
    backup_count = maximum_files - 1
    try:
        if backup_count == 0:
            path.unlink()
            _delete_rotation_backups(path)
            return True

        _delete_rotation_backups(path, backup_count)
        for index in range(backup_count - 1, 0, -1):
            source = _rotation_backup_path(path, index)
            if source.exists():
                source.replace(_rotation_backup_path(path, index + 1))
        path.replace(_rotation_backup_path(path, 1))
        return True
    except OSError:
        return False


_DATED_NAME_RE = re.compile(r"^(?P<prefix>.+)_\d{4}-\d{2}-\d{2}(?P<suffix>.*)\Z")


def _prune_date_logs(path: Path, maximum: int) -> None:
    if maximum <= 0:
        return
    # Only this log's own family: "<prefix>_YYYY-MM-DD<suffix>". Never touch
    # unrelated files that merely look dated (e.g. "notes_2026-01-01.log").
    match = _DATED_NAME_RE.match(path.name)
    if match is None:
        return
    own_name = re.compile(
        re.escape(match.group("prefix"))
        + r"_\d{4}-\d{2}-\d{2}"
        + re.escape(match.group("suffix"))
        + r"\Z"
    )
    try:
        dated_logs = sorted(
            (item for item in path.parent.iterdir()
             if item.is_file() and own_name.match(item.name)),
            key=lambda item: item.name.lower(),
            reverse=True,
        )
        for old_path in dated_logs[maximum:]:
            _delete_log_family(old_path)
    except OSError:
        pass


def write_log(
    text: str,
    *,
    categories: Iterable[LogCategory] = (),
    status: LogStatus = LogStatus.INFORMATION,
    add_status_prefix: bool = False,
    respect_status_filter: bool = True,
    ignore_enabled: bool = False,
    now: datetime | None = None,
) -> bool:
    cfg = Config()
    if not ignore_enabled and not cfg.get("log", "enabled", default=False):
        return False

    category_tuple = tuple(categories)
    if not _categories_enabled(cfg, category_tuple):
        return False
    if respect_status_filter and not _status_enabled(cfg, status):
        return False

    current_time = now or datetime.now()
    log_path = actual_log_path(now=current_time, config=cfg)
    payload = f"{_STATUS_PREFIX[status] if add_status_prefix else ''}{text}"
    line = f"{current_time.strftime('%x %X')} {payload}\n"
    encoded_size = len(line.encode("utf-8"))

    with _WRITE_LOCK:
        existed = log_path.exists()
        if cfg.get("log", "rotation_enabled", default=True):
            size_mb = max(1, int(cfg.get("log", "rotation_size_mb", default=10)))
            maximum_files = max(
                1,
                int(cfg.get("log", "rotation_file_count", default=5)),
            )
            _prune_backups_once(log_path, maximum_files)
            if existed:
                try:
                    exceeds_limit = (
                        log_path.stat().st_size + encoded_size > size_mb * 1024 * 1024
                    )
                except OSError:
                    exceeds_limit = False
                if exceeds_limit:
                    _rotate_size_log(log_path, maximum_files)
        try:
            # Ensure parent directory exists before writing
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8", newline="") as stream:
                stream.write(line)
        except OSError:
            return False

        if not existed and cfg.get("log", "include_date", default=False):
            maximum = int(cfg.get("log", "file_count", default=0))
            _prune_date_logs(log_path, maximum)
    return True


def log_operation(
    text: str,
    categories: Iterable[LogCategory],
    status: LogStatus,
) -> bool:
    return write_log(
        text,
        categories=categories,
        status=status,
        add_status_prefix=True,
        respect_status_filter=True,
    )


class ATBCmderLogHandler(logging.Handler):
    """Custom logging handler that routes standard logging records to atbcmder.log."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            status = LogStatus.ERROR if record.levelno >= logging.ERROR else LogStatus.INFORMATION
            write_log(
                msg,
                status=status,
                add_status_prefix=True,
                respect_status_filter=False,
                ignore_enabled=True if record.levelno >= logging.WARNING else False,
            )
        except Exception:
            self.handleError(record)


def setup_app_logging() -> None:
    """Initialize root logging and global exception hook for ATBCmder."""
    import logging

    root_logger = logging.getLogger()
    for h in list(root_logger.handlers):
        if isinstance(h, ATBCmderLogHandler):
            return

    handler = ATBCmderLogHandler()
    formatter = logging.Formatter("[%(name)s] %(levelname)s: %(message)s")
    handler.setFormatter(formatter)
    root_logger.addHandler(handler)
    if root_logger.level == logging.NOTSET:
        root_logger.setLevel(logging.INFO)

    def _global_excepthook(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        tb_str = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        error_msg = f"Unhandled Exception ({exc_type.__name__}): {exc_value}\n{tb_str}"
        logging.getLogger("atbcmder.crash").error(error_msg)

    sys.excepthook = _global_excepthook
