#!/usr/bin/env python3
"""
Hard-coded interface colour gate (issue #457).

Counts hex colours (``#RGB``, ``#RRGGBB``, ``#AARRGGBB``) written in string
literals under ``src/atbcmder`` and compares the count per file with
``color-baseline.json``. Such colours do not follow dark mode, Increase
Contrast or the accent colour; theme tokens do. The gate fails only when a
file holds more colours than its baseline allows, so the number can only
fall. It follows the pattern of :mod:`scripts.ci.pyright_gate`.

Document content and syntax highlighting colours are not interface colours.
Files that hold them are listed under ``excluded`` in the baseline, each with
the reason, and are not counted.

Usage (from repo root)::

    conda run -n ATBCmder python -m scripts.ci.color_gate            # check
    conda run -n ATBCmder python -m scripts.ci.color_gate --update   # rewrite counts

Run ``--update`` after removing colours (to shrink the baseline); never to
accept a newly added one. To exclude a file, add it to ``excluded`` with a
reason and run ``--update``.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import re
import tokenize
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPO_ROOT / "src" / "atbcmder"
BASELINE_PATH = REPO_ROOT / "color-baseline.json"

# A hex colour inside a string: not part of a longer word, so "#1" in "Queue #1"
# and URL fragments like "#section" do not count.
HEX_COLOR = re.compile(r"(?<![0-9A-Za-z&])#(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})(?![0-9A-Za-z_])")


def _docstring_starts(source: str) -> set[tuple[int, int]]:
    """Positions of bare string statements (docstrings), which hold prose such as "#452"."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    return {
        (node.lineno, node.col_offset)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    }


def count_colors(source: str) -> int:
    """Hex colours in the string literals of *source*; comments and docstrings are ignored."""
    total = 0
    skip = _docstring_starts(source)
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type == tokenize.STRING and tok.start in skip:
                continue
            if tok.type == tokenize.STRING or getattr(tokenize, "FSTRING_MIDDLE", -1) == tok.type:
                total += len(HEX_COLOR.findall(tok.string))
    except (tokenize.TokenError, SyntaxError):
        # Fall back to a plain scan rather than letting a parse error hide colours.
        total = len(HEX_COLOR.findall(source))
    return total


def scan(root: Path = SOURCE_ROOT, repo: Path = REPO_ROOT) -> Counter[str]:
    counts: Counter[str] = Counter()
    for path in sorted(root.rglob("*.py")):
        n = count_colors(path.read_text(encoding="utf-8"))
        if n:
            counts[path.relative_to(repo).as_posix()] = n
    return counts


def load_baseline(path: Path | None = None) -> tuple[Counter[str], dict[str, str]]:
    path = path or BASELINE_PATH
    if not path.exists():
        return Counter(), {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return Counter(data.get("files", {})), dict(data.get("excluded", {}))


def dump_baseline(counts: Counter[str], excluded: dict[str, str], path: Path | None = None) -> None:
    path = path or BASELINE_PATH
    data = {
        "excluded": dict(sorted(excluded.items())),
        "files": {f: n for f, n in sorted(counts.items()) if f not in excluded},
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def over_baseline(current: Counter[str], baseline: Counter[str], excluded: dict[str, str]) -> dict[str, tuple[int, int]]:
    """Files holding more colours than the baseline allows: {file: (now, allowed)}."""
    return {
        f: (n, baseline.get(f, 0))
        for f, n in sorted(current.items())
        if f not in excluded and n > baseline.get(f, 0)
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--update", action="store_true", help="rewrite the per-file counts from the current code")
    args = parser.parse_args(argv)

    current = scan()
    baseline, excluded = load_baseline()
    missing_reason = [f for f, why in excluded.items() if not str(why).strip()]
    if missing_reason:
        print("Excluded files need a reason in color-baseline.json:")
        for f in missing_reason:
            print(f"  {f}")
        return 2
    if args.update:
        dump_baseline(current, excluded)
        kept = sum(n for f, n in current.items() if f not in excluded)
        print(f"Wrote {kept} baseline colours in {len([f for f in current if f not in excluded])} files "
              f"to {BASELINE_PATH.name}")
        return 0

    counted = {f: n for f, n in current.items() if f not in excluded}
    total, allowed = sum(counted.values()), sum(baseline.values())
    print(f"hard-coded colours: {total}, baseline {allowed}")
    fixed = sum(max(0, n - counted.get(f, 0)) for f, n in baseline.items())
    if fixed:
        print(f"{fixed} baseline colours are gone; run with --update to shrink the baseline.")
    added = over_baseline(current, baseline, excluded)
    if added:
        print("New hard-coded colours; use theme tokens (ThemeManager.instance().tokens()) instead:")
        for f, (now, was) in added.items():
            print(f"  {f}: {now} (baseline {was})")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
