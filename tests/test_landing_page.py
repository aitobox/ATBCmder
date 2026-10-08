import os
import re
from bs4 import BeautifulSoup
import pytest

LANDING_HTML_PATH = "docs/landing/index.html"
SCREENSHOTS_DIR = "resource/images/screenshots"

def test_landing_page_html_exists():
    assert os.path.isfile(LANDING_HTML_PATH), f"{LANDING_HTML_PATH} does not exist"

def test_landing_page_app_store_url():
    with open(LANDING_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    assert "https://apps.apple.com/app/atbcmder/id6792398333" in html

def test_landing_page_architecture_copy():
    with open(LANDING_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    assert "Apple Silicon" in html
    assert "Intel" in html

def test_landing_page_five_themes_exist():
    with open(LANDING_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    soup = BeautifulSoup(html, "html.parser")
    for theme_id in ["dual-panel", "universal-preview", "remote-vfs", "system-tools", "instant-search"]:
        assert soup.find(id=theme_id) is not None, f"Theme section #{theme_id} missing"

def test_landing_page_all_screenshots_referenced():
    with open(LANDING_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    screenshot_files = [f for f in os.listdir(SCREENSHOTS_DIR) if f.endswith(".png")]
    assert len(screenshot_files) == 33
    for img_file in screenshot_files:
        assert img_file in html, f"Screenshot {img_file} is not referenced in landing page"
