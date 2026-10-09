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

def test_generator_outputs_html_files():
    assert os.path.exists("docs/landing/zh_CN/index.html")
    assert os.path.exists("docs/landing/en/index.html")

def test_generated_html_contains_correct_paths():
    with open("docs/landing/en/index.html", "r", encoding="utf-8") as f:
        html = f.read()
    assert "../../../resource/images/screenshots/" in html
    # Make sure we didn't accidentally use exactly ../../ instead of ../../../
    assert 'src="../../resource' not in html

def test_landing_page_zh_fallback_logic():
    with open("landing_page.html", "r", encoding="utf-8") as f:
        content = f.read()
    assert "prefix === 'zh'" in content
