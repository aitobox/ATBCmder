"""Check or repair cloud SDK imports in the interpreter used by Nuitka."""

from __future__ import annotations

import argparse
import importlib
from pathlib import Path
import subprocess
import sys


CLOUD_DEPENDENCIES: tuple[tuple[str, str], ...] = (
    ("dropbox", "dropbox>=11.36.0"),
    ("stone.backends.python_rsrc", "stone"),
    ("googleapiclient.discovery", "google-api-python-client>=2.100.0"),
    ("google.auth", "google-auth"),
    ("google_auth_oauthlib.flow", "google-auth-oauthlib>=1.1.0"),
    ("google_auth_httplib2", "google-auth-httplib2"),
)


def missing_dependencies() -> list[str]:
    """Return install requirements for missing or unloadable cloud modules."""
    missing: list[str] = []
    for module, requirement in CLOUD_DEPENDENCIES:
        try:
            importlib.import_module(module)
        except (ImportError, OSError) as exc:
            print(f"Cloud dependency {module} could not load: {exc}", file=sys.stderr)
            missing.append(requirement)
    return missing


def main(argv: list[str] | None = None) -> int:
    """Check imports; optionally install failures and recheck in a new process."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Install missing cloud SDK dependencies before compiling")
    args = parser.parse_args(argv)
    missing = missing_dependencies()
    if not missing:
        print("Cloud SDK imports verified.")
        return 0
    if not args.install:
        print("Cloud dependencies are unavailable. Rerun with --install in the build environment.", file=sys.stderr)
        return 1
    try:
        result = subprocess.run([sys.executable, "-m", "pip", "install", *missing], check=False)
        if result.returncode:
            return result.returncode
        # SDK imports may have left partially initialized modules in this process.
        # A fresh interpreter also confirms installation used the right environment.
        return subprocess.run([sys.executable, str(Path(__file__).resolve())], check=False).returncode
    except OSError as exc:
        print(f"Could not repair cloud dependencies: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
