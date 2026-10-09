# Landing Page i18n Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Re-architect the marketing landing page generation to support 31+ languages via a centralized JSON data layer, a unified Python template generator, and a JS-based smart router.

**Architecture:** A single JSON file (`locales.json`) holds all marketing copy across locales. A generator script (`generate_all_landings.py`) loops through the JSON and injects strings into a master HTML template, outputting to locale-specific directories. The root `landing_page.html` reads `navigator.language` to route users appropriately.

**Tech Stack:** Python 3 (json, os), HTML5/JS (navigator API), pytest (BeautifulSoup4) for regression.

**Spec:** `docs/superpowers/specs/2026-10-09-landing-page-i18n-design.md`

## Global Constraints

- **Single Source of Truth**: All marketing copy MUST live in `docs/landing/locales.json`.
- **Template Isolation**: `scripts/generate_all_landings.py` must contain exactly ONE HTML template string.
- **Image Paths**: All generated HTML files will reside at `docs/landing/<lang>/index.html`, so the relative path to screenshots is fixed at `../../../resource/images/screenshots/`.
- **Fallback**: The smart router must default to `en` if the user's browser language is unsupported.

## Review Focus

- Invalid JSON syntax in `locales.json` crashing the generator.
- Missing translation keys for a specific language resulting in blank UI elements.
- The JS router failing on browsers that block `navigator.language`.
- Image paths breaking because the generator outputs to nested folders but uses old relative paths.

---

### Task 1: Scaffolding and Locales JSON Data Layer

**Files:**
- Create: `tests/test_landing_i18n.py`
- Create: `docs/landing/locales.json`

**Interfaces:**
- Produces: `docs/landing/locales.json` with keys `zh_CN` and `en` fully populated.

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_i18n.py::test_locales_json_exists_and_valid -v`
Expected: FAIL

- [ ] **Step 3: Implement `docs/landing/locales.json`**

Extract the existing English and Chinese copy from `scripts/generate_landing.py` and `scripts/generate_landing_en.py` into a strict JSON structure. Define all keys like `nav_dual_panel`, `hero_headline`, `theme1_tab1`, etc.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_i18n.py::test_locales_json_exists_and_valid -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_landing_i18n.py docs/landing/locales.json
git commit -m "feat(landing): scaffold locales json data layer"
```

---

### Task 2: Unified Python HTML Generator

**Files:**
- Create: `scripts/generate_all_landings.py`
- Modify: `tests/test_landing_i18n.py`

**Interfaces:**
- Consumes: `docs/landing/locales.json`
- Produces: Generated HTML files in `docs/landing/zh_CN/index.html` and `docs/landing/en/index.html`.

- [ ] **Step 1: Write the failing tests**

```python
def test_generator_outputs_html_files():
    assert os.path.exists("docs/landing/zh_CN/index.html")
    assert os.path.exists("docs/landing/en/index.html")

def test_generated_html_contains_correct_paths():
    with open("docs/landing/en/index.html", "r", encoding="utf-8") as f:
        html = f.read()
    assert "../../../resource/images/screenshots/" in html
    assert "../../resource/images/screenshots/" not in html
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_i18n.py -v`
Expected: FAIL (files do not exist yet)

- [ ] **Step 3: Implement `scripts/generate_all_landings.py`**

Write a script that reads `locales.json`. Define `HTML_TEMPLATE` containing `{lang}` and format keys (e.g., `{page_title}`). Iterate `for lang, strings in data.items():`, ensure target dir `docs/landing/{lang}` exists, and write `HTML_TEMPLATE.format(lang=lang, **strings)` to `docs/landing/{lang}/index.html`. 

- [ ] **Step 4: Execute generator and verify tests pass**

Run: `python scripts/generate_all_landings.py`
Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_i18n.py -v`
Expected: PASS

- [ ] **Step 5: Delete legacy scripts and commit**

```bash
git rm scripts/generate_landing.py scripts/generate_landing_en.py
git add scripts/generate_all_landings.py tests/test_landing_i18n.py
git commit -m "feat(landing): implement unified python template generator"
```

---

### Task 3: Smart JavaScript Router Hub

**Files:**
- Modify: `landing_page.html` (and remove `landing_page_en.html`)

**Interfaces:**
- Consumes: Browser `navigator.language`
- Produces: Redirect to `/docs/landing/<lang>/index.html`

- [ ] **Step 1: Implement `landing_page.html`**

Replace the current meta-refresh with an HTML shell containing a JS `<script>` that detects `navigator.language`, normalizes it (e.g. `zh-CN` -> `zh_CN`), checks against a hardcoded list of available locales (e.g., `['en', 'zh_CN']`), and redirects via `window.location.replace`. Add a fallback `<noscript>` linking to `docs/landing/en/index.html`.

- [ ] **Step 2: Delete duplicate router and commit**

```bash
git rm landing_page_en.html
git add landing_page.html
git commit -m "feat(landing): implement smart js language router"
```

---

### Task 4: AI Batch Translation of 29 Languages

**Files:**
- Modify: `docs/landing/locales.json`
- Modify: `landing_page.html` (update supported languages array in JS)

**Interfaces:**
- Consumes: `docs/landing/locales.json` base keys.

- [ ] **Step 1: AI Translation Loop**

The implementing agent will read the `en` keys, translate them into the remaining 29 supported locales found in `src/atbcmder/locale/` (e.g. `ja`, `fr`, `de`, `es`, `ko`, `ru`, etc.). The agent must update `docs/landing/locales.json` with these vivid translations. *Note: this step should be done via a Python script or iterative updates to avoid context window blowouts.*

- [ ] **Step 2: Regenerate all HTML pages**

Run: `python scripts/generate_all_landings.py`

- [ ] **Step 3: Commit**

```bash
git add docs/landing/locales.json docs/landing/*/index.html
git commit -m "feat(landing): add AI translations for all 31 locales"
```
