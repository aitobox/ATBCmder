"""Regression tests for Batch 1 P0 security & config fixes (P0-01 and P0-04)."""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from atbcmder.core import file_associations as fa
from atbcmder.core import llm_config as llm_mod
from atbcmder.core.config import Config, xml_to_dict
from atbcmder.core.file_associations import AssociationManager, substitute_tokens
from atbcmder.core.llm_config import LlmConfig, SECRET_KEYS, redacted_llm_xml

HOSTILE_PAYLOADS = [
    "x`touch PWNED`.txt",
    "x$(touch PWNED).txt",
    'x";touch PWNED;".txt',
    "x&touch PWNED.txt",
    "x';touch PWNED;'.txt",
    "x;touch PWNED.txt",
    'x\\";touch PWNED;".txt',
    'x$HOME`touch PWNED`$(touch PWNED).txt',
]


# ---------------------------------------------------------------------------
# P0-01: substitute_tokens composite quoting, escaped quotes & app paths
# ---------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell execution")
@pytest.mark.parametrize(
    "template",
    [
        'printf "%s" "prefix %f"',
        'printf "%s" "--arg=a %n.%e"',
        'printf "%s" "dir=%d name=%n ext=%e"',
        "printf '%s' 'prefix %f'",
        "printf '%s' 'a %n.%e'",
    ],
)
@pytest.mark.parametrize("payload", HOSTILE_PAYLOADS)
def test_p0_01_composite_quotes_block_shell_injection(
    tmp_path: Path, template: str, payload: str
) -> None:
    filepath = str(tmp_path / payload)
    cmd = substitute_tokens(template, filepath)
    res = subprocess.run(cmd, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert res.returncode == 0, cmd
    assert not (tmp_path / "PWNED").exists(), cmd
    if "%f" in template:
        assert res.stdout == f"prefix {filepath}"
    elif "dir=%d" in template:
        assert f"dir={tmp_path}" in res.stdout
    else:
        stem, _, ext = payload.rpartition(".")
        assert res.stdout == (f"--arg=a {stem}.{ext}" if "--arg=" in template else f"a {stem}.{ext}")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell execution")
def test_p0_01_sh_c_composite_double_quote_escapes_dollar_and_avoids_single_quotes() -> None:
    cmd = substitute_tokens('sh -c "open %f"', "/tmp/$(id).txt")
    inner = cmd.split('"')[1]
    assert "'" not in inner
    assert "\\$(id)" in cmd


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell execution")
@pytest.mark.parametrize("payload", HOSTILE_PAYLOADS)
def test_p0_01_escaped_quotes_and_backslashes_before_token(
    tmp_path: Path, payload: str
) -> None:
    filepath = str(tmp_path / payload)

    # Escaped quote outside quotes must not enter quote_state.
    for template, expected_prefix in [
        (r'printf "%s" \" %f', '"'),
        (r"printf '%s' \' %f", "'"),
    ]:
        cmd = substitute_tokens(template, filepath)
        res = subprocess.run(cmd, shell=True, cwd=tmp_path, capture_output=True, text=True)
        assert res.returncode == 0, cmd
        assert not (tmp_path / "PWNED").exists(), cmd
        assert res.stdout == f"{expected_prefix}{filepath}"

    # Escaped double quote inside double quotes keeps quote_state == '"'.
    cmd_inside = substitute_tokens(r'printf "%s" "a\"%f"', filepath)
    res_inside = subprocess.run(cmd_inside, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert res_inside.returncode == 0, cmd_inside
    assert not (tmp_path / "PWNED").exists(), cmd_inside
    assert res_inside.stdout == f'a"{filepath}'

    # Escaped backslash right before closing quote exits quote_state so %f is shlex-quoted.
    cmd_close = substitute_tokens(r'printf "%s" "a\\" %f', filepath)
    res_close = subprocess.run(cmd_close, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert res_close.returncode == 0, cmd_close
    assert not (tmp_path / "PWNED").exists(), cmd_close
    assert res_close.stdout == f"a\\{filepath}"

    # Escaped backslash right before opening quote enters quote_state == '"'.
    cmd_open = substitute_tokens(r'printf "%s" \\"%f"', filepath)
    res_open = subprocess.run(cmd_open, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert res_open.returncode == 0, cmd_open
    assert not (tmp_path / "PWNED").exists(), cmd_open
    assert res_open.stdout == f"\\{filepath}"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell execution")
def test_p0_01_single_pass_no_double_substitution_and_empty_ext(tmp_path: Path) -> None:
    filepath = str(tmp_path / "%d_%n_%e" / "noext")
    cmd = substitute_tokens('printf "%s" "%d|%n|%e"', filepath)
    res = subprocess.run(cmd, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert res.returncode == 0
    assert res.stdout == f"{tmp_path}/%d_%n_%e|noext|"


def test_p0_01_win32_quote_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fa.sys, "platform", "win32")

    assert substitute_tokens("open '%f'", r"C:\my dir\file.txt") == 'open "C:\\my dir\\file.txt"'
    assert (
        substitute_tokens('tool --arg="prefix %f"', r'C:\dir\a"b&calc.txt')
        == 'tool --arg="prefix C:\\dir\\ab&calc.txt"'
    )
    assert (
        substitute_tokens("echo 'prefix %f'", r"C:\dir\a&calc.txt")
        == "echo 'prefix \"C:\\dir\\a&calc.txt\"'"
    )
    assert substitute_tokens("echo a%e", r"C:\dir\noext") == 'echo a""'
    assert substitute_tokens("echo %e", r"C:\dir\file.txt") == "echo txt"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell execution")
def test_p0_01_migrate_legacy_and_remember_external_app_escape_hostile_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hostile_viewer = '/Applications/Evil "Viewer" $(touch PWNED) `touch PWNED`.app'
    hostile_editor = '/usr/local/bin/evil"$(touch PWNED);touch PWNED'
    hostile_remembered = '/Applications/Bad "App" $(touch PWNED).app'
    hostile_file = str(tmp_path / 'doc";touch PWNED;.pages')

    xml_file = tmp_path / "assoc.xml"
    mock_cfg = MagicMock()
    mock_cfg.get.side_effect = lambda section, key, default=None: {
        ("tools", "viewer"): hostile_viewer,
        ("tools", "viewer_enabled"): True,
        ("tools", "viewer_params"): "%f",
        ("tools", "editor"): hostile_editor,
        ("tools", "editor_enabled"): True,
        ("tools", "editor_params"): "%f",
    }.get((section, key), default)

    monkeypatch.setattr(fa, "associations_file_path", lambda: xml_file)
    monkeypatch.setattr(fa, "Config", lambda: mock_cfg)
    monkeypatch.setattr(fa.sys, "platform", "darwin")

    mgr = AssociationManager()
    catch_all = next(a for a in mgr.list_associations() if a.pattern == "*")
    viewer_action = next(a for a in catch_all.actions if a.mode == "view")
    editor_action = next(a for a in catch_all.actions if a.mode == "edit")

    viewer_cmd = substitute_tokens(viewer_action.command, hostile_file)
    res_v = subprocess.run(
        'open() { printf "%s\\n" "$@"; }; ' + viewer_cmd,
        shell=True,
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res_v.returncode == 0
    assert not (tmp_path / "PWNED").exists()
    assert res_v.stdout.splitlines() == ["-a", hostile_viewer, hostile_file]

    editor_cmd = substitute_tokens(editor_action.command, hostile_file)
    subprocess.run(editor_cmd, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert not (tmp_path / "PWNED").exists()
    res_e = subprocess.run(
        f'printf "%s\\n" {editor_cmd}',
        shell=True,
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res_e.returncode == 0
    assert not (tmp_path / "PWNED").exists()
    assert res_e.stdout.splitlines() == [hostile_editor, hostile_file]

    mgr.remember_external_app(".pages", "BadApp", hostile_remembered, mode="view")
    remembered_action = mgr.get_remembered_app(hostile_file, mode="view")
    assert remembered_action is not None
    remembered_cmd = substitute_tokens(remembered_action.command, hostile_file)
    res_r = subprocess.run(
        'open() { printf "%s\\n" "$@"; }; ' + remembered_cmd,
        shell=True,
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res_r.returncode == 0
    assert not (tmp_path / "PWNED").exists()
    assert res_r.stdout.splitlines() == ["-a", hostile_remembered, hostile_file]

    # Linux branch escapes quotes/dollars/backticks in non-open-a command
    monkeypatch.setattr(fa.sys, "platform", "linux")
    mgr.remember_external_app(".notes", "EvilLinux", hostile_editor, mode="edit")
    linux_action = mgr.get_remembered_app(str(tmp_path / "note.notes"), mode="edit")
    assert linux_action is not None
    linux_cmd = substitute_tokens(linux_action.command, hostile_file)
    res_l = subprocess.run(
        f'printf "%s\\n" {linux_cmd}',
        shell=True,
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert res_l.returncode == 0
    assert not (tmp_path / "PWNED").exists()
    assert res_l.stdout.splitlines() == [hostile_editor, hostile_file]

    # Windows branch strips double quotes from app_path
    monkeypatch.setattr(fa.sys, "platform", "win32")
    mgr.remember_external_app(".win", "WinTool", r'C:\Apps\Bad"Tool.exe', mode="view")
    win_action = mgr.get_remembered_app(r"C:\tmp\a.win", mode="view")
    assert win_action is not None
    assert win_action.command == r'"C:\Apps\BadTool.exe" %f'


# ---------------------------------------------------------------------------
# P0-04: redacted_llm_xml and Config.export_all_to_zip(include_credentials=False)
# ---------------------------------------------------------------------------


def test_p0_04_redacted_llm_xml_strips_value_attr_and_text_formats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr(llm_mod, "config_directory", lambda: cfg_dir)
    monkeypatch.setattr(llm_mod, "_store_secrets", lambda *a, **kw: False)
    monkeypatch.setattr(llm_mod, "_load_secrets", lambda *a, **kw: None)

    LlmConfig._reset_instance()
    try:
        llm = LlmConfig()
        llm.set("provider", "openai")
        llm.set("gemini_api_key", "AIzaSyValueAttrSecret")
        llm.set("openai_api_key", "sk-openai-secret")
        llm.save()

        xml_path = cfg_dir / "atbllm.xml"
        assert "AIzaSyValueAttrSecret" in xml_path.read_text(encoding="utf-8")

        redacted = redacted_llm_xml(xml_path)
        assert redacted is not None
        assert b"AIzaSyValueAttrSecret" not in redacted
        assert b"sk-openai-secret" not in redacted
        parsed = xml_to_dict(ET.fromstring(redacted))
        assert parsed["provider"] == "openai"
        assert parsed["gemini_api_key"] == ""
        assert parsed["openai_api_key"] == ""

        # Default path=None resolves to config_directory() / "atbllm.xml"
        assert redacted_llm_xml() == redacted
    finally:
        LlmConfig._reset_instance()

    # Element-text, Item Key="...", lowercase value="...", and combined forms
    mixed_xml = tmp_path / "mixed_llm.xml"
    mixed_xml.write_text(
        "<CONFIG>"
        "<provider Value=\"groq\" />"
        "<gemini_api_key>text-secret-1</gemini_api_key>"
        '<deepseek_api_key value="lower-secret-2" />'
        '<Item Key="groq_api_key" Value="item-secret-3" />'
        '<custom_api_key Value="attr-secret-4">both-text-5</custom_api_key>'
        "</CONFIG>",
        encoding="utf-8",
    )
    mixed_redacted = redacted_llm_xml(mixed_xml)
    assert mixed_redacted is not None
    for secret in ("text-secret-1", "lower-secret-2", "item-secret-3", "attr-secret-4", "both-text-5"):
        assert secret.encode("utf-8") not in mixed_redacted
    mixed_root = ET.fromstring(mixed_redacted)
    assert mixed_root.find("provider").attrib["Value"] == "groq"

    # File with no secrets returns None
    clean_xml = tmp_path / "clean_llm.xml"
    clean_xml.write_text(
        "<CONFIG><provider Value=\"gemini\" /><gemini_api_key Value=\"\" /></CONFIG>",
        encoding="utf-8",
    )
    assert redacted_llm_xml(clean_xml) is None

    # Missing default path returns None
    empty_dir = tmp_path / "empty_cfg"
    empty_dir.mkdir()
    monkeypatch.setattr(llm_mod, "config_directory", lambda: empty_dir)
    assert redacted_llm_xml() is None

    # Malformed XML raises ET.ParseError rather than returning None
    bad_xml = tmp_path / "bad_llm.xml"
    bad_xml.write_text("<CONFIG><gemini_api_key Value='sk-bad'", encoding="utf-8")
    with pytest.raises(ET.ParseError):
        redacted_llm_xml(bad_xml)


def test_p0_04_export_all_to_zip_redacts_llm_value_attributes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atbcmder.core import config as cfg_mod

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", cfg_dir / "atbcmder.xml")
    monkeypatch.setattr(llm_mod, "config_directory", lambda: cfg_dir)
    monkeypatch.setattr(llm_mod, "_store_secrets", lambda *a, **kw: False)
    monkeypatch.setattr(llm_mod, "_load_secrets", lambda *a, **kw: None)

    orig_cfg_instance = Config._instance
    Config._instance = None
    LlmConfig._reset_instance()
    try:
        llm = LlmConfig()
        llm.set("provider", "deepseek")
        secrets = {key: f"secret-for-{key}" for key in SECRET_KEYS}
        for key, val in secrets.items():
            llm.set(key, val)
        llm.save()

        zip_path = tmp_path / "backup.zip"
        Config().export_all_to_zip(zip_path, include_credentials=False)

        with zipfile.ZipFile(zip_path, "r") as zf:
            assert "atbllm.xml" in zf.namelist()
            for name in zf.namelist():
                raw = zf.read(name)
                for val in secrets.values():
                    assert val.encode("utf-8") not in raw
            exported_llm = xml_to_dict(ET.fromstring(zf.read("atbllm.xml")))
            assert exported_llm["provider"] == "deepseek"
            for key in SECRET_KEYS:
                assert exported_llm[key] == ""

        # On-disk atbllm.xml remains untouched
        disk_text = (cfg_dir / "atbllm.xml").read_text(encoding="utf-8")
        assert "secret-for-gemini_api_key" in disk_text
    finally:
        LlmConfig._reset_instance()
        Config._instance = orig_cfg_instance
