# System Language Follow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow users to set the app language to follow the system language.

**Architecture:** We will modify `config.py` to default `po_file` to `auto`. We will expose a new `detect_system_language()` function in `i18n.py`. We will modify `page_language.py` to add a "System Language" option at the top of the language dropdown, and provide an inline hint about the detected language and its support status. We'll update the `.po` files to include the new strings.

**Tech Stack:** Python 3.12+, PySide6, gettext

## Global Constraints

- Python 3.12+ (type hints everywhere)
- macOS (cross-platform Qt)
- Testing with pytest

---

### Task 1: Update Config Default

**Files:**
- Modify: `src/atbcmder/core/config.py:141`

**Interfaces:**
- Produces: `Config` with `language.po_file` defaulting to `"auto"` instead of `"en"`.

- [ ] **Step 1: Write the failing test**

```python
# Create tests/test_config_language.py
import pytest
from atbcmder.core.config import Config

def test_config_default_language_is_auto(tmp_path):
    # Test that a fresh config defaults po_file to "auto"
    config_file = tmp_path / "atbcmder.xml"
    cfg = Config()
    cfg.load(str(config_file))
    
    # Check default
    assert cfg.get("language", "po_file", default=None) == "auto"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_config_language.py -v`
Expected: FAIL because default is currently "en".

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/core/config.py`:
Change `"po_file": "en",` to `"po_file": "auto",` in the `DEFAULTS` dictionary (around line 141).

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src pytest tests/test_config_language.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/config.py tests/test_config_language.py
git commit -m "feat: default po_file config to auto"
```

---

### Task 2: Expose System Language Detection

**Files:**
- Modify: `src/atbcmder/core/i18n.py`
- Modify: `tests/test_i18n.py`

**Interfaces:**
- Produces: `detect_system_language() -> str` in `atbcmder.core.i18n`

- [ ] **Step 1: Write the failing test**

Modify `tests/test_i18n.py`:
```python
def test_detect_system_language(monkeypatch):
    from atbcmder.core.i18n import detect_system_language
    import locale
    
    # Test valid locale
    monkeypatch.setattr(locale, "getlocale", lambda: ("zh_CN", "UTF-8"))
    assert detect_system_language() == "zh_CN"
    
    # Test exception fallback
    def raise_err():
        raise ValueError("Unknown locale")
    monkeypatch.setattr(locale, "getlocale", raise_err)
    assert detect_system_language() == "en"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_i18n.py::TestI18n::test_detect_system_language -v`
Expected: FAIL with "cannot import name 'detect_system_language'"

- [ ] **Step 3: Write minimal implementation**

Add to `src/atbcmder/core/i18n.py` (e.g., after `current_language`):
```python
def detect_system_language() -> str:
    """Return the raw system locale language code, e.g. 'zh_CN' or 'en'."""
    try:
        lang_code, _ = _locale.getlocale()
        return lang_code or "en"
    except Exception:
        return "en"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src pytest tests/test_i18n.py::TestI18n::test_detect_system_language -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/i18n.py tests/test_i18n.py
git commit -m "feat: expose detect_system_language in i18n"
```

---

### Task 3: Update Language Settings UI

**Files:**
- Modify: `src/atbcmder/ui/options/page_language.py`

**Interfaces:**
- Consumes: `detect_system_language()` from Task 2.
- Produces: Updated Language page UI with "System Language" option and dynamic hint.

- [ ] **Step 1: Write the failing test**

```python
# Create tests/test_page_language.py
import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_language import LanguagePage
from atbcmder.core.config import Config

def test_language_page_auto_option(qtbot, tmp_path):
    # Setup isolated config
    Config._instance = None
    cfg = Config()
    cfg.load(str(tmp_path / "test.xml"))
    cfg.set("language", "po_file", "auto")
    
    page = LanguagePage()
    qtbot.addWidget(page)
    
    # Auto should be selected
    assert page._lang_combo.currentData() == "auto"
    assert "System Language" in page._lang_combo.currentText()
    
    # Save should write "auto"
    page.save_settings()
    assert cfg.get("language", "po_file") == "auto"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_page_language.py -v`
