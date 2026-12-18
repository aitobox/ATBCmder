"""Tests for upgrade manager core parsing and comparison logic."""

from unittest.mock import patch, MagicMock

from atbcmder.core.upgrade_manager import (
    VersionInfo,
    compare_versions,
    parse_version_from_filename,
)


def test_version_info_dataclass():
    info = VersionInfo(
        version="1.2.3",
        download_url="https://example.com/ATBCmder-1.2.3.dmg",
        filename="ATBCmder-1.2.3.dmg",
    )
    assert info.version == "1.2.3"
    assert info.download_url == "https://example.com/ATBCmder-1.2.3.dmg"
    assert info.filename == "ATBCmder-1.2.3.dmg"


def test_parse_version():
    assert parse_version_from_filename("ATBCmder-1.2.3.dmg") == "1.2.3"
    assert parse_version_from_filename("ATBCmder_1.2.3_macOS.dmg") == "1.2.3"
    assert parse_version_from_filename("atbcmder-0.1.0-arm64.dmg") == "0.1.0"
    assert parse_version_from_filename("random_file.zip") is None
    assert parse_version_from_filename("ATBCmder-1.2.dmg") is None
    assert parse_version_from_filename("") is None


def test_compare_versions():
    assert compare_versions("1.2.3", "1.2.3") == 0
    assert compare_versions("1.2.4", "1.2.3") == 1
    assert compare_versions("1.2.3", "1.3.0") == -1
    assert compare_versions("2.0.0", "1.9.9") == 1
    assert compare_versions("1.2.3.1", "1.2.3") == 1
    assert compare_versions("1.2.3", "1.2.3.1") == -1


# ── Task 3 tests ──────────────────────────────────────────────────────────────


@patch("urllib.request.urlopen")
def test_fetch_latest_version(mock_urlopen):
    """fetch_latest_version should parse the highest-versioned .dmg href."""
    from atbcmder.core.upgrade_manager import fetch_latest_version

    mock_response = mock_urlopen.return_value.__enter__.return_value
    mock_response.read.return_value = (
        b'<html><a href="https://dl.com/ATBCmder-1.5.0.dmg">download</a></html>'
    )

    info = fetch_latest_version("http://fake.url", 5)
    assert info is not None
    assert info.version == "1.5.0"
    assert info.download_url == "https://dl.com/ATBCmder-1.5.0.dmg"


@patch("urllib.request.urlopen")
def test_fetch_latest_version_picks_highest(mock_urlopen):
    """When multiple .dmg links are present, the highest version is returned."""
    from atbcmder.core.upgrade_manager import fetch_latest_version

    mock_response = mock_urlopen.return_value.__enter__.return_value
    mock_response.read.return_value = (
        b'<html>'
        b'<a href="https://dl.com/ATBCmder-1.4.0.dmg">old</a>'
        b'<a href="https://dl.com/ATBCmder-1.5.0.dmg">new</a>'
        b'<a href="https://dl.com/ATBCmder-1.3.0.dmg">older</a>'
        b"</html>"
    )

    info = fetch_latest_version("http://fake.url", 5)
    assert info is not None
    assert info.version == "1.5.0"


@patch("urllib.request.urlopen")
def test_fetch_latest_version_no_dmg(mock_urlopen):
    """Returns None when the page contains no recognisable .dmg href."""
    from atbcmder.core.upgrade_manager import fetch_latest_version

    mock_response = mock_urlopen.return_value.__enter__.return_value
    mock_response.read.return_value = b"<html><a href=\"notes.txt\">nothing</a></html>"

    info = fetch_latest_version("http://fake.url", 5)
    assert info is None


@patch("urllib.request.urlopen")
def test_fetch_latest_version_alist_api(mock_urlopen):
    """fetch_latest_version should query AList fs/list API for @s share URLs."""
    from atbcmder.core.upgrade_manager import fetch_latest_version

    mock_response = mock_urlopen.return_value.__enter__.return_value
    mock_response.read.return_value = (
        b'{"code":200,"message":"success","data":{"content":['
        b'{"name":"archive","is_dir":true},'
        b'{"name":"ATBCmder-1.4.2-arm64.dmg","size":138456225,"is_dir":false,"raw_url":"https://storage.aitobox.com/sd/bNAshV6G/ATBCmder/ATBCmder-1.4.2-arm64.dmg"}'
        b']}}'
    )

    # The listing holds an arm64 DMG, so ask for arm64 explicitly: on an Intel Mac the
    # default (this machine's architecture) would rightly skip it.
    info = fetch_latest_version("https://storage.aitobox.com/@s/bNAshV6G/ATBCmder", 5, arch="arm64")
    assert info is not None
    assert info.version == "1.4.2"
    assert info.filename == "ATBCmder-1.4.2-arm64.dmg"
    assert info.download_url == "https://storage.aitobox.com/sd/bNAshV6G/ATBCmder/ATBCmder-1.4.2-arm64.dmg"


def test_fetch_worker_instantiation():
    """FetchWorker can be instantiated with a URL string."""
    from atbcmder.core.upgrade_manager import FetchWorker

    worker = FetchWorker("http://example.com")
    assert worker.url == "http://example.com"


def test_download_worker_instantiation():
    """DownloadWorker can be instantiated; cancel() sets _is_cancelled."""
    from atbcmder.core.upgrade_manager import DownloadWorker

    worker = DownloadWorker("http://example.com/file.dmg", "/tmp/file.dmg")
    assert worker.url == "http://example.com/file.dmg"
    assert worker.dest_path == "/tmp/file.dmg"
    assert worker._is_cancelled is False
    worker.cancel()
    assert worker._is_cancelled is True


# --- Properties -------------------------------------------------------------

from hypothesis import example, given  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from tests._strategies import digitish_text  # noqa: E402

_numeric_versions = st.lists(st.integers(min_value=0, max_value=10**6), min_size=1, max_size=5)


def _padded(parts: list[int], width: int) -> tuple[int, ...]:
    return tuple(parts + [0] * (width - len(parts)))


@given(_numeric_versions, _numeric_versions)
def test_compare_versions_orders_dotted_numbers_like_padded_tuples(a, b):
    """``1.10`` > ``1.9`` and ``1.2`` == ``1.2.0``: numeric, component-wise, zero-padded."""
    width = max(len(a), len(b))
    expected = (_padded(a, width) > _padded(b, width)) - (_padded(a, width) < _padded(b, width))
    assert compare_versions(".".join(map(str, a)), ".".join(map(str, b))) == expected


_any_versions = st.lists(digitish_text(max_size=4), max_size=4).map(".".join)


@given(_any_versions, _any_versions, _any_versions)
@example("1.²", "1.2", "1")
def test_compare_versions_is_a_total_preorder_on_any_text(a, b, c):
    """Never raises, and is reflexive, antisymmetric and transitive on any string."""
    assert compare_versions(a, a) == 0
    assert compare_versions(a, b) == -compare_versions(b, a)
    if compare_versions(a, b) <= 0 and compare_versions(b, c) <= 0:
        assert compare_versions(a, c) <= 0


@given(st.lists(st.integers(min_value=0, max_value=10**4), min_size=3, max_size=3),
       st.sampled_from(["-", "_", ""]), st.sampled_from(["", "_macOS", "-arm64", "-macos-arm64", "-macos-x86_64"]))
def test_parse_version_from_filename_round_trips(parts, sep, tail):
    version = ".".join(map(str, parts))
    assert parse_version_from_filename(f"ATBCmder{sep}{version}{tail}.dmg") == version
