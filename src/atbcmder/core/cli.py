"""
CLI argument parser — command-line options for the application.

Installed via ``__main__.py`` entry point. Supports all standard ATBCmder
Commander flags: ``-c``, ``-l``, ``-r``, ``--config``, ``--log``,
``--version``, ``--help``, plus positional path arguments.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CLIOptions:
    """Parsed command-line options."""
    active_path: Optional[str] = None       # -c or first positional arg
    left_path: Optional[str] = None          # -l
    right_path: Optional[str] = None         # -r
    config_dir: Optional[str] = None         # --config
    no_plugins: bool = False                 # --no-plugins
    debug_log: bool = False                  # --log
    start_terminal: bool = False             # -t
    version: bool = False                    # --version
    positional_paths: list[str] = field(default_factory=list)
    epub_reader: Optional[str] = None        # --epub-reader


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog="atbcmder",
        description="ATBCmder — a cross-platform file manager",
        add_help=True,
    )

    parser.add_argument(
        "-c", "--active",
        metavar="PATH",
        help="Open PATH in the active panel",
    )
    parser.add_argument(
        "-l", "--left",
        metavar="PATH",
        help="Open PATH in the left panel",
    )
    parser.add_argument(
        "-r", "--right",
        metavar="PATH",
        help="Open PATH in the right panel",
    )
    parser.add_argument(
        "-t", "--terminal",
        action="store_true",
        help="Start with embedded terminal open",
    )
    parser.add_argument(
        "--config",
        metavar="DIR",
        help="Use alternative config directory",
    )
    parser.add_argument(
        "--no-plugins",
        action="store_true",
        help="Start without loading plugins",
    )
    parser.add_argument(
        "--log",
        action="store_true",
        help="Enable debug logging to stdout",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print version and exit",
    )
    parser.add_argument(
        "--epub-reader",
        nargs="?",
        const="simple",
        default=None,
        choices=["webengine", "simple"],
        help="Force specific EPUB reader implementation",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Paths to open (first path → left panel, second → right)",
    )

    return parser


def parse_args(argv: Optional[list[str]] = None) -> CLIOptions:
    """Parse arguments and return :class:`CLIOptions`."""
    parser = create_parser()
    args = parser.parse_args(argv)

    opts = CLIOptions(
        active_path=args.active,
        left_path=args.left,
        right_path=args.right,
        config_dir=args.config,
        no_plugins=args.no_plugins,
        debug_log=args.log,
        start_terminal=args.terminal,
        version=args.version,
        epub_reader=args.epub_reader,
        positional_paths=args.paths,
    )

    # If no explicit left/right, use positional paths
    if opts.left_path is None and opts.positional_paths:
        opts.left_path = opts.positional_paths[0]
    if opts.right_path is None and len(opts.positional_paths) > 1:
        opts.right_path = opts.positional_paths[1]
    if opts.active_path is None and opts.left_path and not opts.right_path:
        opts.active_path = opts.left_path

    return opts