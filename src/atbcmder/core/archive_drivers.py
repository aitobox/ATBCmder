import os
import sys
import zipfile
import tarfile
import stat
import datetime
import calendar
from dataclasses import dataclass
from typing import Any, Callable

@dataclass
class ArchiveMember:
    name: str
    size: int
    is_dir: bool
    original_obj: Any
    mtime: float = 0.0

class ArchiveDriver:
    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str = None):
        self.path = path
        self.mode = mode
        self.compression_level = compression_level
        self.password = password
    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None: raise NotImplementedError
    def get_members(self) -> list[ArchiveMember]: raise NotImplementedError
    def extract_member(self, member: ArchiveMember, dest: str) -> None: raise NotImplementedError
    def extract_members(self, members: list[ArchiveMember], dest: str) -> None:
        for member in members:
            self.extract_member(member, dest)
    def close(self) -> None: raise NotImplementedError
    def test_integrity(self) -> bool:
        """Test archive for integrity errors. Returns True if OK."""
        raise NotImplementedError

class ZipDriver(ArchiveDriver):
    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str = None):
        super().__init__(path, mode, compression_level, password)
        try:
            import pyzipper
            comp = pyzipper.ZIP_DEFLATED
            if compression_level == 0: comp = pyzipper.ZIP_STORED
            elif compression_level > 5: comp = getattr(pyzipper, 'ZIP_LZMA', pyzipper.ZIP_DEFLATED)
            if password:
                self.arc = pyzipper.AESZipFile(path, mode, compression=comp, encryption=pyzipper.WZ_AES)
                self.arc.setpassword(password.encode('utf-8'))
            else:
                self.arc = pyzipper.AESZipFile(path, mode, compression=comp)
        except ImportError:
            import zipfile
            comp = zipfile.ZIP_DEFLATED
            if compression_level == 0: comp = zipfile.ZIP_STORED
            elif compression_level > 5: comp = getattr(zipfile, 'ZIP_LZMA', zipfile.ZIP_DEFLATED)
            self.arc = zipfile.ZipFile(path, mode, comp)
            if password:
                self.arc.setpassword(password.encode('utf-8'))
        
    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None:
        if os.path.islink(src):
            try:
                target = os.readlink(src)
                cls = getattr(self.arc, 'zipinfo_cls', zipfile.ZipInfo)
                zinfo = cls(arcname)
                zinfo.create_system = 3  # Unix
                lstat = os.lstat(src)
                zinfo.external_attr = (stat.S_IFLNK | (lstat.st_mode & 0o777)) << 16
                mtime = datetime.datetime.fromtimestamp(lstat.st_mtime)
                zinfo.date_time = (mtime.year, mtime.month, mtime.day, mtime.hour, mtime.minute, mtime.second)
                self.arc.writestr(zinfo, target)
                return
            except OSError:
                pass
        if os.path.isfile(src) and not os.path.islink(src) and progress_callback is not None:
            file_size = os.path.getsize(src)
            if file_size >= 1024 * 1024:
                cls = getattr(self.arc, 'zipinfo_cls', zipfile.ZipInfo)
                zinfo = cls.from_file(src, arcname)
                zinfo.compress_type = getattr(self.arc, 'compression', zipfile.ZIP_DEFLATED)
                if hasattr(self.arc, 'compresslevel') and self.arc.compresslevel is not None:
                    zinfo._compresslevel = self.arc.compresslevel
                with open(src, "rb") as f_in, self.arc.open(zinfo, "w") as f_out:
                    while chunk := f_in.read(1024 * 1024):
                        f_out.write(chunk)
                        progress_callback(len(chunk))
                return
            else:
                self.arc.write(src, arcname)
                if file_size > 0:
                    progress_callback(file_size)
                return
        self.arc.write(src, arcname)
        
    def get_members(self) -> list[ArchiveMember]:
        members = []
        for info in self.arc.infolist():
            mtime = 0.0
            if info.date_time:
                try:
                    # zipfile date_time is (Y, M, D, H, M, S)
                    dt = datetime.datetime(*info.date_time)
                    mtime = dt.timestamp()
                except ValueError:
                    pass
            mode = info.external_attr >> 16
            is_lnk = stat.S_ISLNK(mode) if mode else False
            members.append(ArchiveMember(
                name=info.filename,
                size=info.file_size,
                is_dir=info.is_dir() and not is_lnk,
                original_obj=info,
                mtime=mtime
            ))
        return members
        
    def extract_member(self, member: ArchiveMember, dest: str) -> None:
        info = member.original_obj
        if hasattr(info, 'external_attr') and stat.S_ISLNK(info.external_attr >> 16):
            target = self.arc.read(info).decode("utf-8", errors="replace")
            dest_path = os.path.join(dest, member.name)
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            if os.path.lexists(dest_path):
                os.remove(dest_path)
            os.symlink(target, dest_path)
            return
        self.arc.extract(member.original_obj, dest)
        
    def close(self) -> None:
        self.arc.close()

    def test_integrity(self) -> bool:
        result = self.arc.testzip()
        return result is None

