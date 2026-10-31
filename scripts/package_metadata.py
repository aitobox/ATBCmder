#!/usr/bin/env python3
"""Resolve package metadata consistently for local, tagged and CI builds."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tomllib
from typing import Mapping


def git_value(root: Path, *args: str) -> str:
    """Read optional Git metadata without treating a source archive as a repo."""
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=10)
    return result.stdout.strip() if result.returncode == 0 else ""


def resolve_metadata(root: Path, environ: Mapping[str, str]) -> dict[str, str]:
    """Use the source version and reject tags that would mislabel its contents."""
    with (root / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("package version must have three numeric components")
    tag = environ.get("RELEASE_TAG", "").strip()
    if not tag:
        candidate = git_value(root, "describe", "--tags", "--exact-match")
        if re.fullmatch(r"v?\d+\.\d+\.\d+", candidate):
            tag = candidate
    if tag and tag.removeprefix("v") != version:
        raise ValueError(f"release tag {tag!r} does not match source version {version}")
    build = environ.get("BUILD_NUMBER", "").strip()
    if not build:
        if git_value(root, "rev-parse", "--is-shallow-repository") == "true":
            raise ValueError("set BUILD_NUMBER or fetch full Git history before packaging")
        build = git_value(root, "rev-list", "--count", "HEAD") or "1"
    if not re.fullmatch(r"[0-9]+", build) or int(build) <= 0:
        raise ValueError("BUILD_NUMBER must be a positive integer")
    return {"version": version, "build_number": str(int(build))}


def check_runtime() -> None:
    """Check the Python environment actually used by Nuitka, including old venvs."""
    import PySide6
    target = tuple(int(part) for part in os.environ.get("MACOSX_DEPLOYMENT_TARGET", "12.0").split("."))
    qt = tuple(int(part) for part in PySide6.__version__.split(".")[:2])
    if target < (12, 0):
        raise ValueError("the packaged application requires macOS 12.0 or later")
    if target < (13, 0) and qt >= (6, 10):
        raise ValueError("Qt 6.10 or later requires macOS 13; install the project's PySide6 constraints for macOS 12")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--shell", action="store_true", help="print version and build number separated by a space")
    parser.add_argument("--check-runtime", action="store_true", help="validate the Nuitka Python environment")
    parser.add_argument("--bundle", type=Path, help="reject an app compiled from a different source version")
    args = parser.parse_args()
    try:
        metadata = resolve_metadata(args.root, os.environ)
        if args.check_runtime:
            check_runtime()
        if args.bundle:
            with (args.bundle / "Contents/Info.plist").open("rb") as stream:
                bundle_version = plistlib.load(stream).get("CFBundleShortVersionString")
            if bundle_version != metadata["version"]:
                raise ValueError(f"bundle version {bundle_version!r} does not match source version {metadata['version']}; rebuild the app")
    except (OSError, ValueError, KeyError, ImportError, subprocess.SubprocessError) as error:
        print(f"Package metadata error: {error}", file=sys.stderr)
        return 1
    print(f"{metadata['version']} {metadata['build_number']}" if args.shell else json.dumps(metadata))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
