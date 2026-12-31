"""Property tests for ``vfs://`` URIs: building, parsing, and walking up to the root.

Restates fixed bugs as properties over generated URIs:

* the URI keeps user, host, port and path through a format/parse round trip (d02dabd5),
  including '?' and '#' in names;
* going to the parent removes exactly one segment, never piles up slashes (187e6d97),
  and stops at the root instead of looping (449bb6d0);
* the entry focused after going up is the folder just left, by its real name. It was
  the escaped name (``%3F`` for ``?``), so the cursor missed folders like ``Issue #12``.
"""
from __future__ import annotations

from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.vfs.base_network import format_vfs_uri, parse_vfs_url

NETWORK = ["sftp", "ftp", "smb", "webdav"]
CLOUD = ["gdrive", "dropbox"]

text_st = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=12)
segment_st = st.text(alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="/"),
                     min_size=1, max_size=8)
path_st = st.lists(segment_st, max_size=4).map(lambda segs: "/" + "/".join(segs))
host_st = st.one_of(
    st.from_regex(r"[A-Za-z0-9]([A-Za-z0-9-]{0,10}[A-Za-z0-9])?(\.[A-Za-z0-9]{1,8}){0,2}", fullmatch=True),
    st.ip_addresses().map(str),
)


@given(scheme=st.sampled_from(NETWORK), user=text_st, host=host_st,
       port=st.integers(min_value=0, max_value=65535), path=path_st)
@example(scheme="sftp", user="a:b@c", host="::1", port=22, path="/q?/#x/100%")
def test_network_uri_round_trips(scheme, user, host, port, path) -> None:
    """Host names compare case-insensitively (DNS); everything else exactly."""
    url = parse_vfs_url(format_vfs_uri(scheme, user, host, port, path))
    assert url is not None
    assert (url.scheme, url.user, url.host.lower(), url.port, url.path) == (scheme, user, host.lower(), port, path)


@given(scheme=st.sampled_from(CLOUD),
       account=st.one_of(st.emails().map(str), text_st.filter(lambda s: "@" not in s)),
       path=path_st)
def test_cloud_uri_round_trips(scheme, account, path) -> None:
    """Cloud accounts sit in the host slot, so case folds; tokens are keyed lower-case too."""
    url = parse_vfs_url(format_vfs_uri(scheme, account, "", 0, path))
    assert url is not None
    assert (url.scheme, url.user.lower(), url.host, url.path) == (scheme, account.lower(), "", path)


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(scheme=st.sampled_from(NETWORK + CLOUD), segments=st.lists(segment_st, min_size=1, max_size=5),
       trailing_slash=st.booleans())
@example(scheme="sftp", segments=["Issue #12", "?"], trailing_slash=False)
@example(scheme="sftp", segments=["::"], trailing_slash=False)
@example(scheme="sftp", segments=["a", "::"], trailing_slash=True)
@example(scheme="gdrive", segments=["a::b", "c"], trailing_slash=False)
def test_going_up_walks_one_segment_at_a_time_to_the_root(qapp, scheme, segments, trailing_slash) -> None:
    host = "" if scheme in CLOUD else "host.example"
    model = FileSystemModel()
    try:
        # parent_target() reads only the current path; a remote listing is not needed.
        model._path = format_vfs_uri(scheme, "me", host, 0, "/" + "/".join(segments) + "/" * trailing_slash)
        for depth in range(len(segments), 0, -1):
            target = model.parent_target()
            assert target is not None, f"stopped below the root at {model._path}"
            parent, child = target
            assert child == segments[depth - 1]
            parent_url = parse_vfs_url(parent)
            assert parent_url is not None
            assert parent_url.path == "/" + "".join(s + "/" for s in segments[:depth - 1])
            model._path = parent
        assert model.parent_target() is None
    finally:
        model.shutdown()