Expected: FAIL, as `currentData()` won't be "auto" and text won't have "System Language".

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/ui/options/page_language.py`. 
Add imports: `from PySide6.QtGui import QStandardItemModel, QStandardItem` and `from atbcmder.core.i18n import detect_system_language`.

Add `self._lang_hint = QLabel()` in `_build_ui()` below the combo box and style it (e.g. bold). Connect `self._lang_combo.currentIndexChanged.connect(self._on_combo_changed)` in `_build_ui()`.

Update `load_settings()`:
```python
    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        langs = list_available_languages()
        
        model = QStandardItemModel()
        
        # Add System Language
        sys_item = QStandardItem(tr("System Language"))
        sys_item.setData("auto")
        model.appendRow(sys_item)
        
        # Add Separator
        sep_item = QStandardItem("─────")
        sep_item.setEnabled(False)
        sep_item.setSelectable(False)
        model.appendRow(sep_item)
        
        # Add actual languages
        for lang in langs:
            item = QStandardItem(lang)
            item.setData(lang)
            model.appendRow(item)
            
        self._lang_combo.setModel(model)

        current = cfg.get("language", "po_file", default="auto")
        if current in ("auto", "", None):
            self._lang_combo.setCurrentIndex(0)
        else:
            idx = self._lang_combo.findData(current)
            if idx >= 0:
                self._lang_combo.setCurrentIndex(idx)

        self._on_combo_changed(self._lang_combo.currentIndex())
        self.mark_clean()
```

Add `_on_combo_changed()`:
```python
    def _on_combo_changed(self, index: int) -> None:
        data = self._lang_combo.itemData(index)
        if data == "auto":
            sys_lang = detect_system_language()
            avail = list_available_languages()
            if sys_lang in avail:
                self._lang_hint.setStyleSheet("color: #2196F3;")
                self._lang_hint.setText(tr("Detected system language: %s") % sys_lang)
            else:
                self._lang_hint.setStyleSheet("color: #FF9800;")
                self._lang_hint.setText(tr("Your system language (%s) is not supported — displaying in English") % sys_lang)
            self._lang_hint.show()
        else:
            self._lang_hint.hide()
```

Update `save_settings()`:
```python
    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        data = self._lang_combo.currentData()
        cfg.set("language", "po_file", data if data else "auto")
        cfg.save()
        self.mark_clean()
```

Update `reset_defaults()`:
```python
    def reset_defaults(self) -> None:
        from atbcmder.core.config import Config
        Config().set("language", "po_file", "auto")
        self.load_settings()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src pytest tests/test_page_language.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_language.py tests/test_page_language.py
git commit -m "feat: add System Language option to language settings"
```

---

### Task 4: Add Translations

**Files:**
- Modify: `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po`
- Modify: `src/atbcmder/locale/zh_TW/LC_MESSAGES/atbcmder.po`

**Interfaces:**
- Produces: Translated strings for the new UI labels.

- [ ] **Step 1: Write minimal implementation**

Append these strings to `zh_CN` `.po`:
```
msgid "System Language"
msgstr "系统语言"

msgid "Detected system language: %s"
msgstr "检测到系统语言：%s"

msgid "Your system language (%s) is not supported — displaying in English"
msgstr "您的系统语言（%s）暂不支持，已回退至英文显示"
```

Append these strings to `zh_TW` `.po`:
```
msgid "System Language"
msgstr "系統語言"

msgid "Detected system language: %s"
msgstr "偵測到系統語言：%s"

msgid "Your system language (%s) is not supported — displaying in English"
msgstr "您的系統語言（%s）尚未支援，已改以英文顯示"
```

- [ ] **Step 2: Run msgfmt to compile**

Run: `msgfmt src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po -o src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.mo`
Run: `msgfmt src/atbcmder/locale/zh_TW/LC_MESSAGES/atbcmder.po -o src/atbcmder/locale/zh_TW/LC_MESSAGES/atbcmder.mo`

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.mo
git add src/atbcmder/locale/zh_TW/LC_MESSAGES/atbcmder.po src/atbcmder/locale/zh_TW/LC_MESSAGES/atbcmder.mo
git commit -m "i18n: add translations for system language settings"
```
