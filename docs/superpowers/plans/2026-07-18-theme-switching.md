# Theme Switching Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a working theme switcher with Classic (Fusion), Dark, and Light themes that applies immediately on save.

**Architecture:** A new `ThemeManager` singleton handles applying the correct QSS or Fusion style to the QApplication. `page_general.py` saves the choice and triggers the manager.

**Tech Stack:** PySide6, Python 3.12+, qdarktheme

## Global Constraints

- Default theme is `classic`
- Must use `tr()` for all UI strings
- Must not crash if `qdarktheme` is missing when applying `classic` theme
- Code must use type hints and adhere to existing patterns

---

### Task 1: Add qdarktheme dependency

**Files:**
- Modify: `requirements.txt`
- Modify: `environment.yml`

**Interfaces:**
- Produces: `qdarktheme` available in the conda environment

- [ ] **Step 1: Add to requirements.txt**

Modify `requirements.txt` to include `pyqtdarktheme-fork`.

```text
 qrcode==8.2
+pyqtdarktheme-fork==2.3.6
 requests==2.32.3
```

- [ ] **Step 2: Add to environment.yml**

Modify `environment.yml` to include `pyqtdarktheme-fork` under the pip section.

```yaml
       - pytest-qt==4.5.0
       - python-dateutil==2.9.0.post0
       - python-docx==1.2.0
       - python-pptx==1.0.2
+      - pyqtdarktheme-fork==2.3.6
       - requests==2.32.3
       - rsa==4.9
```

- [ ] **Step 3: Install the dependency**

Run: `conda env update -n ATBCmder -f environment.yml`
Expected: Environment updates successfully.

- [ ] **Step 4: Commit**

```bash
git add requirements.txt environment.yml
git commit -m "build: add qdarktheme dependency for theme switching"
```

---

### Task 2: Create ThemeManager

**Files:**
- Create: `src/atbcmder/core/theme_manager.py`
- Create: `tests/test_theme_manager.py`

**Interfaces:**
- Produces: `ThemeManager.instance().apply(theme: str) -> None`

- [ ] **Step 1: Write the failing test**

Create `tests/test_theme_manager.py`.

```python
import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.core.theme_manager import ThemeManager

def test_theme_manager_classic(qapp: QApplication) -> None:
    # Set a dummy style first
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    
    manager = ThemeManager.instance()
    manager.apply("classic")
    
    # Classic should restore Fusion and clear stylesheet
    assert qapp.style().objectName() == "fusion"
    assert qapp.styleSheet() == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_manager.py -v`
Expected: FAIL (ModuleNotFoundError for atbcmder.core.theme_manager)

- [ ] **Step 3: Write minimal implementation**

Create `src/atbcmder/core/theme_manager.py`.

```python
"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

from PySide6.QtWidgets import QApplication


class ThemeManager:
    """Singleton manager for applying application themes."""
    _instance: ThemeManager | None = None

    @classmethod
    def instance(cls) -> ThemeManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def apply(self, theme: str) -> None:
        """Apply theme by name: 'classic', 'dark', or 'light'."""
        app = QApplication.instance()
        if app is None:
            return

        if theme == "classic":
            app.setStyle("Fusion")
            app.setStyleSheet("")
        elif theme in ("dark", "light"):
            try:
                import qdarktheme
                qdarktheme.setup_theme(theme)
            except ImportError:
                print(f"Warning: qdarktheme not installed, cannot apply {theme} theme.")
                # Fallback to classic
                app.setStyle("Fusion")
                app.setStyleSheet("")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_manager.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/theme_manager.py tests/test_theme_manager.py
git commit -m "feat(core): add ThemeManager for applying classic/dark/light themes"
```

---

### Task 3: Update Config Default

**Files:**
- Modify: `src/atbcmder/core/config.py`

**Interfaces:**
- Produces: `ui.theme` default is `"classic"` instead of `"auto"`

- [ ] **Step 1: Write the failing test**

Modify or create `tests/test_config.py` (assuming it exists, otherwise create it) to check the default theme.
For simplicity, let's just write a direct check as a python script if no test file exists, or add to `tests/test_config.py`. Let's create `tests/test_theme_config.py`.

```python
from atbcmder.core.config import Config

def test_default_theme_is_classic():
    cfg = Config()
    # Mock an empty dict or rely on defaults
    # Since config uses a default dict structure, we can test it directly
    # Wait, the config is a singleton and loads from file. Let's test the default value directly if possible.
    # Actually, let's just verify the DEFAULT_CONFIG dictionary.
    assert cfg.get("ui", "theme", default="classic") == "classic"
    
    # Better: check the actual hardcoded dict in config.py
    # We will just write a script to check it if test is too complex.
    # Let's write a simple test for the get fallback.
```
Actually, the config defaults are hardcoded in `DEFAULT_CONFIG`.
Create `tests/test_config_defaults.py`:

```python
from atbcmder.core.config import DEFAULT_CONFIG

def test_default_theme():
    assert DEFAULT_CONFIG["ui"]["theme"] == "classic"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config_defaults.py -v`
