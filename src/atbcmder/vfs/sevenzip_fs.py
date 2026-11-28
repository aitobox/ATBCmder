"""Read-only fsspec filesystem implementation for 7z archives backed by py7zr."""
from __future__ import annotations

import io
import logging
import sys
import tempfile
import threading
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

import fsspec
from fsspec.spec import AbstractFileSystem

try:
    from py7zr.io import Py7zIO as _Py7zIOBase
    from py7zr.io import WriterFactory as _WriterFactoryBase
except ImportError:
    _Py7zIOBase = object
    _WriterFactoryBase = object

_SPOOL_MAX_SIZE = 8 * 1024 * 1024  # 8 MiB before spilling to disk


class _SpoolPy7zIO(_Py7zIOBase):
    """Py7zIO writer backed by SpooledTemporaryFile that survives MemIO.close()."""

    def __init__(self, filename: str, max_size: Optional[int] = None) -> None:
        self.filename = filename
        limit = _SPOOL_MAX_SIZE if max_size is None else max_size
        self._spool: Optional[tempfile.SpooledTemporaryFile[bytes]] = tempfile.SpooledTemporaryFile(  # noqa: SIM115  # caller closes returned handle (or discard() on failure)
            max_size=limit,
            mode="w+b",
        )

    def write(self, s: bytes | bytearray) -> int:
        if self._spool is None:
            raise ValueError("I/O operation on detached spool stream.")
        return self._spool.write(s)

    def read(self, size: int | None = None) -> bytes:
        if self._spool is None:
            raise ValueError("I/O operation on detached spool stream.")
        if size is None:
            return self._spool.read()
        return self._spool.read(size)

    def seek(self, offset: int, whence: int = 0) -> int:
        if self._spool is None:
            raise ValueError("I/O operation on detached spool stream.")
        return self._spool.seek(offset, whence)

    def flush(self) -> None:
        if self._spool is not None:
            self._spool.flush()

    def size(self) -> int:
        if self._spool is None:
            return 0
        pos = self._spool.tell()
        self._spool.seek(0, io.SEEK_END)
        total = self._spool.tell()
        self._spool.seek(pos)
        return total

    def close(self) -> None:
        """Rewind without closing; MemIO.close() calls this when decompression ends."""
        if self._spool is not None:
            self._spool.seek(0)

    def detach_stream(self) -> tempfile.SpooledTemporaryFile[bytes]:
        """Return the seeked-to-0 SpooledTemporaryFile and release ownership."""
        if self._spool is None:
            raise ValueError("Spool stream already detached or closed.")
        stream = self._spool
        self._spool = None
        stream.seek(0)
        return stream

    def discard(self) -> None:
        """Close the spool if extraction failed before returning it to the caller."""
        if self._spool is not None:
            try:
                self._spool.close()
            finally:
                self._spool = None


class _SpoolWriterFactory(_WriterFactoryBase):
    """WriterFactory producing _SpoolPy7zIO targets for py7zr >= 1.0 extraction."""

    def __init__(self, max_size: Optional[int] = None) -> None:
        self._max_size = _SPOOL_MAX_SIZE if max_size is None else max_size
        self.products: Dict[str, _SpoolPy7zIO] = {}

    def create(self, filename: str) -> _SpoolPy7zIO:
        product = _SpoolPy7zIO(filename, max_size=self._max_size)
        self.products[filename] = product
        return product

    def get(self, filename: str) -> _SpoolPy7zIO:
        return self.products[filename]

    def close_all(self) -> None:
        for product in self.products.values():
            product.discard()


