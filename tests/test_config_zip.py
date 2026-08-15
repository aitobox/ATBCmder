import os
import zipfile
from pathlib import Path
from atbcmder.core.config import Config

def test_export_all_to_zip(tmp_path):
    # Set up dummy config dir
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "atbcmder.xml").write_text("<test></test>")
    (config_dir / "atbcmder.xml.bak").write_text("<bak></bak>")
    (config_dir / "hotlist.xml").write_text("<hot></hot>")
    
    cfg = Config()
    
    # Mock atbcmder.core.config._CONFIG_DIR
    import atbcmder.core.config
    original_config_dir = atbcmder.core.config._CONFIG_DIR
    atbcmder.core.config._CONFIG_DIR = config_dir
    
    zip_path = tmp_path / "out.zip"
    try:
        cfg.export_all_to_zip(str(zip_path))
        
        assert zip_path.exists()
        with zipfile.ZipFile(zip_path, 'r') as zf:
            names = zf.namelist()
            assert "atbcmder.xml" in names
            assert "hotlist.xml" in names
            assert "atbcmder.xml.bak" not in names
    finally:
        atbcmder.core.config._CONFIG_DIR = original_config_dir

def test_import_all_from_zip(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    
    zip_path = tmp_path / "in.zip"
    with zipfile.ZipFile(zip_path, 'w') as zf:
        zf.writestr("imported.xml", "<imported></imported>")
    
    cfg = Config()
    import atbcmder.core.config
    original_config_dir = atbcmder.core.config._CONFIG_DIR
    atbcmder.core.config._CONFIG_DIR = config_dir
    
    try:
        cfg.import_all_from_zip(str(zip_path))
        assert (config_dir / "imported.xml").exists()
        assert (config_dir / "imported.xml").read_text() == "<imported></imported>"
    finally:
        atbcmder.core.config._CONFIG_DIR = original_config_dir
