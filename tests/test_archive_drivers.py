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
    valid_link.symlink_to(target)
    
    broken_link = tmp_path / "broken_link"
    broken_link.symlink_to(tmp_path / "non_existent.txt")
    
    zip_path = str(tmp_path / "test_symlinks.zip")
    driver = ZipDriver(zip_path, "w")
    driver.add_file(str(valid_link), "valid_link")
    driver.add_file(str(broken_link), "broken_link")
    driver.close()
    
    # Read & extract
    driver = ZipDriver(zip_path, "r")
    members = driver.get_members()
    assert len(members) == 2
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


