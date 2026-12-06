"""File-panel row data: column definitions, :class:`FileEntry`, and formatting helpers.

Split out of :mod:`atbcmder.core.fs_model` (issue #130); ``fs_model`` re-exports
every public name here so existing imports keep working.
"""
from __future__ import annotations

import datetime
import os
import stat
import unicodedata

from .config import Config
from .i18n import tr

_REAL_CONFIG_CLS = Config
_REAL_CONFIG_GET = Config.get
_DEFAULT_DATE_FORMAT = "%Y-%m-%d %H:%M"


def _active_datetime_format() -> str:
    """Return the active datetime format string without per-cell lock overhead."""
    cfg = Config()
    if (
        type(cfg) is _REAL_CONFIG_CLS
        and _REAL_CONFIG_CLS.get is _REAL_CONFIG_GET
        and "get" not in cfg.__dict__
    ):
        view = cfg._data.get("view")
        if isinstance(view, dict):
            fmt = view.get("datetime_format_long", "")
            if fmt:
                return fmt
            return view.get("date_format", _DEFAULT_DATE_FORMAT)
        return _DEFAULT_DATE_FORMAT
    return (
        cfg.get("view", "datetime_format_long", default="")
        or cfg.get("view", "date_format", default=_DEFAULT_DATE_FORMAT)
    )



# ---------------------------------------------------------------------------
# Column definitions
# ---------------------------------------------------------------------------
COLUMNS = {
    "name":        (0, "Name"),
    "ext":         (1, "Ext"),
    "size":        (2, "Size"),
    "modified":    (3, "Modified"),
    "permissions": (4, "Permissions"),
    "owner":       (5, "Owner"),
    "path":        (6, "Path"),
    "color_tag":   (7, "Tag"),
}
COL_IDX = {name: info[0] for name, info in COLUMNS.items()}
_COL_KEYS = [info[1] for info in sorted(COLUMNS.values(), key=lambda x: x[0])]  # untranslated source keys
NUM_COLS = len(COLUMNS)
_MACOS_DATA_PREFIX = os.path.normpath("/System/Volumes/Data")


def _path_match_key(path: str) -> str:
    normalized = os.path.normpath(path)
    data_prefix = _MACOS_DATA_PREFIX + os.sep
    if normalized.startswith(data_prefix):
        normalized = normalized[len(_MACOS_DATA_PREFIX):]
    normalized = os.path.realpath(normalized)
    return unicodedata.normalize("NFC", os.path.normcase(normalized))


def _fold_accents(text: str) -> str:
    """Strip combining marks (``é`` → ``e``) for locale-like name collation."""
    if text.isascii():
        return text
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _col_names() -> list[str]:
    """Return translatable column header labels for the current language."""
    from .i18n import tr
    # Translate each column header explicitly (literal msgids) so the
    # extractor can collect them and live re-translation picks them up.
    return [
        tr("Name"),
        tr("Ext"),
        tr("Size"),
        tr("Modified"),
        tr("Permissions"),
        tr("Owner"),
        tr("Path"),
        tr("Tag"),
    ]


