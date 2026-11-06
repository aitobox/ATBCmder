import os
import pytest
from atbcmder.core.archive_drivers import get_driver, ZipDriver, TarDriver, SevenZipDriver

def test_driver_registry():
    driver_class = get_driver("test.zip")
    assert driver_class == ZipDriver
    driver_class = get_driver("test.tar.gz")
    assert driver_class == TarDriver
    driver_class = get_driver("test.7z")
    assert driver_class == SevenZipDriver
    
    with pytest.raises(ValueError):
        get_driver("test.unknown")

def test_zip_driver(tmp_path):
    zip_path = str(tmp_path / "test.zip")
    src_file = tmp_path / "src.txt"
    src_file.write_text("hello zip")
    
    # Write
    driver = ZipDriver(zip_path, "w")
    driver.add_file(str(src_file), "src.txt")
    driver.close()
    
    # Read
    driver = ZipDriver(zip_path, "r")
    members = driver.get_members()
    assert len(members) == 1
    assert members[0].name == "src.txt"
    assert not members[0].is_dir
    driver.extract_member(members[0], str(tmp_path / "out"))
    driver.close()
    
    assert (tmp_path / "out" / "src.txt").read_text() == "hello zip"

def test_tar_driver(tmp_path):
    tar_path = str(tmp_path / "test.tar.gz")
    src_file = tmp_path / "src.txt"
    src_file.write_text("hello tar")
    
    # Write
    driver = TarDriver(tar_path, "w")
    driver.add_file(str(src_file), "src.txt")
    driver.close()
    
    # Read
    driver = TarDriver(tar_path, "r")
    members = driver.get_members()
    assert len(members) == 1
    assert members[0].name == "src.txt"
    assert not members[0].is_dir
    driver.extract_member(members[0], str(tmp_path / "out"))
    driver.close()
    
    assert (tmp_path / "out" / "src.txt").read_text() == "hello tar"

def test_sevenzip_driver_mocked(tmp_path, monkeypatch):
    import sys
    # Mock sys.modules to simulate missing py7zr
    monkeypatch.setitem(sys.modules, 'py7zr', None)
    
    with pytest.raises(ImportError, match="py7zr is required for 7z support"):
        SevenZipDriver(str(tmp_path / "test.7z"), "w")


