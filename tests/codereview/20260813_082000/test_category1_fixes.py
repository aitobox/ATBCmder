import os, sys, tempfile, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "src"))

def test_c1_3_sftp_uses_warning_policy():
    import inspect
    from atbcmder.vfs.sftp_vfs import SFTPVFS
    src = inspect.getsource(SFTPVFS.connect)
    # The actual policy call must NOT be AutoAddPolicy
    # (comment may mention it for context, but the real call must be WarningPolicy)
    import re
    calls = re.findall(r"set_missing_host_key_policy\([^)]+\)", src)
    assert calls, "set_missing_host_key_policy call not found"
    assert all("AutoAddPolicy" not in c for c in calls), "AutoAddPolicy still used in actual call"
    assert any("WarningPolicy" in c for c in calls), "WarningPolicy not used"

def test_c1_4_config_chmod():
    import inspect, atbcmder.core.config as m
    src = inspect.getsource(m)
    assert "os.chmod" in src and "0o600" in src, "chmod 0o600 not found in config module"

def test_c1_5_defusedxml():
    import inspect, atbcmder.core.semantic_templates as m
    assert "defusedxml" in inspect.getsource(m)

def test_c1_5_xxe_blocked():
    from pathlib import Path
    from atbcmder.core.semantic_templates import SemanticTemplateCatalog, SemanticTemplateError
    evil = b"<?xml version='1.0'?><!ENTITY x 'boom'><root/>"
    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as f:
        f.write(evil); tmp = Path(f.name)
    try:
        t = SemanticTemplateCatalog.__new__(SemanticTemplateCatalog)
        with pytest.raises(SemanticTemplateError):
            t._read_xml(tmp)
    finally:
        tmp.unlink(missing_ok=True)

def test_c1_6_file_ops_tr():
    import inspect, atbcmder.core.file_ops as m
    src = inspect.getsource(m)
    # tr() must be present for these error strings
    assert "tr(" in src, "tr() not found in file_ops"
    # The bare f-string forms should not appear (we check for the tr-wrapped versions)
    assert "tr(\"Cannot read directory" in src or "tr('Cannot read directory" in src
    assert "tr(\"Failed to process" in src or "tr('Failed to process" in src
    assert "tr(\"Failed to copy" in src or "tr('Failed to copy" in src

def test_c1_6_io_engine_gettext():
    import inspect, atbcmder.worker.io_engine as m
    src = inspect.getsource(m)
    assert "from gettext import" in src

def test_c1_6_toolbar_header_tr():
    p = os.path.join(os.path.dirname(__file__), "..","..","..","src","atbcmder","ui","options","page_toolbar.py")
    src = open(p, encoding="utf-8").read()
    assert "tr(\"Command Label\")" in src

def test_c1_7_safe_tr_exists():
    from atbcmder.core import i18n
    assert hasattr(i18n, "safe_tr") and callable(i18n.safe_tr)

def test_c1_7_safe_tr_formats():
    from atbcmder.core.i18n import safe_tr
    assert safe_tr("File %s", "x.txt") == "File x.txt"

def test_c1_7_safe_tr_no_crash():
    import atbcmder.core.i18n as m, gettext
    orig = m._translation
    class Bad(gettext.NullTranslations):
        def gettext(self, msg): return "no placeholder"
    m._translation = Bad()
    try:
        r = m.safe_tr("File %s", "a")
        assert isinstance(r, str) and len(r) > 0
    finally:
        m._translation = orig

def test_c1_1_no_shell_true_in_shell_execute():
    p = os.path.join(os.path.dirname(__file__), "..","..","..","src","atbcmder","ui","main_window.py")
    src = open(p, encoding="utf-8").read()
    start = src.find("def cmd_ShellExecute")
    end = src.find("\n    def ", start + 1)
    method = src[start:end]
    # The actual subprocess call must not use shell=True
    import re
    popen_calls = re.findall(r"_launch_external\([^)]+\)", method)
    for call in popen_calls:
        assert "shell=True" not in call, "shell=True passed to _launch_external"
    assert "shlex.split" in method, "shlex.split not found in cmd_ShellExecute"

def test_c1_2_no_static_output_file():
    import inspect, re
    from atbcmder.core.elevation import WindowsElevator
    src = inspect.getsource(WindowsElevator.run_elevated)
    # The actual write line must not contain the static filename
    write_lines = [l.strip() for l in src.splitlines() if "batch.write" in l]
    for line in write_lines:
        assert "dc_elev_out.txt" not in line, "Static dc_elev_out.txt in batch.write"
    assert "uuid" in src, "uuid not used for unique batch prefix"
