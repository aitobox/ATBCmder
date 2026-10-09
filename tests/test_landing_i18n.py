import json
import os

def test_locales_json_exists_and_valid():
    path = "docs/landing/locales.json"
    assert os.path.exists(path)
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    assert "en" in data
    assert "zh_CN" in data
    # Check baseline keys
    assert "page_title" in data["en"]
    assert "hero_headline" in data["zh_CN"]
