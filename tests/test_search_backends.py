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
