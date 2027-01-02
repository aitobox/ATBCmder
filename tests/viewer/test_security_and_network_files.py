"""Certificates, patches, HTTP archives and torrents in the viewer."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Optional

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import (
    BestAvailableEncryption,
    Encoding,
    KeySerializationEncryption,
    NoEncryption,
    PrivateFormat,
    pkcs12,
)
from cryptography.x509.oid import NameOID
from pytestqt.qtbot import QtBot

from atbcmder.core.file_type_registry import EditorKind, PanelId, resolve_editor_kind, resolve_viewer_panel
from atbcmder.ui.universal_viewer import bencode, diff_parser, har_reader
from atbcmder.ui.universal_viewer.certificate_panel import CertificatePanel
from atbcmder.ui.universal_viewer.certificate_reader import PasswordRequired, read_certificates
from atbcmder.ui.universal_viewer.diff_panel import DiffPanel
from atbcmder.ui.universal_viewer.diff_parser import parse_diff
from atbcmder.ui.universal_viewer.har_panel import HarPanel
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.structured_panel import StructuredPanel, ViewerFileError
from atbcmder.ui.universal_viewer.torrent_panel import TorrentPanel
from tests.viewer._loading import wait_loaded

NOW = dt.datetime.now(dt.timezone.utc)


def _name(text: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


def _issue(
    subject: str, issuer: str, key: ec.EllipticCurvePrivateKey, signer: ec.EllipticCurvePrivateKey,
    *, days: int = 365, ca: bool = False,
) -> x509.Certificate:
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(subject)).issuer_name(_name(issuer)).public_key(key.public_key())
        .serial_number(0x1234).not_valid_before(NOW - dt.timedelta(days=400))
        .not_valid_after(NOW + dt.timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if not ca:
        names = [x509.DNSName("example.test"), x509.DNSName("*.example.test")]
        builder = builder.add_extension(x509.SubjectAlternativeName(names), critical=False)
    return builder.sign(signer, hashes.SHA256())


@pytest.fixture(scope="module")
def chain() -> dict[str, object]:
    keys = {name: ec.generate_private_key(ec.SECP256R1()) for name in ("root", "middle", "leaf")}
    return {
        "key": keys["leaf"],
        "root": _issue("Root", "Root", keys["root"], keys["root"], ca=True),
        "middle": _issue("Middle", "Root", keys["middle"], keys["root"], ca=True),
        "leaf": _issue("Leaf", "Middle", keys["leaf"], keys["middle"]),
    }


def _pem(chain: dict[str, object], *names: str) -> bytes:
    return b"".join(chain[name].public_bytes(Encoding.PEM) for name in names)  # type: ignore[attr-defined]


def _pkcs12(chain: dict[str, object], password: Optional[bytes]) -> bytes:
    encryption: KeySerializationEncryption = BestAvailableEncryption(password) if password else NoEncryption()
    return pkcs12.serialize_key_and_certificates(
        b"my key", chain["key"], chain["leaf"], [chain["middle"]], encryption)  # type: ignore[arg-type]


def _open(qtbot: QtBot, panel: StructuredPanel, path: Path) -> StructuredPanel:
    qtbot.addWidget(panel)
    panel.load(str(path))
    return wait_loaded(panel)


@pytest.mark.parametrize("name,panel_id,panel", [
    ("a.pem", PanelId.CERTIFICATE, CertificatePanel), ("a.p12", PanelId.CERTIFICATE, CertificatePanel),
    ("a.patch", PanelId.DIFF, DiffPanel), ("a.har", PanelId.HAR, HarPanel),
    ("a.torrent", PanelId.TORRENT, TorrentPanel),
])
def test_both_hosts_open_the_dedicated_panel(tmp_path: Path, name: str, panel_id: PanelId, panel: type) -> None:
    path = tmp_path / name
    path.write_text("x")
    assert resolve_viewer_panel(str(path)).panel is panel_id
    assert panel_class_for_file(str(path)) is panel
    assert panel_class_for_file(str(path), context="quickview") is panel


@pytest.mark.parametrize("panel", [CertificatePanel, DiffPanel, HarPanel, TorrentPanel])
def test_unusable_files_show_a_message(qtbot: QtBot, tmp_path: Path, panel: type[StructuredPanel]) -> None:
    view = panel()
    for name, data in (("empty", b""), ("noise", bytes(range(256)) * 8)):
        path = tmp_path / name
        path.write_bytes(data)
        _open(qtbot, view, path)
        assert view.banner_label.text()
        assert not view.banner.isHidden()
    _open(qtbot, view, tmp_path / "missing")
    assert view.banner_label.text()


# --- certificates ---------------------------------------------------------


def test_pem_bundle_is_linked_into_a_chain(chain: dict[str, object]) -> None:
    leaf, root, middle = read_certificates(b"junk before\n" + _pem(chain, "leaf", "root", "middle"))
    assert (leaf.title, leaf.parent, middle.parent, root.parent) == ("Leaf", 2, 1, None)
    assert leaf.names == ["example.test", "*.example.test"]
    assert leaf.key == "EC secp256r1, 256 bit"
    assert leaf.serial == "12:34"
    assert leaf.sha256.replace(":", "") == chain["leaf"].fingerprint(hashes.SHA256()).hex().upper()  # type: ignore[attr-defined]
    assert root.self_signed and root.is_authority and not leaf.is_authority
    assert leaf.validity() == "valid"


@pytest.mark.parametrize("days,state", [(-1, "expired"), (5, "expiring"), (90, "valid")])
def test_validity_states(days: int, state: str) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    data = _issue("X", "X", key, key, days=days).public_bytes(Encoding.DER)
    assert read_certificates(data)[0].validity() == state


def test_a_broken_certificate_does_not_hide_the_others(chain: dict[str, object]) -> None:
    broken = b"-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"
    first, second = read_certificates(broken + _pem(chain, "leaf"))
    assert first.problem and second.title == "Leaf"


def test_signing_request_and_private_key() -> None:
    key = ec.generate_private_key(ec.SECP384R1())
    request = x509.CertificateSigningRequestBuilder().subject_name(_name("wanted.test")).sign(key, hashes.SHA384())
    secret = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    entries = read_certificates(request.public_bytes(Encoding.PEM) + secret)
    assert [entry.kind for entry in entries] == ["request", "key"]
    assert entries[0].title == "wanted.test" and not entries[0].problem
    assert read_certificates(request.public_bytes(Encoding.DER))[0].kind == "request"


def test_pkcs12_password(chain: dict[str, object]) -> None:
    assert [e.title for e in read_certificates(_pkcs12(chain, None), pkcs12=True)][1:] == ["Leaf", "Middle"]
    locked = _pkcs12(chain, b"secret")
    with pytest.raises(PasswordRequired) as error:
        read_certificates(locked, pkcs12=True)
    assert not error.value.wrong
    with pytest.raises(PasswordRequired) as error:
        read_certificates(locked, pkcs12=True, password="nope")
    assert error.value.wrong
    entries = read_certificates(locked, pkcs12=True, password="secret")
    assert entries[1].friendly_name == "my key" and entries[1].parent == 2
    with pytest.raises(ViewerFileError):
        read_certificates(locked[:40], pkcs12=True)


def test_certificate_panel_unlocks_and_forgets_the_password(
    qtbot: QtBot, tmp_path: Path, chain: dict[str, object],
) -> None:
    path = tmp_path / "store.p12"
    path.write_bytes(_pkcs12(chain, b"secret"))
    panel = _open(qtbot, CertificatePanel(), path)
    assert isinstance(panel, CertificatePanel)
    assert not panel.unlock_button.isHidden()
    panel.unlock("wrong")
    wait_loaded(panel)
    assert not panel.unlock_button.isHidden()
    panel.unlock("secret")
    wait_loaded(panel)
    assert panel.unlock_button.isHidden() and panel.card.title == "Leaf"
    assert "secret" not in repr(vars(panel))
    panel.load(str(path))
    wait_loaded(panel)
    assert not panel.unlock_button.isHidden()


def test_expired_certificate_has_a_badge(qtbot: QtBot, tmp_path: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    path = tmp_path / "old.pem"
    path.write_bytes(_issue("Old", "Old", key, key, days=-3).public_bytes(Encoding.PEM))
    panel = _open(qtbot, CertificatePanel(), path)
    assert isinstance(panel, CertificatePanel)
    assert panel.card.badges[0].tone == "error"


# --- patches --------------------------------------------------------------

GIT_PATCH = """\
From 1234 Mon Sep 17 00:00:00 2001
Subject: [PATCH] demo
---
 a.py | 2 +-

