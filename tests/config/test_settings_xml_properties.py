"""Property tests: any text saved to a settings XML file comes back, and nothing else is lost.

XML 1.0 cannot hold most C0 control characters, not even as ``&#8;``. A string setting
holding one (a pasted ESC from terminal output, a folder name with ``\\x08``) used to be
written verbatim, so the next launch could not parse ``atbcmder.xml``, backed it up and
reset every setting to its default. Semantic command history lost every entry the same
way. Writers now drop only the characters XML cannot hold (``config.to_xml_bytes``).

Known counterexample, kept as a strict xfail below: a string setting whose text looks
like a number or a boolean (``"00"``, ``"1.50"``, ``"TRUE"``) comes back reformatted,
because ``xml_to_dict`` guesses types before ``coerce_types`` sees the defaults.
"""
from __future__ import annotations

import ast
import xml.etree.ElementTree as ET

import defusedxml.ElementTree as defused_ET

import pytest
from hypothesis import HealthCheck, assume, example, given, settings
from hypothesis import strategies as st

import atbcmder.core.config as cfg_mod
from atbcmder.core.config import Config
from atbcmder.core.semantic_history import SemanticCommandHistory
from tests._paths import ATBCMDER_ROOT

SETTINGS = settings(max_examples=150, deadline=None,
                    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])

# Text weighted toward the characters XML handles specially.
awkward_text = st.text(alphabet=st.one_of(
    st.characters(blacklist_categories=("Cs",)),
    st.sampled_from("\x00\x08\x0b\x0c\x1b\x7f\ud800￾￿\t\n\r <>&\"'"),
), max_size=16)


def _xml_legal(text: str) -> str:
    """The XML 1.0 ``Char`` production, written out from the spec."""
    return "".join(
        c for c in text
        if ord(c) in (0x9, 0xA, 0xD) or 0x20 <= ord(c) <= 0xD7FF
        or 0xE000 <= ord(c) <= 0xFFFD or ord(c) >= 0x10000
    )


_STRING_SETTINGS = sorted(
    (section, key)
    for section, values in cfg_mod._DEFAULTS.items() if isinstance(values, dict)
    for key, value in values.items() if isinstance(value, str)
)


@SETTINGS
@given(setting=st.sampled_from(_STRING_SETTINGS), value=awkward_text)
@example(setting=("panels", "right_path"), value="a\x1b[31mb")
def test_a_string_setting_survives_save_and_reload_without_collateral_loss(tmp_path, setting, value) -> None:
    assume(isinstance(cfg_mod.parse_value(_xml_legal(value)), str))  # typed-looking text: see the xfail below
    _assert_round_trip(setting, value)


@pytest.mark.xfail(strict=True, reason="xml_to_dict guesses types from text, so '00' reloads as '0'")
@SETTINGS
@given(setting=st.sampled_from(_STRING_SETTINGS),
       value=st.sampled_from(["00", "007", "1.50", "TRUE", "1_000"]))
def test_number_like_string_setting_keeps_its_text(tmp_path, setting, value) -> None:
    _assert_round_trip(setting, value)


def _assert_round_trip(setting: tuple[str, str], value: str) -> None:
    section, key = setting
    sentinel = ("panels", "left_path") if setting != ("panels", "left_path") else ("panels", "right_path")
    Config._instance = None
    cfg = Config()
    cfg.set(*sentinel, "/Users/me/Projects")
    cfg.set(section, key, value)
    cfg.save()

    Config._instance = None
    reloaded = Config()
    assert reloaded.get(*sentinel) == "/Users/me/Projects"
    assert reloaded.get(section, key) == _xml_legal(value)
    assert not list(cfg_mod._CONFIG_DIR.glob("*.bak.*")), "the saved file was treated as corrupt"


@SETTINGS
@given(commands=st.lists(awkward_text, min_size=1, max_size=6))
@example(commands=["ls -la", "cat x | grep \x1b[1m"])
def test_semantic_history_keeps_every_command(tmp_path, commands) -> None:
    history = SemanticCommandHistory(tmp_path / "history.xml")
    history.path.unlink(missing_ok=True)
    for command in commands:
        history.record(command, limit=100)

    # Newest first; blank commands are never recorded.
    expected = [_xml_legal(c.strip()).strip() for c in reversed(commands) if c.strip()]
    assert [e.command for e in history.entries()] == [c for c in expected if c]


def test_xml_is_only_serialized_through_to_xml_bytes() -> None:
    """Every settings writer goes through ``config.to_xml_bytes``, the one place that drops
    characters XML cannot hold. Calling ``ET.tostring`` or ``ElementTree.write`` directly
    brings the wipe back for that file."""
    offenders = []
    for path in sorted(ATBCMDER_ROOT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            direct_tostring = node.func.attr == "tostring" and ast.unparse(node.func.value) in {"ET", "ElementTree"}
            tree_write = (node.func.attr == "write" and isinstance(node.func.value, ast.Call)
                          and ast.unparse(node.func.value.func).endswith("ElementTree"))
            if direct_tostring or tree_write:
                offenders.append(f"{path.relative_to(ATBCMDER_ROOT)}:{node.lineno}")
    assert offenders == ["core/config.py:" + str(_line_of_tostring_in_to_xml_bytes())], offenders


def _line_of_tostring_in_to_xml_bytes() -> int:
    source = (ATBCMDER_ROOT / "core" / "config.py").read_text(encoding="utf-8")
    func = next(n for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.FunctionDef) and n.name == "to_xml_bytes")
    call = next(n for n in ast.walk(func) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "tostring")
    return call.lineno


def test_to_xml_bytes_output_always_parses() -> None:
    root = ET.Element("Root", {"Value": "a\x00\x08\x1b\ud800￾b"})
    ET.SubElement(root, "Child").text = "c\x0bd"
    parsed = defused_ET.fromstring(cfg_mod.to_xml_bytes(root))
    assert parsed.get("Value") == "ab"
    assert parsed.find("Child").text == "cd"
