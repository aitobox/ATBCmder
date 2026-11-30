# Task: Disk Benchmark Tool

## Overview

Implement a built-in disk read/write speed benchmark. Tests sequential and random I/O performance to help users diagnose storage subsystem issues.

## Status

✅ Done (#325): engine in `tool/benchmark_tool.py`, dialog in `ui/disk_benchmark_dialog.py`, Tools > Disk Benchmark...
Not done: saving and comparing results as CSV (requirement 7, Phase 3 step 10).

## Requirements

### Functional
1. **Read Test** — read a large test file (temp file), measure throughput in MB/s
2. **Write Test** — write a temp file, measure sequential write throughput
3. **Random I/O Test** — random 4KB reads/writes, measure IOPS and latency
4. **Test File Size Config** — 100MB / 1GB / 10GB (larger = more accurate but slower)
5. **Multiple Drives** — select target directory/disk to benchmark
6. **Result Display** — show MB/s, IOPS, average/peak latency as a bar chart or table
7. **Compare** — save benchmark results, compare against previous runs
8. **Progress Bar** — show progress during test (with cancel button)
9. **Buffer Size Config** — test with different I/O sizes (4K, 64K, 1M, 16M)

## Architecture

```
src/atbcmder/
├── tool/
│   └── benchmark_tool.py    # Benchmark logic (QThread-based)
└── ui/
    └── benchmark_dialog.py  # Dialog with controls and results display
```

### Core Logic

```python
class BenchmarkWorker(QObject):
    progress = Signal(int)
    result_ready = Signal(BenchmarkResult)

    def run_sequential_write(self, path, size, buffer_size):
        # Write random data, measure throughput
    def run_sequential_read(self, path, size, buffer_size):
        # Read back, measure throughput
    def run_random_io(self, path, size, io_size):
        # Random 4KB reads/writes, measure IOPS
```

## Implementation Plan

### Phase 1: Benchmark Engine (1 session)
1. Create `BenchmarkResult` dataclass
2. Implement `BenchmarkWorker` — sequential read/write test using OS-level I/O
3. Implement `BenchmarkWorker` — random IOPS test
4. Run in `QThread` to keep UI responsive

### Phase 2: UI (1 session)
5. Create `BenchmarkDialog` — drive selector, config (size, buffer), "Start" button
6. Add live progress bar and speed display
7. Add results table/chart

### Phase 3: Integration (1 session)
8. Add menu item: Tools → Disk Benchmark
9. Register `cm_DiskBenchmark` command
10. Add save/load benchmark results as CSV

## Dependencies

- `psutil` — disk partition info (optional, cross-platform)
- `os`, `io` — stdlib for I/O

## Files Affected

- `src/atbcmder/tool/benchmark_tool.py` — new file
- `src/atbcmder/ui/benchmark_dialog.py` — new file
- `src/atbcmder/ui/main_window.py` — add menu item
