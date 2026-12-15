#!/usr/bin/env python3
"""
Pyright baseline gate (issue #312).

Runs ``pyright --outputjson`` with the ``[tool.pyright]`` settings in
``pyproject.toml`` and compares its errors with ``pyright-baseline.json``.
Errors are keyed by file, rule and the message's first line and counted,
without line numbers, so unrelated edits that move code do not trip the gate.
The gate fails only
when a key appears more often than the baseline allows, i.e. on new errors.

Usage (from repo root)::

    conda run -n ATBCmder python -m scripts.ci.pyright_gate            # check
    conda run -n ATBCmder python -m scripts.ci.pyright_gate --update   # rewrite baseline

Run ``--update`` after fixing errors (to shrink the baseline) or after widening
``include``; never to accept a newly introduced error.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BASELINE_PATH = REPO_ROOT / "pyright-baseline.json"

Key = tuple[str, str, str]


def _pyright_cmd() -> list[str]:
    exe = shutil.which("pyright")
    return [exe] if exe else [sys.executable, "-m", "pyright"]


def collect_errors(report: dict, root: Path = REPO_ROOT) -> Counter[Key]:
    """Count pyright error diagnostics by (relative file, rule, message)."""
    counts: Counter[Key] = Counter()
    prefix = str(root) + "/"
    for diag in report.get("generalDiagnostics", []):
        if diag.get("severity") != "error":
            continue
        path = diag.get("file", "")
        if path.startswith(prefix):
            path = path[len(prefix):]
        # First line only: the indented detail lines vary with installed stubs.
        message = (diag.get("message") or "").partition("\n")[0].replace(prefix, "")
        counts[(path, diag.get("rule", ""), message)] += 1
    return counts


def run_pyright() -> dict:
    proc = subprocess.run(
        [*_pyright_cmd(), "--pythonpath", sys.executable, "--outputjson"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise SystemExit(f"pyright did not produce a JSON report (exit {proc.returncode})") from None


def load_baseline(path: Path | None = None) -> Counter[Key]:
    path = path or BASELINE_PATH
    if not path.exists():
        return Counter()
    data = json.loads(path.read_text(encoding="utf-8"))
    return Counter({(e["file"], e["rule"], e["message"]): e["count"] for e in data["errors"]})


def dump_baseline(counts: Counter[Key], path: Path | None = None) -> None:
    path = path or BASELINE_PATH
    errors = [
        {"file": f, "rule": r, "message": m, "count": n}
        for (f, r, m), n in sorted(counts.items())
    ]
    path.write_text(json.dumps({"errors": errors}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def new_errors(current: Counter[Key], baseline: Counter[Key]) -> Counter[Key]:
    """Errors present more often now than the baseline allows."""
    return current - baseline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--update", action="store_true", help="rewrite the baseline from the current errors")
    args = parser.parse_args(argv)

    report = run_pyright()
    if not report.get("summary", {}).get("filesAnalyzed"):
        print("pyright analyzed no files; check [tool.pyright] include in pyproject.toml")
        return 2
    current = collect_errors(report)
    if args.update:
        dump_baseline(current)
        print(f"Wrote {sum(current.values())} baseline errors to {BASELINE_PATH.name}")
        return 0

    baseline = load_baseline()
    added = new_errors(current, baseline)
    fixed = sum((baseline - current).values())
    print(f"pyright: {sum(current.values())} errors, baseline {sum(baseline.values())}")
    if fixed:
        print(f"{fixed} baseline errors are fixed; run with --update to shrink the baseline.")
    if added:
        print(f"{sum(added.values())} new errors:")
        for (path, rule, message), n in sorted(added.items()):
            print(f"  {path}: [{rule}] {message}" + (f" (x{n})" if n > 1 else ""))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