diff --git a/a.py b/a.py
index 1..2 100644
--- a/a.py
+++ b/a.py
@@ -1,3 +1,3 @@ def f():
 keep
--- removed line that looks like a header
+++ added line that looks like a header
 keep
diff --git a/old name.txt b/new name.txt
similarity index 100%
rename from old name.txt
rename to new name.txt
diff --git a/logo.png b/logo.png
new file mode 100644
Binary files /dev/null and b/logo.png differ
diff --git "a/\\303\\244.txt" "b/\\303\\244.txt"
deleted file mode 100644
--- "a/\\303\\244.txt"
+++ /dev/null
@@ -1 +0,0 @@
-gone
\\ No newline at end of file
"""


def test_git_patch() -> None:
    diff = parse_diff(GIT_PATCH)
    assert [(f.path, f.status, f.added, f.removed, f.binary) for f in diff.files] == [
        ("a.py", "modified", 1, 1, False),
        ("new name.txt", "renamed", 0, 0, False),
        ("logo.png", "added", 0, 0, True),
        ("ä.txt", "deleted", 0, 1, False),
    ]
    lines = GIT_PATCH.split("\n")
    assert diff.kinds[lines.index("--- removed line that looks like a header")] == diff_parser.REMOVED
    assert diff.kinds[lines.index("Subject: [PATCH] demo")] == diff_parser.OTHER


def test_plain_unified_diff_with_timestamps_and_new_file() -> None:
    text = ("--- old.txt\t2024-01-01 00:00:00\n+++ new.txt\t2024-01-02 00:00:00\n@@ -1,2 +1 @@\n a\n-b\n"
            "--- /dev/null\n+++ b/made.txt\n@@ -0,0 +1 @@\n+x\n")
    diff = parse_diff(text)
    assert [(f.path, f.status, f.added, f.removed) for f in diff.files] == [
        ("new.txt", "modified", 0, 1), ("made.txt", "added", 1, 0)]


def test_merge_diff_counts_lines_of_both_parents() -> None:
    text = ("diff --cc both.c\nindex 1,2..3\n--- a/both.c\n+++ b/both.c\n@@@ -1,2 -1,2 +1,2 @@@\n"
            "  same\n- left\n -right\n++merged\n")
    (item,) = parse_diff(text).files
    assert (item.path, item.added, item.removed) == ("both.c", 1, 2)


@pytest.mark.parametrize("text", ["", "no patch at all\n", "@@ -1 +1 @@\n-x\n+y\n", "--- a\n+++ b\n@@ -1,99 +1,99 @@\n a\n"])
def test_incomplete_patches_are_tolerated(text: str) -> None:
    diff = parse_diff(text)
    assert len(diff.kinds) == len(text.split("\n"))


def test_diff_panel_jumps_to_files_and_hunks(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "x.patch"
    path.write_bytes(GIT_PATCH.replace("\n", "\r\n").encode())
    panel = _open(qtbot, DiffPanel(), path)
    assert isinstance(panel, DiffPanel)
    lines = GIT_PATCH.split("\n")
    assert panel.files.model.rowCount() == 4
    panel.files.select_source_row(2)
    assert panel.view.textCursor().block().text() == "diff --git a/logo.png b/logo.png"
    panel.step_hunk(-1)
    assert panel.view.textCursor().blockNumber() == lines.index("@@ -1,3 +1,3 @@ def f():")
    panel.resize(700, 400)
    assert not panel.grab().isNull()
    assert resolve_editor_kind(str(path)) is EditorKind.TEXT


# --- HTTP archives --------------------------------------------------------


def _har() -> dict[str, object]:
    def entry(second: int, url: str, status: int, **content: object) -> dict[str, object]:
        return {
            "startedDateTime": f"2024-01-01T00:00:0{second}.000Z", "time": 1500,
            "request": {"method": "get", "url": url, "headers": [{"name": "Accept", "value": "*/*"}],
                        "queryString": [{"name": "q", "value": "1"}], "cookies": []},
            "response": {"status": status, "statusText": "", "headers": [], "bodySize": 10, "headersSize": -1,
                         "content": {"mimeType": "application/json; charset=utf-8", **content}},
            "timings": {"blocked": -1, "send": 1, "wait": 20, "receive": 3},
        }
    return {"log": {"version": "1.2", "entries": [
        entry(0, "https://user:pw@a.test/x?q=1", 200, text='{"b":1}'),
        entry(2, "https://b.test/", 503, text="eyJhIjoxfQ==", encoding="base64"),
        "not an entry",
    ]}}


def test_har_entries() -> None:
    first, second = har_reader.read_har(json.dumps(_har()).encode())
    assert (first.method, first.host, first.path, first.status, first.mime, first.size) == (
        "GET", "a.test", "/x?q=1", 200, "application/json", 10)
    assert (second.start, second.duration) == (2000, 1500)
    assert har_reader.timings(first.raw) == [("send", 1), ("wait", 20), ("receive", 3)]
    assert json.loads(har_reader.body(second.raw, "response")[0]) == {"a": 1}
    with pytest.raises(ViewerFileError):
        har_reader.read_har(b'{"log": 1}')


def test_har_panel_shows_sorts_and_filters(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "x.har"
    path.write_text(json.dumps(_har()))
    panel = _open(qtbot, HarPanel(), path)
    assert isinstance(panel, HarPanel)
    table = panel.table
    assert table.model.rowCount() == 2
    table.view.sortByColumn(2, panel.table.view.horizontalHeader().sortIndicatorOrder().DescendingOrder)
    assert table.model.cell_text(0, 2) == "503"
    table.select_source_row(1)
    assert "b.test" in panel.overview.as_text()
    panel.tabs.setCurrentWidget(panel.response_body)
    assert json.loads(panel.response_body.text()) == {"a": 1}
    table.filter_edit.setText("a.test")
    table._apply_filter()
    assert table.model.rowCount() == 1
    panel.resize(900, 500)
    assert not panel.grab().isNull()


def test_empty_har(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "x.har"
    path.write_text('{"log": {"entries": []}}')
    panel = _open(qtbot, HarPanel(), path)
    assert isinstance(panel, HarPanel)
    assert panel.table.model.rowCount() == 0 and panel.banner.isHidden()


# --- torrents -------------------------------------------------------------


def _bencode(value: object) -> bytes:
    if isinstance(value, bytes):
        return str(len(value)).encode() + b":" + value
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, list):
        return b"l" + b"".join(map(_bencode, value)) + b"e"
    assert isinstance(value, dict)
    return b"d" + b"".join(_bencode(k) + _bencode(v) for k, v in sorted(value.items())) + b"e"


INFO = {
    b"name": b"pack", b"piece length": 16384, b"pieces": b"\x00" * 40, b"private": 1,
    b"files": [{b"length": 5, b"path": [b"docs", b"a.txt"]}, {b"length": 7, b"path": [b"b.bin"]},
               {b"length": 9, b"path": [b".pad", b"9"], b"attr": b"p"}],
}


def test_torrent_metadata() -> None:
    data = _bencode({
        b"announce": b"http://one.test/", b"announce-list": [[b"http://one.test/"], [b"udp://two.test"]],
        b"comment": b"hi", b"creation date": 1_700_000_000, b"info": INFO,
    })
    info = bencode.read_torrent(data)
    assert info.info_hash == hashlib.sha1(_bencode(INFO)).hexdigest()
    assert (info.name, info.total_size, info.piece_count, info.private) == ("pack", 12, 2, True)
    assert info.trackers == [["http://one.test/"], ["udp://two.test"]]
    assert info.files == [(("docs", "a.txt"), 5), (("b.bin",), 7)]


def test_torrent_v2_file_tree() -> None:
    tree = {b"d": {b"f": {b"": {b"length": 20000}}}}
    info = bencode.read_torrent(_bencode({b"info": {
        b"name": b"v2", b"piece length": 16384, b"meta version": 2, b"file tree": tree}}))
    assert info.files == [(("d", "f"), 20000)]
    assert (info.info_hash, len(info.info_hash_v2), info.piece_count) == ("", 64, 2)


@pytest.mark.parametrize("data", [
    b"", b"i01e", b"i-0e", b"ie", b"i1", b"5:abc", b"01:a", b"-1:a", b"l", b"li1e", b"d1:a", b"di1ei2ee",
    b"d1:ai1e1:ai2ee", b"i1ei2e", b"l" * 5000 + b"e" * 5000, b"99999999999:a", b"i" + b"9" * 400 + b"e", b"x",
])
def test_bencode_rejects_malformed_data(data: bytes) -> None:
    with pytest.raises(bencode.BencodeError):
        bencode.decode(data)


def test_torrent_panel(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "x.torrent"
    path.write_bytes(_bencode({b"info": INFO}))
    panel = _open(qtbot, TorrentPanel(), path)
    assert isinstance(panel, TorrentPanel)
    assert "InfoHash (SHA-1)" in panel.cards.as_text()
    folder = panel.tree.topLevelItem(0)
    assert folder is not None and folder.text(0) == "docs/" and folder.childCount() == 0
    panel.tree.expandItem(folder)
    assert folder.childCount() == 1
    panel.retranslate_ui()
    assert panel.tree.topLevelItemCount() == 2


def test_panel_survives_reuse(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "x.torrent"
    path.write_bytes(_bencode({b"info": INFO}))
    panel = _open(qtbot, TorrentPanel(), path)
    panel.prepare_reuse()
    assert panel.result is None
    panel.load(str(path))
    wait_loaded(panel)
    assert panel.result[0].name == "pack"
