"""Measure how long viewer panels take to open files, and how long they stall the GUI.

Fixtures are generated into a temporary directory, so runs are repeatable::

    QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m scripts.bench_viewer
    QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m scripts.bench_viewer --scale 5 markdown csv

Columns: ``load`` is the time :meth:`load` kept the GUI thread, ``paint`` the time to the
first paint after it, ``stall`` the longest event-loop gap until loading finished, and
``done`` the time until all content was in place (milliseconds).

``--scale`` multiplies the base sizes (1 MB of text, 5,000 archive members, ...). A font is
only measured when a CJK system font is found. RAW photos cannot be generated; pass real
files with ``--file``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Callable

CJK_FONTS = (
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
)
MB = 1_000_000


def _repeat(unit: Callable[[int], str], size: float) -> str:
    return "".join(unit(i) for i in range(max(1, int(size / len(unit(1000))))))


def make_markdown(folder: Path, scale: float) -> Path:
    prose = "Some *text* with **bold**, `code` and a [link](http://x.y) in a longer sentence. " * 4
    text = _repeat(lambda i: f"## Head {i}\n\n{prose}\n\n- a\n- b\n\n```python\nx = {i}\n```\n\n", scale * MB)
    return _write(folder / "doc.md", text)


def make_json(folder: Path, scale: float) -> Path:
    row = {"id": 1, "name": "item", "tags": ["a", "b"], "value": 1.5}
    return _write(folder / "data.json", json.dumps([row] * int(scale * MB / 64)))


def make_jsonl(folder: Path, scale: float) -> Path:
    return _write(folder / "data.jsonl", _repeat(lambda i: json.dumps({"id": i, "msg": "hello"}) + "\n", scale * MB))


def make_csv(folder: Path, scale: float) -> Path:
    return _write(folder / "table.csv", "a,b,c,d\n" + _repeat(lambda i: f"{i},name {i},{i * 0.5},x\n", scale * MB))


def make_xlsx(folder: Path, scale: float) -> Path:
    import openpyxl
    book = openpyxl.Workbook(write_only=True)
    sheet = book.create_sheet("Data")
    for i in range(int(5000 * scale)):
        sheet.append([i, f"name {i}", i * 0.5, "x"])
    path = folder / "book.xlsx"
    book.save(path)
    return path


def make_image(folder: Path, scale: float) -> Path:
    from PIL import Image
    side = int(3000 * scale ** 0.5)
    path = folder / "photo.jpg"
    Image.effect_noise((side, side), 60).convert("RGB").save(path, quality=90)
    return path


def make_pdf(folder: Path, scale: float) -> Path:
    from PySide6.QtGui import QPainter, QPdfWriter
    path = folder / "doc.pdf"
    writer = QPdfWriter(str(path))
    painter = QPainter(writer)
    for page in range(int(100 * scale)):
        if page:
            writer.newPage()
        for line in range(40):
            painter.drawText(300, 300 + line * 300, f"Page {page} line {line} with some text")
    painter.end()
    return path


def make_zip(folder: Path, scale: float) -> Path:
    path = folder / "many.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for i in range(int(5000 * scale)):
            archive.writestr(f"dir{i % 50}/file{i}.txt", "x")
    return path


def find_font(_folder: Path, _scale: float) -> Path | None:
    return next((Path(p) for p in CJK_FONTS if os.path.exists(p)), None)


FIXTURES: dict[str, Callable[[Path, float], Path | None]] = {
    "markdown": make_markdown, "json": make_json, "jsonl": make_jsonl, "csv": make_csv,
    "xlsx": make_xlsx, "image": make_image, "pdf": make_pdf, "zip": make_zip, "font": find_font,
}


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def measure(path: Path, limit_s: float) -> dict[str, float]:
    """Open *path* in its viewer panel; all values in milliseconds."""
    from PySide6.QtCore import QCoreApplication

    from atbcmder.ui.universal_viewer.latency import LoadTrace
    from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_resolution
    from atbcmder.core.file_type_registry import resolve_viewer_panel

    panel = panel_class_for_resolution(resolve_viewer_panel(str(path)), str(path), context="quickview")()
    panel.resize(900, 700)
    panel.show()
    for _ in range(5):
        QCoreApplication.processEvents()
    trace = LoadTrace(str(path))
    trace.watch(panel)
    start = last = time.perf_counter()
    panel.load(str(path))
    load = time.perf_counter() - start
    stall = 0.0
    while time.perf_counter() - start < limit_s:
        QCoreApplication.processEvents()
        now = time.perf_counter()
        stall, last = max(stall, now - last), now
        if "first_paint" in trace.timings and not panel.is_loading:
            break
    done = time.perf_counter() - start
    paint = trace.timings.get("first_paint", float("nan"))
    trace.stop()
    finished = not panel.is_loading
    panel.cleanup()
    panel.close()
    return {"load": load * 1000, "paint": paint, "stall": stall * 1000,
            "done": done * 1000 if finished else float("nan")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark viewer panel loads.")
    parser.add_argument("names", nargs="*", help=f"fixtures to run: {', '.join(FIXTURES)}")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--file", action="append", default=[], help="also measure this file")
    parser.add_argument("--limit", type=float, default=20.0, help="seconds to wait for one file")
    args = parser.parse_args(argv)
    unknown = set(args.names) - set(FIXTURES)
    if unknown:
        parser.error(f"unknown fixture: {', '.join(sorted(unknown))}")

    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory(prefix="atb_bench_") as tmp:
        paths = [(name, FIXTURES[name](Path(tmp), args.scale)) for name in args.names or FIXTURES]
        paths += [(Path(f).name, Path(f)) for f in args.file]
        print(f"{'file':<12}{'MB':>8}{'load':>9}{'paint':>9}{'stall':>9}{'done':>10}")
        for name, path in paths:
            if path is None:
                print(f"{name:<12} skipped: no fixture on this system")
                continue
            r = measure(path, args.limit)
            print(f"{name:<12}{path.stat().st_size / MB:>8.1f}{r['load']:>9.1f}{r['paint']:>9.1f}"
                  f"{r['stall']:>9.1f}{r['done']:>10.1f}", flush=True)
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
