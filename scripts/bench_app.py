"""End-to-end performance benchmark for the paths a user waits on.

Each sample is a fresh process that runs the real ``atbcmder.main.main()``
(isolated config, offscreen Qt) and times:

* startup     process start -> main window up and both panels listed
* open_large  active panel navigates into a directory of N files -> listed
* paint       first full paint of the panel view after open_large
* sort_*      re-sorting the large listing by size / extension / name
* refresh     re-listing the large directory (F9)
* watch_*     one file in the large directory created / modified / deleted by
              another program -> shown in the panel (watcher path)
* memory      RSS at ready, after the large listing, and after leaving it

Every sample also counts errors (wrong row count, unsorted result), so a fast
number from work that never happened is reported as an error, not a win.

Usage (repo root):
    PYTHONPATH=src conda run -n ATBCmder python scripts/bench_app.py --runs 5
    PYTHONPATH=src conda run -n ATBCmder python scripts/bench_app.py --runs 5 --files 100000 --json out.json
"""
from __future__ import annotations

import time

_T0 = time.perf_counter()

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BENCH_ROOT = REPO / "build" / "bench"


def _rss_mb() -> float:
    """Current resident set size in MiB (macOS/Linux via ps; no extra deps)."""
    out = subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())], text=True)
    return int(out.strip()) / 1024


