import pytest
from atbcmder.platform.macos import build_mdfind_query

def test_build_mdfind_query_empty():
    query = build_mdfind_query("")
    assert query == ""

def test_build_mdfind_query_pattern_only():
    query = build_mdfind_query("*.py")
    assert query == '(kMDItemDisplayName == "*.py"c)'

def test_build_mdfind_query_multiple_patterns():
    query = build_mdfind_query("*.py; *.txt")
    assert query == '(kMDItemDisplayName == "*.py"c || kMDItemDisplayName == "*.txt"c)'

def test_build_mdfind_query_content_only():
    query = build_mdfind_query("", "foo")
    assert query == 'kMDItemTextContent == "*foo*"c'

def test_build_mdfind_query_all():
    query = build_mdfind_query("*.py", "foo", min_size=1024, max_size=2048, days_old=5)
    assert 'kMDItemDisplayName == "*.py"c' in query
    assert 'kMDItemTextContent == "*foo*"c' in query
    assert 'kMDItemFSSize >= 1024' in query
    assert 'kMDItemFSSize <= 2048' in query
    assert 'kMDItemFSContentChangeDate >= $time.today(-5)' in query


def test_build_mdfind_query_fuzzy_substring():
    query = build_mdfind_query("test")
    assert query == '(kMDItemDisplayName == "*test*"c)'
    query_multi = build_mdfind_query("test; *.log")
    assert query_multi == '(kMDItemDisplayName == "*test*"c || kMDItemDisplayName == "*.log"c)'


def test_build_mdfind_query_regex():
    query = build_mdfind_query("^test_.*\\.py$", is_regex=True)
    assert query == ""


def test_deep_scan_worker_fuzzy_and_wildcard(tmp_path):
    from atbcmder.core.search_backends import DeepScanWorker
    (tmp_path / "my_test_file.txt").write_text("a")
    (tmp_path / "test.py").write_text("b")
    (tmp_path / "other.doc").write_text("c")

    found = []
    worker = DeepScanWorker(str(tmp_path), pattern="test", is_regex=False)
    worker.file_found.connect(found.append)
    worker.run()

    basenames = [f.split("/")[-1] for f in found]
    assert "my_test_file.txt" in basenames
    assert "test.py" in basenames
    assert "other.doc" not in basenames


def test_deep_scan_worker_regex(tmp_path):
    from atbcmder.core.search_backends import DeepScanWorker
    (tmp_path / "file_123.txt").write_text("1")
    (tmp_path / "file_abc.txt").write_text("2")
    (tmp_path / "file_456.py").write_text("3")

    found = []
    worker = DeepScanWorker(str(tmp_path), pattern=r"^file_\d+\.txt$", is_regex=True)
    worker.file_found.connect(found.append)
    worker.run()

    basenames = [f.split("/")[-1] for f in found]
    assert basenames == ["file_123.txt"]


def test_deep_scan_worker_star_with_regex(tmp_path):
    from atbcmder.core.search_backends import DeepScanWorker
    (tmp_path / "a.txt").write_text("1")
    (tmp_path / "b.py").write_text("2")

    found = []
    worker = DeepScanWorker(str(tmp_path), pattern="*", is_regex=True)
    worker.file_found.connect(found.append)
    worker.run()

    assert len(found) == 2


def test_deep_scan_worker_invalid_regex(tmp_path):
    from atbcmder.core.search_backends import DeepScanWorker
    (tmp_path / "a.txt").write_text("1")

    found = []
    progress_msgs = []
    worker = DeepScanWorker(str(tmp_path), pattern="[unclosed", is_regex=True)
    worker.file_found.connect(found.append)
    worker.progress.connect(progress_msgs.append)
    worker.run()

    assert len(found) == 0
    assert any("Invalid regular expression" in msg for msg in progress_msgs)


def test_compile_search_regex():
    from atbcmder.core.search_backends import compile_search_regex

    # Empty and wildcards match all
    rx, err = compile_search_regex("")
    assert rx is None and err is None
    rx, err = compile_search_regex("*")
    assert rx is None and err is None
    rx, err = compile_search_regex(".*")
    assert rx is None and err is None

    # Glob-style pattern with leading star
    rx, err = compile_search_regex("*hotkeys*")
    assert err is None
    assert rx is not None
    assert rx.search("page_hotkeys.py")
    assert rx.search("hotkeys.py")
    assert not rx.search("other.py")

    # Semicolon separated glob pattern in regex mode
    rx, err = compile_search_regex("*.py; *.txt")
    assert err is None
    assert rx is not None
    assert rx.search("main.py")
    assert rx.search("notes.txt")
    assert not rx.search("archive.zip")

    # Pure regex unchanged
    rx, err = compile_search_regex(r"^test_.*\.py$")
    assert err is None
    assert rx is not None
    assert rx.search("test_foo.py")
    assert not rx.search("foo_test_foo.py")

    # Invalid regex still reports error
    rx, err = compile_search_regex("[unclosed")
    assert rx is None
    assert err is not None
    assert "unterminated" in err


def test_deep_scan_worker_glob_pattern_in_regex_mode(tmp_path):
    from atbcmder.core.search_backends import DeepScanWorker
    (tmp_path / "page_hotkeys.py").write_text("1")
    (tmp_path / "hotkeys.py").write_text("2")
    (tmp_path / "settings.py").write_text("3")

    found = []
    worker = DeepScanWorker(str(tmp_path), pattern="*hotkeys*", is_regex=True)
    worker.file_found.connect(found.append)
    worker.run()

    basenames = [f.split("/")[-1] for f in found]
    assert "page_hotkeys.py" in basenames
    assert "hotkeys.py" in basenames
    assert "settings.py" not in basenames

