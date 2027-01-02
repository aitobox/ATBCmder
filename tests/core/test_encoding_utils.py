"""Unit tests for text encoding detection and codec normalization utilities."""
from __future__ import annotations

import pytest

from atbcmder.utils.encoding_utils import (
    detect_text_encoding,
    format_display_encoding,
    resolve_codec_name,
)


def test_detect_chinese_gbk_readme_with_box_borders() -> None:
    readme_text = (
        "▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓\r\n"
        "▓                                                                                            ▓\r\n"
        "▓    多多软件站 www.ddooo.com 提供单机游戏和破解软件下载  ▓\r\n"
        "▓                                                                                            ▓\r\n"
        "▓    最安全绿色的软件下载网站，无病毒，无插件，无恶意代码     ▓\r\n"
        "▓                                                                                            ▓\r\n"
        "▓        软件如果加密，解压密码为：www.ddooo.com                ▓\r\n"
        "▓                                                                                            ▓\r\n"
        "▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓\r\n"
    )
    raw = readme_text.encode("gb18030")
    codec, display = detect_text_encoding(raw)
    assert codec == "gb18030"
    assert display == "GB18030"
    assert raw.decode(codec) == readme_text


def test_detect_chinese_gbk_with_heavy_spaces_and_rare_chars() -> None:
    # GBK with lots of ASCII spaces (which previously tricked chardet into cp1250)
    spaced_gbk = "    中文说明文档    \r\n    版本：1.0.0    \r\n".encode("gbk")
    codec, display = detect_text_encoding(spaced_gbk)
    assert codec == "gb18030"
    assert display == "GB18030"

    # GBK Level 3/4 rare characters (which previously tricked chardet into MacCyrillic/Windows-1252)
    rare_gbk = "镕嘅喆囧".encode("gbk")
    codec2, display2 = detect_text_encoding(rare_gbk)
    assert codec2 == "gb18030"
    assert display2 == "GB18030"

    # GB18030 4-byte characters
    four_byte_gb = "𠀀𠀁测试文本".encode("gb18030")
    codec3, display3 = detect_text_encoding(four_byte_gb)
    assert codec3 == "gb18030"
    assert display3 == "GB18030"


def test_detect_other_cjk_encodings() -> None:
    # Traditional Chinese Big5
    big5_bytes = "繁體中文測試檔案內容，包含常用字元與標點符號。".encode("big5")
    codec, display = detect_text_encoding(big5_bytes)
    assert codec == "big5"
    assert display == "Big5"

    # Japanese Shift-JIS
    sjis_bytes = "日本語のテキストファイルのテストです。こんにちは世界！".encode("shift_jis")
    codec_sjis, display_sjis = detect_text_encoding(sjis_bytes)
    assert codec_sjis in ("cp932", "shift_jis")
    assert display_sjis == "Shift-JIS"

    # Japanese EUC-JP
    eucjp_bytes = "日本語のテキストファイルのテストです。こんにちは世界！".encode("euc_jp")
    codec_eucjp, display_eucjp = detect_text_encoding(eucjp_bytes)
    assert codec_eucjp == "euc_jp"
    assert display_eucjp == "EUC-JP"

    # Korean EUC-KR
    euckr_bytes = "한국어 텍스트 파일 테스트입니다. 안녕하세요 세계!".encode("euc_kr")
    codec_euckr, display_euckr = detect_text_encoding(euckr_bytes)
    assert codec_euckr in ("cp949", "euc_kr")
    assert display_euckr == "EUC-KR"


def test_detect_european_and_cyrillic_not_misclassified_as_cjk() -> None:
    # French Windows-1252
    fr_bytes = "Café résumé naïve œuvre — «très bien» €100".encode("cp1252")
    codec_fr, _ = detect_text_encoding(fr_bytes)
    assert fr_bytes.decode(codec_fr) == "Café résumé naïve œuvre — «très bien» €100"

    # German ISO-8859-1 / Windows-1252
    de_bytes = "Größe Übung Äpfel Straße".encode("iso-8859-1")
    codec_de, _ = detect_text_encoding(de_bytes)
    assert de_bytes.decode(codec_de) == "Größe Übung Äpfel Straße"

    # Spanish ISO-8859-1 / Windows-1252
    es_bytes = "¡Hola! ¿Cómo estás? Niño, acción, corazón.".encode("iso-8859-1")
    codec_es, _ = detect_text_encoding(es_bytes)
    assert es_bytes.decode(codec_es) == "¡Hola! ¿Cómo estás? Niño, acción, corazón."

    # Russian Windows-1251
    ru_bytes = "Привет мир! Это тестовый файл на русском языке.".encode("cp1251")
    codec_ru, _ = detect_text_encoding(ru_bytes)
    assert ru_bytes.decode(codec_ru) == "Привет мир! Это тестовый файл на русском языке."