class SevenZipFileSystem(AbstractFileSystem):
    """Read-only fsspec filesystem for 7z archives using py7zr."""

    protocol = "7zip"
    root_marker = "/"
    cachable = False

    def __init__(
        self,
        fo: Union[str, Any] = "",
        target_protocol: Optional[str] = None,
        target_options: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        try:
            import py7zr
        except ImportError as exc:
            raise ImportError("py7zr is required for 7z support in fsspec") from exc

        self._py7zr = py7zr
        self._lock = threading.RLock()
        self._closed = False
        self.fo = fo
        self.target_protocol = target_protocol
        self.target_options = target_options or {}
        self.dir_cache: Optional[List[Dict[str, Any]]] = None
        self._entries_by_path: Dict[str, Dict[str, Any]] = {}
        self._children_by_parent: Dict[str, List[Dict[str, Any]]] = {}
        self._raw_name_by_path: Dict[str, str] = {}
        self._owns_f = isinstance(fo, str)

        if isinstance(fo, str):
            if target_protocol:
                self.fs = fsspec.filesystem(target_protocol, **self.target_options)
                self.f = self.fs.open(fo, "rb")
            else:
                self.f = open(fo, "rb")  # noqa: SIM115  # closed by SevenZipFileSystem.close()
        else:
            self.f = fo

        try:
            self.sz = py7zr.SevenZipFile(self.f, "r")
        except Exception:
            if self._owns_f and hasattr(self.f, "close"):
                try:
                    self.f.close()
                except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                    logger.debug("Failed to close 7z file stream on init error: %s", exc)
            raise

    @classmethod
    def _normalize_path(cls, path: str) -> str:
        if path.startswith("7zip://") or path.startswith("7zip::"):
            path = cls._strip_protocol(path)
        cleaned = path.replace("\\", "/")
        parts = [part for part in cleaned.split("/") if part and part != "."]
        if not parts:
            return "/"
        return "/" + "/".join(parts)

    def _get_dirs(self) -> List[Dict[str, Any]]:
        with self._lock:
            if self.dir_cache is not None:
                return self.dir_cache
            if self._closed:
                raise ValueError("I/O operation on closed archive.")

            entries_by_path: Dict[str, Dict[str, Any]] = {}
            explicit_paths: set[str] = set()
            raw_name_by_path: Dict[str, str] = {}

            for info in self.sz.list():
                raw = info.filename.replace("\\", "/")
                is_dir = bool(getattr(info, "is_directory", False)) or raw.endswith("/")
                norm = self._normalize_path(raw)
                if norm == "/":
                    continue

                if norm not in explicit_paths:
                    uncompressed = getattr(info, "uncompressed", 0)
                    size = 0 if is_dir else (uncompressed if uncompressed is not None else 0)
                    entry: Dict[str, Any] = {
                        "name": norm,
                        "size": size,
                        "type": "directory" if is_dir else "file",
                    }
                    if getattr(info, "creationtime", None):
                        entry["created"] = info.creationtime.timestamp()
                    if getattr(info, "lastwritetime", None):
                        entry["mtime"] = info.lastwritetime.timestamp()

                    entries_by_path[norm] = entry
                    explicit_paths.add(norm)
                    if not is_dir:
                        raw_name_by_path[norm] = info.filename

                parent = norm.rsplit("/", 1)[0] or "/"
                while parent != "/":
                    if parent not in entries_by_path:
                        entries_by_path[parent] = {
                            "name": parent,
                            "size": 0,
                            "type": "directory",
                        }
                    parent = parent.rsplit("/", 1)[0] or "/"

            children_by_parent: Dict[str, List[Dict[str, Any]]] = {"/": []}
            for entry_path, entry in entries_by_path.items():
                if entry.get("type") == "directory":
                    children_by_parent.setdefault(entry_path, [])
                parent = entry_path.rsplit("/", 1)[0] or "/"
                children_by_parent.setdefault(parent, []).append(entry)

            self._entries_by_path = entries_by_path
            self._children_by_parent = children_by_parent
            self._raw_name_by_path = raw_name_by_path
            self.dir_cache = list(entries_by_path.values())
            return self.dir_cache

    def ls(self, path: str, detail: bool = True, **kwargs: Any) -> Union[List[str], List[Dict[str, Any]]]:
        norm = self._normalize_path(path)
        with self._lock:
            self._get_dirs()
            out = list(self._children_by_parent.get(norm, []))
        if detail:
            return out
        return [d["name"] for d in out]

    def info(self, path: str, **kwargs: Any) -> Dict[str, Any]:
        norm = self._normalize_path(path)
        if norm == "/":
            return {"name": "/", "size": 0, "type": "directory"}
        with self._lock:
            self._get_dirs()
            entry = self._entries_by_path.get(norm)
        if entry is None:
            raise FileNotFoundError(norm)
        return entry

    def _open(
        self,
        path: str,
        mode: str = "rb",
        block_size: Optional[int] = None,
        autocommit: bool = True,
        cache_options: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> Any:
        if mode != "rb":
            raise NotImplementedError("Only read mode is supported")

        norm = self._normalize_path(path)
        if norm == "/":
            raise IsADirectoryError(norm)

        with self._lock:
            if self._closed:
                raise ValueError("I/O operation on closed archive.")
            self._get_dirs()
            entry = self._entries_by_path.get(norm)
            if entry is None:
                raise FileNotFoundError(norm)
            if entry.get("type") == "directory":
                raise IsADirectoryError(norm)

            raw_name = self._raw_name_by_path.get(norm, norm.lstrip("/"))
            writer_factory_cls = getattr(getattr(self._py7zr, "io", None), "WriterFactory", None)
            if writer_factory_cls is not None:
                factory = _SpoolWriterFactory()
                try:
                    self.sz.reset()
                    self.sz.extract(targets=[raw_name], factory=factory)
                except Exception:
                    factory.close_all()
                    raise

                product = factory.products.get(raw_name)
                if product is None:
                    norm_key = norm.lstrip("/")
                    for key, cand in factory.products.items():
                        if key.replace("\\", "/").strip("/") == norm_key:
                            product = cand
                            break
                if product is None and len(factory.products) == 1:
                    product = next(iter(factory.products.values()))
                if product is None:
                    factory.close_all()
                    raise FileNotFoundError(norm)

                stream = product.detach_stream()
                factory.close_all()
                return stream

            # Fallback for py7zr < 1.0 where SevenZipFile.read() exists
            if hasattr(self.sz, "reset"):
                self.sz.reset()
            extracted = self.sz.read(targets=[raw_name])
            if not extracted:
                raise FileNotFoundError(norm)
            stream = extracted.get(raw_name)
            if stream is None and len(extracted) == 1:
                stream = next(iter(extracted.values()))
            if stream is None:
                raise FileNotFoundError(norm)
            stream.seek(0)
            return stream

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            sz = getattr(self, "sz", None)
            if sz is not None:
                try:
                    sz.close()
                except Exception as exc:
                    logger.debug("SevenZipFile close failed: %s", exc)  # archive may already be closed
            if getattr(self, "_owns_f", False):
                f = getattr(self, "f", None)
                if f is not None and hasattr(f, "close"):
                    try:
                        f.close()
                    except Exception as exc:
                        logger.debug("SevenZip backing stream close failed: %s", exc)  # stream may already be closed

    def __del__(self) -> None:
        if sys.is_finalizing():
            return
        if hasattr(self, "_lock"):
            try:
                self.close()
            except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                logger.debug("SevenZipFileSystem.__del__ close skipped: %s", exc)


fsspec.register_implementation("7zip", SevenZipFileSystem)