class FileEntry:
    """Lightweight representation of a single filesystem entry."""

    __slots__ = (
        "name", "path", "is_dir", "is_link", "is_hidden",
        "size", "mtime", "mode", "owner", "_pinyin", "_pinyin_full",
        "rel_dir",
        "_ext_cache", "_size_cache", "_mtime_cache", "_perm_cache",
    )

    def __init__(self, entry: os.DirEntry | None = None, filepath: str | None = None,
                 display_name: str | None = None, *, root: str | None = None) -> None:
        self._pinyin = None
        self._pinyin_full = None
        self._ext_cache: tuple[str, str] | None = None
        self._size_cache: tuple[int, str] | None = None
        self._mtime_cache: tuple[float, str, str] | None = None
        self._perm_cache: tuple[int, str] | None = None
        if entry is not None:
            self.name = entry.name
            self.path = entry.path
            self.is_link = entry.is_symlink()
            self.is_hidden = entry.name.startswith(".")
            try:
                self.is_dir = entry.is_dir(follow_symlinks=True)
                st = entry.stat(follow_symlinks=False)
                self.size = -1 if self.is_dir else st.st_size
                self.mtime = _stat_mtime(st)
                self.mode = st.st_mode
                self.owner = _get_owner(st.st_uid)
            except OSError:
                self.is_dir = entry.is_dir(follow_symlinks=False)
                self.size = -1 if self.is_dir else 0
                self.mtime = 0.0
                self.mode = 0
                self.owner = ""
            if root:
                self.rel_dir = os.path.relpath(os.path.dirname(entry.path), root)
            else:
                self.rel_dir = ""
        else:
            assert filepath is not None
            self.path = filepath
            self.name = display_name if display_name is not None else os.path.basename(filepath)
            self.is_hidden = os.path.basename(filepath).startswith(".")
            try:
                self.is_link = os.path.islink(filepath)
                self.is_dir = os.path.isdir(filepath)
                st = os.lstat(filepath)
                self.size = -1 if self.is_dir else st.st_size
                self.mtime = _stat_mtime(st)
                self.mode = st.st_mode
                self.owner = _get_owner(st.st_uid)
            except OSError:
                self.is_link = False
                self.is_dir = os.path.isdir(filepath)
                self.size = -1 if self.is_dir else 0
                self.mtime = 0.0
                self.mode = 0
                self.owner = ""
            if root:
                self.rel_dir = os.path.relpath(os.path.dirname(filepath), root)
            else:
                self.rel_dir = ""

    @classmethod
    def virtual(cls, name: str, is_dir: bool = False, size: int = 0,
                mtime: float = 0.0, path: str = "") -> FileEntry:
        return cls.from_attributes(name, path or name, is_dir, False, size, mtime, 0, "")

    @classmethod
    def from_attributes(cls, name: str, path: str, is_dir: bool, is_link: bool,
                        size: int, mtime: float, mode: int, owner: str) -> FileEntry:
        """Build an entry from attributes already read, without touching the disk."""
        entry = cls.__new__(cls)
        entry.name = name
        entry.path = path
        entry.is_dir = is_dir
        entry.is_link = is_link
        entry.is_hidden = name.startswith(".")
        entry.size = size
        entry.mtime = mtime
        entry.mode = mode
        entry.owner = owner
        entry.rel_dir = ""
        entry._pinyin = None
        entry._pinyin_full = None
        entry._ext_cache = None
        entry._size_cache = None
        entry._mtime_cache = None
        entry._perm_cache = None
        return entry

    @property
    def ext(self) -> str:
        if self.is_dir:
            return ""
        name = self.name
        try:
            cached = self._ext_cache
        except AttributeError:
            cached = None
        if cached is not None and cached[0] == name:
            return cached[1]
        _, ext = os.path.splitext(name)
        result = ext.lstrip(".").lower()
        self._ext_cache = (name, result)
        return result

    @property
    def size_str(self) -> str:
        size = self.size
        if self.is_dir and size == -1:
            return tr("<DIR>")
        if size == -2:
            return tr("⏳...")
        try:
            cached = self._size_cache
        except AttributeError:
            cached = None
        if cached is not None and cached[0] == size:
            return cached[1]
        result = _format_size(size)
        self._size_cache = (size, result)
        return result

    @property
    def mtime_str(self) -> str:
        mtime = self.mtime
        if mtime == 0:
            return ""
        fmt = _active_datetime_format()
        try:
            cached = self._mtime_cache
        except AttributeError:
            cached = None
        if cached is not None and cached[0] == mtime and cached[1] == fmt:
            return cached[2]
        try:
            result = datetime.datetime.fromtimestamp(mtime).strftime(fmt)
        except (OverflowError, OSError, ValueError):
            result = ""
        self._mtime_cache = (mtime, fmt, result)
        return result

    @property
    def pinyin_initials(self) -> str:
        if self._pinyin is None:
            if self.name.isascii():
                self._pinyin = self.name.lower()
            else:
                try:
                    from pypinyin import lazy_pinyin, Style
                    self._pinyin = "".join(lazy_pinyin(self.name, style=Style.FIRST_LETTER)).lower()
                except ImportError:
                    self._pinyin = self.name.lower()
        return self._pinyin

    @property
    def pinyin_full(self) -> str:
        if self._pinyin_full is None:
            if self.name.isascii():
                self._pinyin_full = self.name.lower()
            else:
                try:
                    from pypinyin import lazy_pinyin
                    self._pinyin_full = "".join(lazy_pinyin(self.name)).lower()
                except ImportError:
                    self._pinyin_full = self.name.lower()
        return self._pinyin_full

    @property
    def perm_str(self) -> str:
        mode = self.mode
        if not mode:
            return "----------"
        try:
            cached = self._perm_cache
        except AttributeError:
            cached = None
        if cached is not None and cached[0] == mode:
            return cached[1]
        result = stat.filemode(mode)
        self._perm_cache = (mode, result)
        return result




# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
_INT64_SIGN = 1 << 63
_UINT64_MOD = 1 << 64
# 2**63 / 1e9 ≈ 9_223_372_036.854776; APFS clamps positive timestamps to 2**63 - 1 ns,
# so any wrapped negative 64-bit ns timestamp exceeds this threshold.
_WRAPPED_MTIME_THRESHOLD = 9_223_372_036.0
_owner_cache: dict[int, str] = {}


def _stat_mtime(st: os.stat_result) -> float:
    """Return ``st.st_mtime``, normalizing macOS APFS wrapped pre-1970 timestamps.

    Older macOS APFS kernels return negative ``st_mtimespec.tv_nsec`` for pre-1970
    sub-second timestamps, which CPython's ``fill_time`` casts to ``unsigned long``
    (adding ``2**64`` ns). Recovering signed nanoseconds from ``st.st_mtime_ns``
    keeps ``scandir``/``lstat`` aligned with ``getattrlistbulk``.
    """
    mtime = st.st_mtime
    if mtime >= _WRAPPED_MTIME_THRESHOLD:
        mtime_ns = getattr(st, "st_mtime_ns", None)
        if isinstance(mtime_ns, int):
            if _INT64_SIGN <= mtime_ns < _UINT64_MOD:
                sec, nsec = divmod(mtime_ns - _UINT64_MOD, 1_000_000_000)
                return sec + nsec * 1e-9
            if mtime_ns < 0:
                sec, nsec = divmod(mtime_ns, 1_000_000_000)
                return sec + nsec * 1e-9
    return mtime


def _get_owner(uid: int) -> str:
    if uid in _owner_cache:
        return _owner_cache[uid]
    try:
        import pwd
        name = pwd.getpwuid(uid).pw_name
    except (KeyError, ImportError):
        name = str(uid)
    _owner_cache[uid] = name
    return name


def _format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 ** 2:
        return f"{size / 1024:.1f} KB"
    if size < 1024 ** 3:
        return f"{size / 1024 ** 2:.1f} MB"
    return f"{size / 1024 ** 3:.2f} GB"