class TarDriver(ArchiveDriver):
    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str = None):
        super().__init__(path, mode, compression_level, password)
        m = mode
        if mode == "w":
            if path.endswith(".gz") or path.endswith(".tgz"): m = "w:gz"
            elif path.endswith(".bz2"): m = "w:bz2"
            elif path.endswith(".xz"): m = "w:xz"
        self.arc = tarfile.open(path, m)
        
    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None:
        if os.path.isfile(src) and not os.path.islink(src) and progress_callback is not None:
            file_size = os.path.getsize(src)
            if file_size >= 1024 * 1024:
                tinfo = self.arc.gettarinfo(src, arcname=arcname)
                class _ProgressFile:
                    def __init__(self, f, cb):
                        self._f = f
                        self._cb = cb
                    def read(self, size=-1):
                        b = self._f.read(size)
                        if b:
                            self._cb(len(b))
                        return b
                with open(src, "rb") as f_in:
                    pf = _ProgressFile(f_in, progress_callback)
                    self.arc.addfile(tinfo, pf)
                return
            else:
                self.arc.add(src, arcname=arcname, recursive=False)
                if file_size > 0:
                    progress_callback(file_size)
                return
        self.arc.add(src, arcname=arcname, recursive=False)
        
    def get_members(self) -> list[ArchiveMember]:
        return [
            ArchiveMember(
                name=info.name,
                size=info.size,
                is_dir=info.isdir(),
                original_obj=info,
                mtime=float(info.mtime) if hasattr(info, 'mtime') and info.mtime is not None else 0.0
            )
            for info in self.arc.getmembers()
        ]
        
    def extract_member(self, member: ArchiveMember, dest: str) -> None:
        if sys.version_info >= (3, 12):
            self.arc.extract(member.original_obj, dest, filter='data')
        else:
            self.arc.extract(member.original_obj, dest)
        
    def close(self) -> None:
        self.arc.close()

    def test_integrity(self) -> bool:
        try:
            self.arc.getmembers()
            return True
        except Exception:
            return False

class SevenZipDriver(ArchiveDriver):
    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str = None):
        super().__init__(path, mode, compression_level, password)
        try:
            import py7zr
        except ImportError:
            raise ImportError("py7zr is required for 7z support")
        self.arc = py7zr.SevenZipFile(path, mode)
        
    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None:
        if os.path.islink(src):
            try:
                self.arc.write(src, arcname)
                return
            except OSError:
                return
        self.arc.write(src, arcname)
        if progress_callback is not None and os.path.isfile(src) and not os.path.islink(src):
            progress_callback(os.path.getsize(src))
        
    def get_members(self) -> list[ArchiveMember]:
        if hasattr(self.arc, 'list'):
            members = []
            for info in self.arc.list():
                mtime = 0.0
                if getattr(info, 'lastwritetime', None):
                    try:
                        mtime = info.lastwritetime.timestamp()
                    except (AttributeError, ValueError):
                        pass
                elif getattr(info, 'creationtime', None):
                    try:
                        mtime = info.creationtime.timestamp()
                    except (AttributeError, ValueError):
                        pass
                
                members.append(ArchiveMember(
                    name=info.filename,
                    size=info.uncompressed if info.uncompressed is not None else 0,
                    is_dir=info.is_directory,
                    original_obj=info.filename,
                    mtime=mtime
                ))
            return members
        else:
            return [
                ArchiveMember(
                    name=name,
                    size=0,
                    is_dir=name.endswith('/'),
                    original_obj=name
                )
                for name in self.arc.getnames()
            ]
        
    def extract_member(self, member: ArchiveMember, dest: str) -> None:
        self.arc.extract(path=dest, targets=[member.original_obj])
        
    def extract_members(self, members: list[ArchiveMember], dest: str) -> None:
        targets = [m.original_obj for m in members]
        self.arc.extract(path=dest, targets=targets)
        
    def close(self) -> None:
        self.arc.close()

    def test_integrity(self) -> bool:
        try:
            self.arc.testzip() if hasattr(self.arc, 'testzip') else None
            return True
        except Exception:
            return False

def is_7z_supported() -> bool:
    try:
        import py7zr
        return True
    except ImportError:
        return False

def get_driver(filepath: str):
    ext = filepath.lower()
    if ext.endswith(".zip"):
        return ZipDriver
    elif ext.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        return TarDriver
    elif ext.endswith(".7z"):
        return SevenZipDriver
    raise ValueError("Unsupported archive format")