def test_detect_utf_and_boms_and_truncated_boundary() -> None:
    assert detect_text_encoding(b"") == ("utf-8", "UTF-8")
    assert detect_text_encoding(b"hello ascii") == ("utf-8", "UTF-8")
    assert detect_text_encoding("你好 UTF-8".encode("utf-8")) == ("utf-8", "UTF-8")
    assert detect_text_encoding("你好 BOM".encode("utf-8-sig")) == ("utf-8-sig", "UTF-8 with BOM")
    assert detect_text_encoding(b"\xff\xfe" + "你好".encode("utf-16-le")) == ("utf-16-le", "UTF-16 LE")
    assert detect_text_encoding(b"\xfe\xff" + "你好".encode("utf-16-be")) == ("utf-16-be", "UTF-16 BE")

    # Truncated UTF-8 3-byte sequence at sample boundary
    utf8_full = ("你好世界" * 20).encode("utf-8")
    utf8_cut = utf8_full[:-1]  # Cut last 3-byte char in the middle
    assert detect_text_encoding(utf8_cut) == ("utf-8", "UTF-8")

    # Truncated GB18030 2-byte sequence at sample boundary
    gbk_full = ("你好世界" * 20).encode("gb18030")
    gbk_cut = gbk_full[:-1]  # Cut last 2-byte char in half
    assert detect_text_encoding(gbk_cut) == ("gb18030", "GB18030")


def test_resolve_codec_and_display_names() -> None:
    assert resolve_codec_name("UTF-8 with BOM") == "utf-8-sig"
    assert resolve_codec_name("UTF-16 LE") == "utf-16-le"
    assert resolve_codec_name("Windows-1252") == "cp1252"
    assert resolve_codec_name("GB18030") == "gb18030"
    assert format_display_encoding("utf-8") == "UTF-8"
    assert format_display_encoding("gb18030") == "GB18030"
    assert format_display_encoding("cp932") == "Shift-JIS"
    assert format_display_encoding("cp1252") == "Windows-1252"


def test_detect_utf16_without_bom() -> None:
    text = "Name,Value\r\nalpha,1\r\nбета,2\r\n"
    assert detect_text_encoding(text.encode("utf-16-le")) == ("utf-16-le", "UTF-16 LE")
    assert detect_text_encoding(text.encode("utf-16-be")) == ("utf-16-be", "UTF-16 BE")
    # Binary data with zero bytes is not text.
    assert detect_text_encoding(bytes(range(16)) * 8 + b"\0\1" * 40)[0] == "utf-8"


@pytest.mark.parametrize("encoding, text, expected", [
    ("gbk", "编码检测样例：第一行之后才出现中文。\n", "gb18030"),
    ("cp932", "ログの後に日本語のテキストが出ます。\n", "cp932"),
    ("cp1251", "Русский текст появляется далеко от начала файла.\n", "cp1251"),
])
def test_detector_looks_at_the_first_non_ascii_text(encoding: str, text: str, expected: str) -> None:
    raw = b"plain ascii log line\n" * 2500 + text.encode(encoding) * 50
    assert detect_text_encoding(raw)[0] == expected


def test_detector_input_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.utils import encoding_utils

    sizes: list[int] = []
    original = encoding_utils._detector_candidates
    monkeypatch.setattr(
        encoding_utils, "_detector_candidates", lambda s: sizes.append(len(s)) or original(s))
    assert detect_text_encoding("很长的中文文本内容。\n".encode("gbk") * 100_000)[0] == "gb18030"
    assert sizes == [encoding_utils.DETECT_BYTES]