def test_zip_driver_symlinks(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("hello target")
    
    valid_link = tmp_path / "valid_link"
    valid_link.symlink_to("target.txt")  # relative: stays inside the extraction root
    
    broken_link = tmp_path / "broken_link"
    broken_link.symlink_to("non_existent.txt")
    
    zip_path = str(tmp_path / "test_symlinks.zip")
    driver = ZipDriver(zip_path, "w")
    driver.add_file(str(target), "target.txt")
    driver.add_file(str(valid_link), "valid_link")
    driver.add_file(str(broken_link), "broken_link")
    driver.close()
    
    # Read & extract
    driver = ZipDriver(zip_path, "r")
    members = driver.get_members()
    assert len(members) == 3
    out_dir = tmp_path / "out_symlinks"
    for m in members:
        assert not m.is_dir
        driver.extract_member(m, str(out_dir))
    driver.close()
    
    ext_valid = out_dir / "valid_link"
    ext_broken = out_dir / "broken_link"
    assert ext_valid.is_symlink()
    assert ext_valid.read_text() == "hello target"
    assert ext_broken.is_symlink()


def test_zip_driver_large_file_streaming_compression(tmp_path):
    """Verify that files >= 1MB packed with progress_callback are compressed, not stored raw."""
    large_file = tmp_path / "large.bin"
    # Write 2MB of compressible data
    large_file.write_bytes(b"X" * (2 * 1024 * 1024))

    zip_path = str(tmp_path / "large_compressed.zip")
    driver = ZipDriver(zip_path, "w")

    progress_chunks = []
    def on_progress(bytes_written: int):
        progress_chunks.append(bytes_written)

    driver.add_file(str(large_file), "large.bin", progress_callback=on_progress)
    driver.close()

    assert sum(progress_chunks) == 2 * 1024 * 1024

    # Verify that the file inside zip is compressed
    driver_read = ZipDriver(zip_path, "r")
    members = driver_read.get_members()
    assert len(members) == 1
    m = members[0]
    assert m.name == "large.bin"
    assert m.size == 2 * 1024 * 1024
    # The compressed size should be significantly smaller than 2MB
    compressed_size = m.original_obj.compress_size
    assert compressed_size < 100 * 1024, f"File was not compressed! compress_size={compressed_size}"

    # Verify extraction integrity
    out_dir = tmp_path / "out_large"
    driver_read.extract_member(m, str(out_dir))
    driver_read.close()

    extracted_file = out_dir / "large.bin"
    assert extracted_file.exists()
    assert extracted_file.stat().st_size == 2 * 1024 * 1024
    assert extracted_file.read_bytes()[:100] == b"X" * 100


def test_decode_zip_filename_encodings():
    import zipfile
    import struct
    import zlib
    from atbcmder.core.archive_drivers import decode_zip_filename

    # 1. UTF-8 with 0x800 flag set
    info_utf8 = zipfile.ZipInfo("测试中文_utf8.txt")
    info_utf8.flag_bits |= 0x800
    assert decode_zip_filename(info_utf8) == "测试中文_utf8.txt"

    # 2. GB18030 without 0x800 flag (common in Windows zip files)
    gbk_bytes = "测试中文_gbk/子目录/文件.txt".encode("gb18030")
    cp437_str = gbk_bytes.decode("cp437")
    info_gbk = zipfile.ZipInfo(cp437_str)
    info_gbk.flag_bits = 0
    assert decode_zip_filename(info_gbk) == "测试中文_gbk/子目录/文件.txt"

    # 3. UTF-8 bytes without 0x800 flag
    utf8_bytes = "测试中文_utf8_noflag.txt".encode("utf-8")
    cp437_utf8_str = utf8_bytes.decode("cp437")
    info_utf8_noflag = zipfile.ZipInfo(cp437_utf8_str)
    info_utf8_noflag.flag_bits = 0
    assert decode_zip_filename(info_utf8_noflag) == "测试中文_utf8_noflag.txt"

    # 4. Info-ZIP Unicode Path Extra Field (0x7075)
    std_filename_bytes = b"standard_name.txt"
    unicode_name = "Unicode附加字段_测试.txt"
    unicode_bytes = unicode_name.encode("utf-8")
    crc = zlib.crc32(std_filename_bytes) & 0xffffffff
    extra_data = struct.pack("<HHBI", 0x7075, 1 + 4 + len(unicode_bytes), 1, crc) + unicode_bytes

    info_extra = zipfile.ZipInfo(std_filename_bytes.decode("cp437"))
    info_extra.flag_bits = 0
    info_extra.extra = extra_data
    assert decode_zip_filename(info_extra) == unicode_name


def test_zip_driver_chinese_packing_and_extraction(tmp_path):
    chinese_dir = tmp_path / "中文测试目录"
    chinese_dir.mkdir()
    sub_dir = chinese_dir / "嵌套子目录"
    sub_dir.mkdir()

    small_file = sub_dir / "小文件.txt"
    small_file.write_text("你好，世界！", encoding="utf-8")

    large_file = chinese_dir / "大数据文件.bin"
    large_file.write_bytes(b"A" * (1024 * 1024 + 512))

    symlink_target = chinese_dir / "软链接目标.txt"
    symlink_target.write_text("目标文件内容", encoding="utf-8")

    symlink_file = chinese_dir / "中文软链接"
    symlink_file.symlink_to(symlink_target.name)

    zip_path = str(tmp_path / "中文归档.zip")
    driver = ZipDriver(zip_path, "w")

    # Add directory
    driver.add_file(str(chinese_dir), "中文测试目录")
    # Add small file
    driver.add_file(str(small_file), "中文测试目录/嵌套子目录/小文件.txt")
    # Add large file with streaming
    progress_called = []
    driver.add_file(str(large_file), "中文测试目录/大数据文件.bin", progress_callback=lambda s: progress_called.append(s))
    # Add symlink
    driver.add_file(str(symlink_file), "中文测试目录/中文软链接")
    driver.close()

    assert sum(progress_called) == 1024 * 1024 + 512

    # Read and inspect members
    read_driver = ZipDriver(zip_path, "r")
    members = read_driver.get_members()
    member_names = [m.name for m in members]

    assert "中文测试目录/嵌套子目录/小文件.txt" in member_names
    assert "中文测试目录/大数据文件.bin" in member_names
    assert "中文测试目录/中文软链接" in member_names

    # Extract all members
    extract_dir = tmp_path / "解压输出"
    read_driver.extract_members(members, str(extract_dir))
    read_driver.close()

    # Verify extracted contents
    extracted_small = extract_dir / "中文测试目录" / "嵌套子目录" / "小文件.txt"
    assert extracted_small.exists()
    assert extracted_small.read_text(encoding="utf-8") == "你好，世界！"

    extracted_large = extract_dir / "中文测试目录" / "大数据文件.bin"
    assert extracted_large.exists()
    assert extracted_large.stat().st_size == 1024 * 1024 + 512

    extracted_link = extract_dir / "中文测试目录" / "中文软链接"
    assert extracted_link.is_symlink()
    assert os.readlink(str(extracted_link)) == symlink_target.name


def test_tar_driver_chinese_legacy_and_utf8(tmp_path):
    import io
    import tarfile
    from atbcmder.core.archive_drivers import TarDriver

    # 1. Test standard UTF-8 TarDriver packing & extraction
    tar_path = str(tmp_path / "测试归档.tar.gz")
    src_file = tmp_path / "中文源文件.txt"
    src_file.write_text("TAR中文测试", encoding="utf-8")

    driver = TarDriver(tar_path, "w")
    driver.add_file(str(src_file), "中文目录/中文源文件.txt")
    driver.close()

    driver_read = TarDriver(tar_path, "r")
    members = driver_read.get_members()
    assert len(members) == 1
    assert members[0].name == "中文目录/中文源文件.txt"

    out_dir = tmp_path / "tar_out"
    driver_read.extract_member(members[0], str(out_dir))
    driver_read.close()

    assert (out_dir / "中文目录" / "中文源文件.txt").read_text(encoding="utf-8") == "TAR中文测试"

    # 2. Test legacy GNU tar with GBK encoded filename
    legacy_tar_path = str(tmp_path / "legacy_gbk.tar")
    with tarfile.open(legacy_tar_path, mode="w", format=tarfile.GNU_FORMAT, encoding="gb18030") as tf:
        ti = tarfile.TarInfo()
        ti.name = "旧版GBK目录/旧版文件.txt"
        ti.size = 12
        tf.addfile(ti, io.BytesIO("旧版内容测试".encode("gb18030")))

    legacy_driver = TarDriver(legacy_tar_path, "r")
    legacy_members = legacy_driver.get_members()
    assert len(legacy_members) == 1
    assert legacy_members[0].name == "旧版GBK目录/旧版文件.txt"

    legacy_out = tmp_path / "legacy_out"
    legacy_driver.extract_member(legacy_members[0], str(legacy_out))
    legacy_driver.close()

    extracted_legacy = legacy_out / "旧版GBK目录" / "旧版文件.txt"
    assert extracted_legacy.exists()
    assert extracted_legacy.read_text(encoding="gb18030") == "旧版内容测试"
