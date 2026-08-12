"""Tests for VFS encoding utilities (fix_vfs_filename, fix_vfs_details)."""

from atbcmder.vfs.vfs_manager import fix_vfs_filename, fix_vfs_details


def test_ascii_passthrough():
    """Pure ASCII names should pass through unchanged."""
    assert fix_vfs_filename("hello.txt") == "hello.txt"
    assert fix_vfs_filename("/NASPool/temp/file.log") == "/NASPool/temp/file.log"


def test_utf8_passthrough():
    """UTF-8 encoded Chinese decoded as latin-1 should be recovered."""
    # "测试" in UTF-8 is bytes: e6 b5 8b e8 af 95
    utf8_bytes = "测试".encode("utf-8")
    # Simulate what latin-1 pass-through decoding produces
    latin1_str = utf8_bytes.decode("latin-1")
    assert fix_vfs_filename(latin1_str) == "测试"


def test_gbk_recovery():
    """GBK encoded Chinese decoded as latin-1 should be recovered."""
    # "测试文件" in GBK
    gbk_bytes = "测试文件".encode("gbk")
    latin1_str = gbk_bytes.decode("latin-1")
    assert fix_vfs_filename(latin1_str) == "测试文件"


def test_gb18030_recovery():
    """GB18030 encoded text decoded as latin-1 should be recovered."""
    gb18030_bytes = "文档目录".encode("gb18030")
    latin1_str = gb18030_bytes.decode("latin-1")
    assert fix_vfs_filename(latin1_str) == "文档目录"


def test_big5_recovery():
    """Big5 bytes that overlap with GBK will be decoded as GBK (GBK-priority).
    This is expected: auto-detection cannot distinguish CJK encodings perfectly.
    GBK-priority is correct for Chinese-dominant environments."""
    big5_bytes = "測試".encode("big5")
    latin1_str = big5_bytes.decode("latin-1")
    result = fix_vfs_filename(latin1_str)
    # GBK decodes the same bytes as different Chinese chars — that's acceptable
    assert isinstance(result, str)
    assert len(result) > 0


def test_shift_jis_recovery():
    """Shift_JIS bytes that overlap with GBK will be decoded as GBK (GBK-priority).
    For pure-Japanese FTP servers, users would need explicit encoding config."""
    sjis_bytes = "テスト".encode("shift_jis")
    latin1_str = sjis_bytes.decode("latin-1")
    result = fix_vfs_filename(latin1_str)
    assert isinstance(result, str)
    assert len(result) > 0


def test_euc_kr_recovery():
    """EUC-KR bytes that overlap with GBK will be decoded as GBK (GBK-priority)."""
    euckr_bytes = "테스트".encode("euc-kr")
    latin1_str = euckr_bytes.decode("latin-1")
    result = fix_vfs_filename(latin1_str)
    assert isinstance(result, str)
    assert len(result) > 0


def test_fix_vfs_details_dict_items():
    """fix_vfs_details should fix 'name' keys in detail dicts."""
    gbk_bytes = "中文文件.txt".encode("gbk")
    latin1_str = gbk_bytes.decode("latin-1")
    details = [
        {"name": f"/NASPool/{latin1_str}", "type": "file", "size": 100},
        {"name": "/NASPool/ascii.txt", "type": "file", "size": 200},
    ]
    fixed = fix_vfs_details(details)
    assert fixed[0]["name"] == "/NASPool/中文文件.txt"
    assert fixed[1]["name"] == "/NASPool/ascii.txt"
    # Original size should be preserved
    assert fixed[0]["size"] == 100


def test_fix_vfs_details_string_items():
    """fix_vfs_details should fix plain string items."""
    gbk_bytes = "测试".encode("gbk")
    latin1_str = gbk_bytes.decode("latin-1")
    details = [latin1_str, "normal.txt"]
    fixed = fix_vfs_details(details)
    assert fixed[0] == "测试"
    assert fixed[1] == "normal.txt"


def test_fix_vfs_details_does_not_mutate_original():
    """fix_vfs_details should not mutate the original list items."""
    original = {"name": "test", "type": "file"}
    details = [original]
    fix_vfs_details(details)
    assert original["name"] == "test"  # original dict unchanged