Expected: FAIL (AssertionError: 'auto' == 'classic')

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/core/config.py`, change line ~123:

```python
     "ui": {
-        "theme": "auto",  # auto, light, dark
+        "theme": "classic",  # classic, light, dark
         "font_size": 13,
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config_defaults.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/config.py tests/test_config_defaults.py
git commit -m "fix(config): change default theme from auto to classic"
```

---

### Task 4: Hook ThemeManager into Main

**Files:**
- Modify: `src/atbcmder/main.py`

**Interfaces:**
- Consumes: `ThemeManager.instance().apply(theme)`

- [ ] **Step 1: Write the failing test**

We won't write a full integration test for `main.py` execution here, but we can verify by running the app. Since TDD expects a test, let's write a mock test for `main.py` theme application.
Actually, it's safer to just do a manual verification for `main.py` bootstrapping.
Let's skip the pytest for `main()` and do a manual verification step.

Run: `PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main`
Expected: App launches normally.

- [ ] **Step 2: Write minimal implementation**

Modify `src/atbcmder/main.py` to import and call `ThemeManager`.

```python
@@ -10,6 +10,7 @@
 
 from .core import i18n
 from .core.config import Config, config_file_path, ensure_config_directory
+from .core.theme_manager import ThemeManager
 from .ui.main_window import MainWindow
 
 
@@ -75,6 +76,10 @@
     font.setPointSize(font_size)
     app.setFont(font)
 
+    # Apply theme
+    theme = cfg.get("ui", "theme", default="classic")
+    ThemeManager.instance().apply(theme)
+
     # Launch main window
     window = MainWindow()
```

- [ ] **Step 3: Run app to verify**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main`
Expected: App launches without crashing, and applies the classic theme (Fusion).

- [ ] **Step 4: Commit**

```bash
git add src/atbcmder/main.py
git commit -m "feat(main): apply configured theme on application startup"
```

---

### Task 5: Update Preferences UI

**Files:**
- Modify: `src/atbcmder/ui/options/page_general.py`

**Interfaces:**
- Consumes: `ThemeManager.instance().apply(theme)`

- [ ] **Step 1: Write the failing test**

Create `tests/test_page_general_theme.py`.

```python
import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.core.theme_manager import ThemeManager

def test_general_page_theme_options(qtbot):
    page = GeneralPage()
    qtbot.addWidget(page)
    
    # Check combo box items
    items = [page.theme_combo.itemText(i) for i in range(page.theme_combo.count())]
    # We can't strictly assert translated strings easily without context, but we can check count
    assert page.theme_combo.count() == 3
    
    # Test save_settings triggers theme manager (mock it)
    page.theme_combo.setCurrentIndex(1) # Dark
    page.save_settings()
    
    assert page._cfg.get("ui", "theme") == "dark"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_page_general_theme.py -v`
Expected: FAIL (because the combo logic and config setting doesn't map correctly yet, or saves "dark" but combo text was "Dark")

- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/ui/options/page_general.py`.

```python
@@ -4,6 +4,7 @@
 )
 from atbcmder.core.config import Config
 from atbcmder.core.i18n import tr
+from atbcmder.core.theme_manager import ThemeManager
 
 
 class GeneralPage(QWidget):
@@ -51,8 +52,9 @@
         ui_layout = QFormLayout(self._ui_box)
 
         self.theme_combo = QComboBox(self._ui_box)
-        for k in ["Auto", "Light", "Dark"]: self.theme_combo.addItem("", k)
+        self.theme_combo.addItem("", "classic")
+        self.theme_combo.addItem("", "dark")
+        self.theme_combo.addItem("", "light")
 
         self.font_spin = QSpinBox(self._ui_box)
         self.font_spin.setRange(8, 24)
@@ -82,6 +84,9 @@
         self._ui_box.setTitle(tr("General Layout"))
         self._theme_label.setText(tr("Application Theme:"))
         self._font_label.setText(tr("Default Font Size:"))
+        self.theme_combo.setItemText(0, tr("Classic"))
+        self.theme_combo.setItemText(1, tr("Dark"))
+        self.theme_combo.setItemText(2, tr("Light"))
 
     def load_settings(self) -> None:
         self.show_hidden_cb.setChecked(self._cfg.get("view", "show_hidden", default=False))
@@ -92,7 +97,14 @@
         self.use_trash_cb.setChecked(self._cfg.get("operations", "use_trash", default=True))
         self.buffer_spin.setValue(self._cfg.get("operations", "copy_buffer_size", default=524288))
 
-        self.theme_combo.setCurrentText(self._cfg.get("ui", "theme", default="Auto").capitalize())
+        theme_val = self._cfg.get("ui", "theme", default="classic")
+        if theme_val == "dark":
+            self.theme_combo.setCurrentIndex(1)
+        elif theme_val == "light":
+            self.theme_combo.setCurrentIndex(2)
+        else:
+            self.theme_combo.setCurrentIndex(0)
+            
         self.font_spin.setValue(self._cfg.get("ui", "font_size", default=13))
 
     def save_settings(self) -> None:
@@ -104,5 +116,9 @@
         self._cfg.set("operations", "use_trash", self.use_trash_cb.isChecked())
         self._cfg.set("operations", "copy_buffer_size", self.buffer_spin.value())
 
-        self._cfg.set("ui", "theme", self.theme_combo.currentText().lower())
+        theme_val = self.theme_combo.itemData(self.theme_combo.currentIndex())
+        if not theme_val:  # Fallback just in case
+            theme_val = "classic"
+        self._cfg.set("ui", "theme", theme_val)
         self._cfg.set("ui", "font_size", self.font_spin.value())
+        ThemeManager.instance().apply(theme_val)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_page_general_theme.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_general.py tests/test_page_general_theme.py
git commit -m "feat(ui): update general page theme options and apply on save"
```
