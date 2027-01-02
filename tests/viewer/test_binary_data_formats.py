"""MessagePack, CBOR and BSON files in the data viewer."""
from __future__ import annotations

import datetime as dt
import struct
import sys

import pytest

from atbcmder.ui.universal_viewer import binary_data
from atbcmder.ui.universal_viewer.binary_data import decode_binary_data
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.data_parser import format_raw_source
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from tests.viewer._loading import wait_loaded

msgpack = pytest.importorskip("msgpack")
cbor2 = pytest.importorskip("cbor2")
WHEN = dt.datetime(2024, 5, 6, 7, 8, 9, tzinfo=dt.timezone.utc)


def _element(kind: int, name: str, data: bytes) -> bytes:
    return bytes([kind]) + name.encode() + b"\0" + data


def _bson(*elements: bytes) -> bytes:
    body = b"".join(elements)
    return struct.pack("<i", len(body) + 5) + body + b"\0"


def _text(value: str) -> bytes:
    data = value.encode() + b"\0"
    return struct.pack("<i", len(data)) + data


def test_msgpack_values():
    raw = msgpack.packb({
        "name": "ä", 7: [1, 2.5, None, True], "raw": b"\x01\x02", "at": WHEN, "ext": msgpack.ExtType(5, b"zz"),
    }, datetime=True)
    assert decode_binary_data(raw, ".msgpack") == {
        "name": "ä", "7": [1, 2.5, None, True], "raw": "0x0102 (2 bytes)", "at": WHEN.isoformat(),
        "ext": {"ext 5": "0x7a7a (2 bytes)"}}


@pytest.mark.parametrize("extension, pack", [(".msgpack", msgpack.packb), (".cbor", cbor2.dumps)])
def test_several_documents_become_a_list(extension, pack):
    assert decode_binary_data(pack({"a": 1}) + pack({"a": 2}), extension) == [{"a": 1}, {"a": 2}]


@pytest.mark.parametrize("extension, pack", [(".msgpack", msgpack.packb), (".cbor", cbor2.dumps)])
def test_truncated_data_is_an_error(extension, pack):
    with pytest.raises(ValueError):
        decode_binary_data(pack({"a": list(range(100))})[:-5], extension)


def test_cbor_values():
    raw = cbor2.dumps({"big": 2**80, "raw": b"x" * 100, "at": WHEN, "tagged": cbor2.CBORTag(999, [1])})
    decoded = decode_binary_data(raw, ".cbor")
    assert decoded["big"] == 2**80 and decoded["tagged"] == {"tag 999": [1]}
    assert decoded["raw"].endswith("… (100 bytes)")
    assert decoded["at"].startswith("2024-05-06T07:08:09")


def test_cbor_references_cannot_use_up_the_memory(monkeypatch):
    monkeypatch.setattr(binary_data, "MAX_VALUES", 10_000)
    value: object = "lol"
    for _level in range(30):
        value = [value, value]
    with pytest.raises(ValueError, match="too many values"):
        binary_data._Plain()(value)
    loop: list[object] = []
    loop.append(loop)
    assert "…" in str(binary_data._Plain()(loop))  # a list that contains itself ends at the depth limit


def test_bson_values():
    raw = _bson(
        _element(0x01, "pi", struct.pack("<d", 3.5)), _element(0x02, "name", _text("é")),
        _element(0x03, "sub", _bson(_element(0x08, "yes", b"\x01"))),
        _element(0x04, "list", _bson(_element(0x10, "0", struct.pack("<i", 4)), _element(0x0A, "1", b""))),
        _element(0x05, "bin", struct.pack("<iB", 2, 0) + b"ab"),
        _element(0x07, "_id", bytes(range(12))),
        _element(0x09, "at", struct.pack("<q", int(WHEN.timestamp() * 1000))),
        _element(0x0B, "re", b"a.*\0i\0"), _element(0x12, "long", struct.pack("<q", 2**40)),
        _element(0x13, "price", struct.pack("<QQ", 1995, 6174 << 49)),
    )
    assert decode_binary_data(raw, ".bson") == {
        "pi": 3.5, "name": "é", "sub": {"yes": True}, "list": [4, None], "bin": "0x6162 (2 bytes)",
        "_id": "ObjectId(000102030405060708090a0b)", "at": WHEN.isoformat(), "re": "/a.*/i", "long": 2**40,
        "price": "19.95"}


def test_damaged_bson_is_an_error():
    good = _bson(_element(0x02, "name", _text("value")), _element(0x10, "n", struct.pack("<i", 4)))
    for position in range(len(good)):
        damaged = bytearray(good)
        damaged[position] ^= 0x5A
        for raw in (bytes(damaged), good[:position]):
            try:
                decode_binary_data(raw, ".bson")
            except ValueError:
                continue
    nested = _bson()
    for _level in range(300):
        nested = _bson(_element(0x03, "a", nested))
    with pytest.raises(ValueError, match="nested"):
        decode_binary_data(nested, ".bson")


def test_records_open_in_the_data_panel(qapp, tmp_path):
    path = tmp_path / "rows.msgpack"
    path.write_bytes(b"".join(msgpack.packb({"id": n, "name": f"row {n}"}) for n in range(20)))
    assert panel_class_for_file(str(path)) is DataPanel
    panel = DataPanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert panel.tree.topLevelItemCount() > 0 and not panel.error_banner.isVisible()
    text, language = format_raw_source(path.read_bytes(), ".msgpack")
    assert language == "json" and '"name": "row 19"' in text
    panel.cleanup()


def test_missing_library_is_named(qapp, tmp_path, monkeypatch):
    path = tmp_path / "a.cbor"
    path.write_bytes(cbor2.dumps([1]))
    monkeypatch.setitem(sys.modules, "cbor2", None)
    panel = DataPanel()
    panel.load(str(path))
    wait_loaded(panel)
    assert "cbor2" in panel.error_label.text()
    panel.cleanup()
