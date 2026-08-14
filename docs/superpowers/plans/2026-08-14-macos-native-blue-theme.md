# macOS Native (Aqua Blue) Theme Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the complete macOS Sequoia / Sonoma "Aqua Blue" visual theme palette across the main UI, dialogs, tooltips, players, and widgets for the `stylish` ("macOS Native") theme in ATBCmder.

**Architecture:** Build a cohesive QSS design system in `ThemeManager` (`STYLISH_QSS`) with unified color tokens (Apple System Blue `#007AFF`), focus rings, transparent frosted tooltips, customized media sliders, and form controls, while ensuring other themes (`classic`, `light`, `dark`) remain completely unaffected.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), QSS, QPainter.

## Global Constraints

- Pure PySide6 + QSS, zero extra runtime dependencies.
- Strict isolation: Aqua Blue changes apply only to `theme == "stylish"`.
- Backward compatibility: `classic`, `light`, `dark` themes remain 100% functional and unmodified.
- All unit tests must pass: `PYTHONPATH=src conda run -n ATBCmder python -m pytest ...`.

---

### Task 1: Comprehensive Aqua Blue QSS System in `ThemeManager`

**Files:**
- Modify: `src/atbcmder/core/theme_manager.py`
- Test: `tests/test_theme_manager.py`

**Interfaces:**
- Consumes: `ThemeManager.apply("stylish")`
- Produces: `STYLISH_QSS` with `#007AFF` primary buttons, focus rings, frosted dark tooltips, sliders, group boxes, dialogs, and combo boxes.

- [ ] **Step 1: Write tests for Aqua Blue QSS components**
- [ ] **Step 2: Update `STYLISH_QSS` in `src/atbcmder/core/theme_manager.py`**
- [ ] **Step 3: Run pytest to verify `test_theme_manager.py` passes**
- [ ] **Step 4: Commit changes**

---

### Task 2: Refine Inset Table & Sidebar Selection Highlights

**Files:**
- Modify: `src/atbcmder/ui/delegates.py`
- Modify: `src/atbcmder/ui/tree_view.py`
- Test: `tests/test_stylish_table_view.py`

**Interfaces:**
- Consumes: `MacFileItemDelegate`, `DirTreeView`
- Produces: Active selection filled with `#007AFF` + white text; inactive panel selection filled with `rgba(0, 122, 255, 0.12)`.

- [ ] **Step 1: Write tests for delegate active & inactive selection colors**
- [ ] **Step 2: Ensure `MacFileItemDelegate` and `DirTreeView` use exact Aqua Blue tokens**
- [ ] **Step 3: Run pytest to verify `test_stylish_table_view.py` passes**
- [ ] **Step 4: Commit changes**

---

### Task 3: Interactive Widget Blue Accents (Segmented Control, Breadcrumb, Storage Meter)

**Files:**
- Modify: `src/atbcmder/ui/segmented_control.py`
- Modify: `src/atbcmder/ui/breadcrumb_bar.py`
- Modify: `src/atbcmder/ui/storage_meter.py`
- Test: `tests/test_segmented_control.py`, `tests/test_breadcrumb_bar.py`, `tests/test_storage_meter.py`

- [ ] **Step 1: Verify and test blue accent states in segmented control, breadcrumb links, and storage meter**
- [ ] **Step 2: Update styling rules in widgets where applicable**
- [ ] **Step 3: Run pytest across widget tests**
- [ ] **Step 4: Commit changes**

---

### Task 4: Media Players & Dialog Components (Sliders, Scrubbers, QuickView)

**Files:**
- Modify: `src/atbcmder/ui/audio_player_dialog.py`
- Modify: `src/atbcmder/ui/quick_view_panel.py`
- Test: Full test suite verification

- [ ] **Step 1: Verify audio player and quick view slider styles under `stylish` theme**
- [ ] **Step 2: Run full regression test suite across all themes**
- [ ] **Step 3: Commit changes**
