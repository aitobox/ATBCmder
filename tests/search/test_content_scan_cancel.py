"""Issue #231: the Deep Scan content loop must honour cancellation mid-file."""

from atbcmder.core import search_backends
from atbcmder.core.search_backends import DeepScanWorker


def test_content_scan_cancels_inside_chunk_loop(tmp_path, monkeypatch) -> None:
    target = tmp_path / "big.txt"
    # The needle sits far past the first 64 KiB chunk.
    target.write_text("x" * (512 * 1024) + "NEEDLE", encoding="utf-8")

    worker = DeepScanWorker(str(tmp_path), "*", content_text="NEEDLE")
    reads: list[int] = []
    real_open = open

    class _CancellingReader:
        def __init__(self, fh) -> None:
            self._fh = fh

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> None:
            self._fh.close()

        def read(self, size: int = -1) -> str:
            reads.append(size)
            worker.cancel()  # user presses Stop while this file is being read
            return self._fh.read(size)

    monkeypatch.setattr(
        search_backends, "open",
        lambda *a, **kw: _CancellingReader(real_open(*a, **kw)),
        raising=False,
    )
    found: list[str] = []
    finished: list[tuple[int, bool]] = []
    worker.file_found.connect(found.append)
    worker.finished_search.connect(lambda n, c: finished.append((n, c)))

    worker.run()

    assert len(reads) == 1, "scan kept reading chunks after cancel()"
    assert found == []
    assert finished == [(0, True)]


def test_content_scan_still_finds_text_when_not_cancelled(tmp_path) -> None:
    (tmp_path / "big.txt").write_text("x" * (200 * 1024) + "NEEDLE", encoding="utf-8")
    worker = DeepScanWorker(str(tmp_path), "*", content_text="NEEDLE")
    found: list[str] = []
    worker.file_found.connect(found.append)
    worker.run()
    assert found == [str(tmp_path / "big.txt")]