def make_dataset(n: int) -> Path:
    """Create (once) a flat directory of n small files with varied names, sizes and extensions."""
    target = BENCH_ROOT / f"flat{n}"
    marker = target / ".complete"
    if marker.exists():
        return target
    target.mkdir(parents=True, exist_ok=True)
    exts = ["txt", "jpg", "png", "py", "md", "log", "json", "pdf", "zip", "mp3", "", "tar.gz"]
    for i in range(n):
        ext = exts[i % len(exts)]
        name = f"file_{(i * 7919) % n:07d}" + (f".{ext}" if ext else "")
        (target / name).write_bytes(b"x" * (i % 4096))
    for i in range(n // 100):
        (target / f"dir_{i:05d}").mkdir(exist_ok=True)
    marker.touch()
    return target


# ───────────────────────── sampling profiler (--profile) ─────────────────────────

class Sampler:
    """Samples every thread's Python stack; tallies self and inclusive hits per phase."""

    def __init__(self, interval: float = 0.001) -> None:
        import collections
        import threading
        self.phase = "import"
        self.interval = interval
        self.self_hits: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.incl_hits: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.totals: collections.Counter = collections.Counter()
        self._stop = threading.Event()
        self._me = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        import threading
        self._me = threading.get_ident()
        while not self._stop.is_set():
            phase = self.phase
            for tid, frame in sys._current_frames().items():
                if tid == self._me:
                    continue
                seen = set()
                leaf = True
                f = frame
                while f is not None:
                    code = f.f_code
                    key = f"{Path(code.co_filename).name}:{code.co_firstlineno}:{code.co_name}"
                    if leaf:
                        if code.co_name in ("wait", "_wait_for_tstate_lock", "select", "sleep", "get"):
                            break  # idle thread, not work
                        self.self_hits[phase][key] += 1
                        self.totals[phase] += 1
                        leaf = False
                    if key not in seen:
                        self.incl_hits[phase][key] += 1
                        seen.add(key)
                    f = f.f_back
            time.sleep(self.interval)

    def report(self, top: int = 25) -> str:
        self._stop.set()
        lines = []
        for phase, total in self.totals.items():
            lines.append(f"\n=== {phase}: {total} busy samples")
            lines.append("  self%  incl%  function")
            incl = self.incl_hits[phase]
            for key, n in self.self_hits[phase].most_common(top):
                lines.append(f"  {100 * n / total:5.1f}  {100 * incl[key] / total:5.1f}  {key}")
            lines.append("  -- top inclusive --")
            for key, n in incl.most_common(top):
                lines.append(f"  {'':5}  {100 * n / total:5.1f}  {key}")
        return "\n".join(lines)


SAMPLER: Sampler | None = Sampler() if os.environ.get("BENCH_PROFILE") else None


def _phase(name: str) -> None:
    if SAMPLER is not None:
        SAMPLER.phase = name


# ───────────────────────── child: watcher latency ─────────────────────────

PROBE = "zz_bench_probe.txt"


def watch_changes(app, model, large: Path, expected_rows: int, result: dict, errors: list[str]) -> None:
    """Change one file in the large folder from outside the app; time until the panel shows it.

    ``watch_<change>_s`` runs from the change on disk until the listing shows it
    and the event loop is idle again: FSEvents latency, the 400 ms debounce and
    the refresh work. ``watch_<change>_work_s`` is the part after the debounce
    timer fired. The probe file is removed again, so the dataset is unchanged.
    """
    from PySide6.QtCore import QEventLoop, QTimer

    probe = large / PROBE
    fired: list[float] = []
    timer = model._refresh_timer
    # Stamp the debounce timeout before the model's own slot runs.
    slot = getattr(model, "_on_refresh_timer", None) or model._do_refresh
    timer.timeout.disconnect()
    timer.timeout.connect(lambda: fired.append(time.perf_counter()))
    timer.timeout.connect(slot)
    signals = (model.modelReset, model.dataChanged, model.layoutChanged, model.rowsInserted, model.rowsRemoved)

    def wait_shown(pred, timeout: float = 10.0) -> float | None:
        """perf_counter once *pred* holds after a model update and the loop settled; None on timeout."""
        loop = QEventLoop()
        done: list[float] = []

        def check(*_args: object) -> None:
            if not done and pred():
                done.append(0.0)
                QTimer.singleShot(0, lambda: (done.__setitem__(0, time.perf_counter()), loop.quit()))

        for sig in signals:
            sig.connect(check)
        QTimer.singleShot(int(timeout * 1000), loop.quit)
        loop.exec()
        for sig in signals:
            sig.disconnect(check)
        return done[0] if done and done[0] else None

    def entry(name: str):
        row = model.index_of_name(name)
        return model.entry_at(row) if row >= 0 else None

    changes = [
        ("create", lambda: probe.write_bytes(b"x"),
         lambda: model.rowCount() == expected_rows + 1 and entry(PROBE) is not None),
        ("modify", lambda: probe.open("ab").write(b"more"),
         lambda: (e := entry(PROBE)) is not None and e.size == 5),
        ("delete", probe.unlink,
         lambda: model.rowCount() == expected_rows and entry(PROBE) is None),
    ]
    try:
        for _ in range(20):
            app.processEvents()
        for name, change, shown in changes:
            fired.clear()
            t = time.perf_counter()
            change()
            end = wait_shown(shown)
            if end is None:
                errors.append(f"watch_{name}: change never shown")
                continue
            result[f"watch_{name}_s"] = end - t
            result[f"watch_{name}_work_s"] = end - fired[-1] if fired else 0.0
            if not wait_idle(model):
                errors.append(f"watch_{name}: refresh never finished")
    finally:
        probe.unlink(missing_ok=True)


def wait_idle(model, timeout: float = 10.0) -> bool:
    """Let the refresh timer and any load finish."""
    from PySide6.QtCore import QCoreApplication
    deadline = time.perf_counter() + timeout
    while model._refresh_timer.isActive() or model.is_loading:
        if time.perf_counter() > deadline:
            return False
        QCoreApplication.processEvents()
        time.sleep(0.005)
    return True


# ───────────────────────── child: one measured sample ─────────────────────────

def child(large: Path, expected_rows: int) -> None:
    small = Path(tempfile.mkdtemp(prefix="atb-bench-small-"))
    for i in range(20):
        (small / f"f{i}.txt").write_text("x")
    os.environ["ATBCMDER_CONFIG_PATH"] = tempfile.mkdtemp(prefix="atb-bench-cfg-")
    os.environ["ATB_LICENSE_MOCK"] = "TRIAL_ACTIVE"
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.argv = ["atbcmder"]

    import atbcmder.main as app_main
    t_import = time.perf_counter()
    _phase("startup")
    cfg = app_main._initialize_configuration()
    cfg.set("panels", "left_path", str(small))
    cfg.set("panels", "right_path", str(small))
    cfg.set("tutorial", "welcome_shown", True)
    cfg.save()

    from PySide6.QtCore import QEventLoop, Qt, QTimer
    from PySide6.QtWidgets import QApplication

    result: dict[str, float | int | str] = {"errors": 0}
    errors: list[str] = []

    def wait(pred, timeout: float = 120.0) -> bool:
        if pred():
            return True
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(2)
        timer.timeout.connect(lambda: pred() and loop.quit())
        deadline = QTimer()
        deadline.setSingleShot(True)
        deadline.timeout.connect(loop.quit)
        timer.start()
        deadline.start(int(timeout * 1000))
        loop.exec()
        timer.stop()
        return pred()

    def scenario(app: QApplication) -> int:
        from atbcmder.ui.main_window import MainWindow
        win = next(w for w in app.topLevelWidgets() if isinstance(w, MainWindow))
        left, right = win.left_panel, win.right_panel

        def listed(panel, path: str, rows: int | None = None) -> bool:
            m = panel.current_model()
            return (m.current_path == path and not m.is_loading
                    and (rows is None or m.rowCount() == rows))

        if not wait(lambda: listed(left, str(small)) and listed(right, str(small))):
            errors.append("startup listing never finished")
        result["startup_s"] = time.perf_counter() - _T0
        result["import_s"] = t_import - _T0
        result["rss_ready_mb"] = _rss_mb()

        model, view = left.current_model(), left.current_view()
        _phase("open_large")
        t = time.perf_counter()
        model.navigate_to(str(large))
        if not wait(lambda: listed(left, str(large), expected_rows)):
            errors.append(f"open_large: rows={model.rowCount()} expected={expected_rows}")
        result["open_large_s"] = time.perf_counter() - t
        t = time.perf_counter()
        view.viewport().grab()
        result["paint_s"] = time.perf_counter() - t
        result["rss_large_mb"] = _rss_mb()

        _phase("sort")
        from atbcmder.core.fs_entry import COL_IDX
        for col in ("size", "ext", "name"):
            t = time.perf_counter()
            model.sort(COL_IDX[col], Qt.SortOrder.AscendingOrder)
            wait(lambda: not model.is_loading)
            result[f"sort_{col}_s"] = time.perf_counter() - t
            if col == "size":
                sizes = [e.size for e in model.entries if not e.is_dir and e.name != ".."]
                if any(a > b for a, b in zip(sizes, sizes[1:], strict=False)):
                    errors.append("sort_size: not ascending")
            if model.rowCount() != expected_rows:
                errors.append(f"sort_{col}: rows changed to {model.rowCount()}")

        _phase("refresh")
        t = time.perf_counter()
        model.refresh()
        wait(lambda: model.is_loading, 2.0)
        if not wait(lambda: listed(left, str(large), expected_rows)):
            errors.append("refresh never finished")
        result["refresh_s"] = time.perf_counter() - t

        _phase("watch")
        watch_changes(app, model, large, expected_rows, result, errors)

        _phase("leave")
        model.navigate_to(str(small))
        wait(lambda: listed(left, str(small)))
        import gc
        gc.collect()
        for _ in range(20):
            app.processEvents()
        result["rss_after_leave_mb"] = _rss_mb()
        result["errors"] = len(errors)
        if errors:
            result["error_detail"] = "; ".join(errors)
        return 0

    original_exec = QApplication.exec

    def bench_exec(*_args: object) -> int:
        app = QApplication.instance()
        QTimer.singleShot(0, lambda: (scenario(app), app.quit()))
        return original_exec()

    QApplication.exec = bench_exec  # main() calls app.exec(); run the scenario inside its loop
    try:
        app_main.main()
    except SystemExit:
        pass
    print("BENCH " + json.dumps(result), flush=True)
    if SAMPLER is not None:
        Path(os.environ["BENCH_PROFILE"]).write_text(SAMPLER.report())
    import shutil
    shutil.rmtree(small, ignore_errors=True)
    shutil.rmtree(os.environ["ATBCMDER_CONFIG_PATH"], ignore_errors=True)
    os._exit(0)


# ───────────────────────── parent: N samples, summary ─────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--files", type=int, default=50_000)
    ap.add_argument("--json", type=Path, help="write all samples + summary here")
    ap.add_argument("--profile", type=Path, help="one profiled run (not for timing); report to this file")
    ap.add_argument("--child", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--rows", type=int, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.child:
        child(args.child, args.rows)
        return 0

    large = make_dataset(args.files)
    rows = sum(1 for _ in os.scandir(large) if not _.name.startswith(".")) + 1  # + ".."
    samples = []
    env = dict(os.environ)
    if args.profile:
        env["BENCH_PROFILE"] = str(args.profile.resolve())
        args.runs = 1
    for i in range(args.runs):
        out = subprocess.run([sys.executable, __file__, "--child", str(large), "--rows", str(rows)],
                             capture_output=True, text=True, env=env, timeout=600)
        line = next((ln for ln in out.stdout.splitlines() if ln.startswith("BENCH ")), None)
        if line is None:
            print(out.stdout[-2000:], out.stderr[-4000:], file=sys.stderr)
            raise SystemExit(f"run {i}: child produced no result (exit {out.returncode})")
        sample = json.loads(line[6:])
        samples.append(sample)
        print(f"run {i + 1}/{args.runs}: " + " ".join(
            f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in sample.items()), flush=True)

    keys = [k for k, v in samples[0].items() if isinstance(v, (int, float)) and k != "errors"]
    summary = {k: {"median": statistics.median(s[k] for s in samples),
                   "min": min(s[k] for s in samples), "max": max(s[k] for s in samples)} for k in keys}
    summary["errors"] = sum(s["errors"] for s in samples)
    print(f"\n{'metric':<20}{'median':>10}{'min':>10}{'max':>10}   ({args.runs} runs, {rows - 1} entries)")
    for k in keys:
        s = summary[k]
        print(f"{k:<20}{s['median']:>10.3f}{s['min']:>10.3f}{s['max']:>10.3f}")
    print(f"{'errors':<20}{summary['errors']:>10}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"files": args.files, "samples": samples, "summary": summary}, indent=2))
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
