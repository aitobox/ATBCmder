#!/usr/bin/env python3
"""
Build translations: mine upstream .po files and compile to .mo.

Convenience wrapper that runs mine_translations then compile_mo in one step.

Usage::

    # Build all languages:
    python -m scripts.build_translations

    # Build specific languages:
    python -m scripts.build_translations --languages zh_CN de fr
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build_translations",
        description="Mine upstream Pascal .po catalogs and compile to .mo.",
    )
    parser.add_argument("--languages", nargs="*", default=None,
                        help="Specific language codes; default: all discovered")
    args = parser.parse_args(argv)

    # Step 1: mine translations
    mine_args: list[str] = ["--source-language-dir", ".doublecmd/language"]
    if args.languages:
        mine_args.extend(["--languages", *args.languages])

    print("=== Step 1: Mining upstream translations ===")
    result = subprocess.run(
        [sys.executable, "-m", "scripts.mine_translations", *mine_args],
        cwd=str(Path(__file__).parent.parent),
    )
    if result.returncode != 0:
        print(f"mine_translations failed (exit {result.returncode})", file=sys.stderr)
        return result.returncode

    # Step 2: compile .mo files
    compile_args: list[str] = []
    if args.languages:
        compile_args = ["--languages", *args.languages]

    print("\n=== Step 2: Compiling .mo files ===")
    result = subprocess.run(
        [sys.executable, "-m", "scripts.compile_mo", *compile_args],
        cwd=str(Path(__file__).parent.parent),
    )
    if result.returncode != 0:
        print(f"compile_mo failed (exit {result.returncode})", file=sys.stderr)
        return result.returncode

    print("\n=== Done! ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
