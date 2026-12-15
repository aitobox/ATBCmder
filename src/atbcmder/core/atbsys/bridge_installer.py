"""ATBSys bridge binary resolver, locator, and on-demand compiler.

Finds or compiles the `atbsys` Go executable required for system monitoring,
disk analysis, cleanup, and application uninstallation.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Optional

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment

from atbcmder.platform.capabilities import is_packaged_build

logger = logging.getLogger(__name__)

BINARY_NAME = "atbsys"



def _is_packaged_build(exe_dir: Path) -> bool:
    """True for a frozen app or a Nuitka standalone bundle."""
    return is_packaged_build(exe_dir, is_compiled="__compiled__" in globals())

class AtbSysInstaller:
    """Manages discovery, validation, and compilation of atbsys binary."""

    @classmethod
    def find_repo_root(cls) -> Path | None:
        """Find repository root by walking upwards looking for markers."""
        try:
            curr = Path(__file__).resolve().parent
            for parent in [curr] + list(curr.parents):
                if (
                    (parent / "pyproject.toml").exists()
                    or (parent / "scripts" / "build_atbsys.sh").exists()
                    or (parent / "scripts" / "build_atbsys_universal.sh").exists()
                ):
                    return parent
        except Exception as exc:
            logger.debug("Failed resolving repo root: %s", exc)
        return None

    @classmethod
    def find_binary(cls) -> Path | None:
        """Find an existing executable atbsys binary across standard locations."""
        # 1. Environment variable override
        env_bin = os.environ.get("ATBSYS_BIN")
        if env_bin:
            p = Path(env_bin).expanduser().resolve()
            if p.is_file() and os.access(p, os.X_OK):
                return p

        # 2. Packaged app candidates, first when running from a packaged build
        #    (py2app/PyInstaller set sys.frozen; Nuitka standalone does not).
        exe_dir = Path(sys.executable).resolve().parent
        bundle_candidates = [
            exe_dir / BINARY_NAME,
            exe_dir / "bin" / BINARY_NAME,
            exe_dir.parent / "Resources" / BINARY_NAME,
            exe_dir.parent / "Resources" / "bin" / BINARY_NAME,
            exe_dir.parent / "MacOS" / BINARY_NAME,
            exe_dir.parent / "Helpers" / BINARY_NAME,
            exe_dir.parent / "SharedSupport" / BINARY_NAME,
        ]
        is_frozen = _is_packaged_build(exe_dir)
        if is_frozen:
            for cand in bundle_candidates:
                if cand.is_file() and os.access(cand, os.X_OK):
                    return cand.resolve()

        # 3. Repository root paths (development mode) — checked BEFORE ~/.local
        #    so a freshly compiled dev binary always wins.
        repo_root = cls.find_repo_root()
        if repo_root:
            repo_candidates = [
                repo_root / "src" / "atbsys-bridge" / "bin" / BINARY_NAME,  # go build -o bin/atbsys
                repo_root / "src" / "atbsys-bridge" / BINARY_NAME,
            ]
            if sys.platform.startswith("linux"):
                repo_candidates.append(
                    repo_root / "build" / "linux" / BINARY_NAME  # scripts/linux/build_atbsys_linux.sh
                )
            repo_candidates.extend([
                repo_root / "atbsys-bridge" / "bin" / BINARY_NAME,
                repo_root / "atbsys-bridge" / BINARY_NAME,
                repo_root / "bin" / BINARY_NAME,
                repo_root / BINARY_NAME,
            ])
            for cand in repo_candidates:
                if cand.is_file() and os.access(cand, os.X_OK):
                    return cand.resolve()

        # 4. User local share directory (~/.local/share/atbcmder/bin/atbsys)
        local_bin = Path.home() / ".local" / "share" / "atbcmder" / "bin" / BINARY_NAME
        if local_bin.is_file() and os.access(local_bin, os.X_OK):
            return local_bin.resolve()

        # 5. Non-frozen bundle candidates fallback
        if not is_frozen:
            for cand in bundle_candidates:
                if cand.is_file() and os.access(cand, os.X_OK):
                    return cand.resolve()

        # 6. System PATH lookup
        path_which = shutil.which(BINARY_NAME)
        if path_which:
            p = Path(path_which).resolve()
            if p.is_file() and os.access(p, os.X_OK):
                return p

        return None

    @classmethod
    def can_build(cls) -> bool:
        """Check if the Go compiler and build script/source are available."""
        go_path = shutil.which("go")
        if not go_path:
            return False

        repo_root = cls.find_repo_root()
        if not repo_root:
            return False

        build_script = repo_root / "scripts" / "build_atbsys.sh"
        univ_script = repo_root / "scripts" / "build_atbsys_universal.sh"
        atbsys_src = repo_root / "src" / "atbsys-bridge" / "main.go"
        atbsys_src_legacy = repo_root / "atbsys-bridge" / "main.go"
        return (
            build_script.exists()
            or univ_script.exists()
            or atbsys_src.exists()
            or atbsys_src_legacy.exists()
        )

    @classmethod
    def _go_build_env(cls, repo_root: Path) -> dict[str, str]:
        """Build environment for direct ``go build`` invocations.

        Honors ``src/atbsys-bridge/.go-version`` via ``GOTOOLCHAIN`` when not
        already overridden and builds statically on Linux (``CGO_ENABLED=0``).
        """
        env = dict(os.environ)
        env["GOWORK"] = "off"
        if not env.get("GOTOOLCHAIN"):
            go_version_file = repo_root / "src" / "atbsys-bridge" / ".go-version"
            try:
                version = go_version_file.read_text(encoding="utf-8").strip()
                if version:
                    env["GOTOOLCHAIN"] = f"go{version}"
            except OSError:
                pass
        if sys.platform.startswith("linux"):
            env.setdefault("CGO_ENABLED", "0")
        return env

    @classmethod
    def build_binary(cls, timeout_sec: int = 120, universal: bool = False) -> Path | None:
        """Synchronously execute build script or go build to produce atbsys binary."""
        if not cls.can_build():
            logger.warning("Cannot build atbsys: Go compiler or source files not found.")
            return None

        repo_root = cls.find_repo_root()
        if not repo_root:
            return None

        if universal:
            build_script = repo_root / "scripts" / "build_atbsys_universal.sh"
            if not build_script.exists():
                build_script = repo_root / "scripts" / "build_atbsys.sh"
        else:
            build_script = repo_root / "scripts" / "build_atbsys.sh"
            if not build_script.exists():
                build_script = repo_root / "scripts" / "build_atbsys_universal.sh"

        target_bin = Path.home() / ".local" / "share" / "atbcmder" / "bin" / BINARY_NAME

        try:
            if build_script.exists() and os.access(build_script, os.X_OK):
                logger.info("Executing build script: %s", build_script)
                res = subprocess.run(
                    [str(build_script)],
                    cwd=str(repo_root),
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                    check=False,
                )
            else:
                atbsys_dir = repo_root / "src" / "atbsys-bridge"
                if not atbsys_dir.exists():
                    atbsys_dir = repo_root / "atbsys-bridge"
                target_bin.parent.mkdir(parents=True, exist_ok=True)
                logger.info("Compiling atbsys directly using go build...")
                res = subprocess.run(
                    ["go", "build", "-ldflags=-s -w", "-o", str(target_bin), "."],
                    cwd=str(atbsys_dir),
                    env=cls._go_build_env(repo_root),
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                    check=False,
                )

            if res.returncode != 0:
                logger.error("Build failed (exit %d): %s\n%s", res.returncode, res.stdout, res.stderr)
                return None

            resolved = cls.find_binary()
            if resolved:
                logger.info("Successfully built atbsys at %s", resolved)
                return resolved

            if target_bin.is_file() and os.access(target_bin, os.X_OK):
                return target_bin.resolve()

        except subprocess.TimeoutExpired:
            logger.error("atbsys build timed out after %d seconds", timeout_sec)
        except Exception as exc:
            logger.error("Unexpected error compiling atbsys: %s", exc)

        return None

    @classmethod
    def build_binary_async(cls, parent: Optional[QObject] = None, universal: bool = False) -> QProcess | None:
        """Trigger asynchronous non-blocking compilation of atbsys via QProcess."""
        if not cls.can_build():
            logger.warning("Cannot start async build: Go compiler or source files not found.")
            return None

        repo_root = cls.find_repo_root()
        if not repo_root:
            return None

        if universal:
            build_script = repo_root / "scripts" / "build_atbsys_universal.sh"
            if not build_script.exists():
                build_script = repo_root / "scripts" / "build_atbsys.sh"
        else:
            build_script = repo_root / "scripts" / "build_atbsys.sh"
            if not build_script.exists():
                build_script = repo_root / "scripts" / "build_atbsys_universal.sh"

        target_bin = Path.home() / ".local" / "share" / "atbcmder" / "bin" / BINARY_NAME

        proc = QProcess(parent)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)

        if build_script.exists() and os.access(build_script, os.X_OK):
            proc.setWorkingDirectory(str(repo_root))
            proc.start(str(build_script), [])
        else:
            atbsys_dir = repo_root / "src" / "atbsys-bridge"
            if not atbsys_dir.exists():
                atbsys_dir = repo_root / "atbsys-bridge"
            target_bin.parent.mkdir(parents=True, exist_ok=True)
            qenv = QProcessEnvironment.systemEnvironment()
            for key, value in cls._go_build_env(repo_root).items():
                qenv.insert(key, value)
            proc.setProcessEnvironment(qenv)
            proc.setWorkingDirectory(str(atbsys_dir))
            proc.start("go", ["build", "-ldflags=-s -w", "-o", str(target_bin), "."])

        return proc

    @classmethod
    def ensure_available(cls, auto_build: bool = False) -> Path | None:
        """Find existing binary, or build it if missing and auto_build is True.

        Defaults to auto_build=False to guarantee the main UI thread never blocks on compilation.
        """
        binary = cls.find_binary()
        if binary:
            return binary

        if auto_build and cls.can_build():
            logger.info("atbsys binary missing; triggering build...")
            return cls.build_binary()

        return None


# Backward compatibility alias
MoleBridgeInstaller = AtbSysInstaller
