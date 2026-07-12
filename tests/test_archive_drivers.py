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
