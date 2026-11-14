from typing import Any, Dict, List, Optional, Union

import fsspec
from fsspec.spec import AbstractFileSystem

class SevenZipFileSystem(AbstractFileSystem):
    """
    Read-only fsspec filesystem for 7z archives using py7zr.
    """
    protocol = "7zip"

    def __init__(
        self,
        fo: Union[str, Any] = "",
        target_protocol: Optional[str] = None,
        target_options: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ):
        super().__init__(**kwargs)
        try:
            import py7zr
        except ImportError:
            raise ImportError("py7zr is required for 7z support in fsspec")

        self.fo = fo
        self.target_protocol = target_protocol
        self.target_options = target_options or {}
        self.dir_cache: Optional[List[Dict[str, Any]]] = None

        if isinstance(fo, str):
            if target_protocol:
                self.fs = fsspec.filesystem(target_protocol, **self.target_options)
                self.f = self.fs.open(fo, "rb")
            else:
                self.f = open(fo, "rb")
        else:
            self.f = fo

        self.sz = py7zr.SevenZipFile(self.f, "r")

    def _get_dirs(self) -> List[Dict[str, Any]]:
        if self.dir_cache is not None:
            return self.dir_cache
        
        self.dir_cache = []
        seen_dirs = set()
        for info in self.sz.list():
            path = info.filename
            if not path.startswith("/"):
                path = "/" + path
            
            size = info.uncompressed if hasattr(info, 'uncompressed') else 0
            
            entry = {
                "name": path,
                "size": size,
                "type": "directory" if info.is_directory else "file",
            }
            if hasattr(info, 'creationtime') and info.creationtime:
                entry["created"] = info.creationtime.timestamp()
            if hasattr(info, 'lastwritetime') and info.lastwritetime:
                entry["mtime"] = info.lastwritetime.timestamp()
                
            self.dir_cache.append(entry)
            if info.is_directory:
                seen_dirs.add(path)
            
            # Synthesize parent directories if missing
            parent = path.rsplit("/", 1)[0]
            while parent and parent != "/":
                if parent not in seen_dirs:
                    self.dir_cache.append({
                        "name": parent,
                        "size": 0,
                        "type": "directory"
                    })
                    seen_dirs.add(parent)
                parent = parent.rsplit("/", 1)[0]
                
        return self.dir_cache

    def ls(self, path: str, detail: bool = True, **kwargs: Any) -> Union[List[str], List[Dict[str, Any]]]:
        if not path.startswith("/"):
            path = "/" + path
        path = path.rstrip("/")
        if path == "" or path == "/":
            path = ""
            
        dirs = self._get_dirs()
        out = []
        for d in dirs:
            d_path = d["name"]
            if d_path.startswith(path + "/") and d_path.count("/") == path.count("/") + 1:
                out.append(d)
                
        if not out and not path:
            # root
            out = [d for d in dirs if d["name"].count("/") == 1]
            
        if detail:
            return out
        return [d["name"] for d in out]

    def info(self, path: str, **kwargs: Any) -> Dict[str, Any]:
        if not path.startswith("/"):
            path = "/" + path
        path = path.rstrip("/")
        if path == "" or path == "/":
            return {"name": "/", "size": 0, "type": "directory"}
            
        for d in self._get_dirs():
            if d["name"] == path:
                return d
        raise FileNotFoundError(path)

    def _open(
        self,
        path: str,
        mode: str = "rb",
        block_size: Optional[int] = None,
        autocommit: bool = True,
        cache_options: Optional[Dict] = None,
        **kwargs: Any,
    ) -> Any:
        if mode != "rb":
            raise NotImplementedError("Only read mode is supported")
            
        if path.startswith("/"):
            path = path[1:]
            
        # We need to get the extracted data. py7zr read() returns a dict mapping filename to io.BytesIO
        extracted = self.sz.read(targets=[path])
        if not extracted or path not in extracted:
            raise FileNotFoundError(path)
            
        return extracted[path]

    def close(self):
        # C4-3 fix: use except Exception: instead of bare except: to avoid
        # silencing SystemExit / KeyboardInterrupt during interpreter shutdown.
        try:
            self.sz.close()
        except Exception:
            pass  # archive may already be closed
        try:
            if hasattr(self, "f") and hasattr(self.f, "close"):
                self.f.close()
        except Exception:
            pass  # stream may already be closed
        super().close()

fsspec.register_implementation("7zip", SevenZipFileSystem)
