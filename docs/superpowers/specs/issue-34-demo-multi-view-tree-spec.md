# Specification: Demo Script Multi-View Modes and Tree View Showcase

- **Issue**: [#34](https://github.com/aitobox/ATBCmder/issues/34)
- **Status**: Draft / Brainstorming
- **Date**: 2026-10-04

---

## 1. Objective & Requirements

Enhance `scripts/record_demo.py` (specifically Act 5) to comprehensively demonstrate ATBCmder's multi-view modes and dual-panel layout configurations:
1. **View Modes**:
   - Thumbnails View (`cm_ThumbnailsView`, shortcut `⌘⇧F1` / `Ctrl+Shift+F1`): Gallery preview in `images/`.
   - Brief View (`cm_BriefView`, shortcut `⌘F1` / `Ctrl+F1`): Compact multi-column view.
   - Flat (Branch) View (`cm_FlatView`, shortcut `⌘B` / `Ctrl+B`): Recursive unified subdirectory listing.
   - Detailed Columns View (`cm_ColumnsView`, shortcut `⌘F2` / `Ctrl+F2`): File attributes, size, and date columns.
2. **Tree View Modes**:
   - Single panel Tree View replace mode (`cm_TreeView`, shortcut `⌘⇧F8` / `Ctrl+Shift+F8`): Directory tree replace mode on active panel.
   - Dual-panel split Tree View (`cm_TreeViewBoth`): Simultaneous tree view split on both left and right panels.
   - Asymmetric combo layout: Left panel Tree View (`split`) + Right panel Thumbnails View (`thumbnail`), demonstrating hierarchical tree navigation side-by-side with rich visual media previews.
3. **Layout Splitting**:
   - Horizontal panel split (`cm_HorizontalPanels`) and return to vertical split.
4. **Clean State Restoration**:
   - At the conclusion of Act 5, restore both panels to standard vertical split, columns view (`set_view_mode("columns")`), disable flat view, and reset tree modes to `"none"`.

---

## 2. Architecture & Choreography Design (90% Confidence)

Act 5 choreography in `scripts/record_demo.py` will be structured into clear, sequential actions with bilingual HUD banners:

### 2.1 Choreography Sequence

| Step | Action Name | Duration (ms) | Target / Command | HUD Banner (EN / ZH) | Shortcut |
|---|---|---|---|---|---|
| 5.1 | Enter `images/` | 1200 | `navigate_to("images")` | Entering images/ Directory / 进入 images/ 目录 | - |
| 5.2 | Thumbnail View Step | 1200 | `show_tutorial_step("view_thumbnails")` | Switch to Thumbnails View / 切换为缩略图视图 | ⌘⇧F1 |
| 5.3 | Switch to Thumbnails View | 2600 | `cm_ThumbnailsView` | Gallery: Rich Image Thumbnails / 画廊：高画质图片缩略图网格 | ⌘⇧F1 |
| 5.4 | Switch to Brief View | 2000 | `cm_BriefView` | Brief View: Multi-Column Compact List / 简洁视图：多列紧凑文件名列表 | ⌘F1 |
| 5.5 | Flat View Step | 1200 | `show_tutorial_step("view_flat")` | Switch to Flat (Branch) View / 切换为平面分支视图 | ⌘B |
| 5.6 | Switch to Flat View | 2200 | `cm_FlatView` | Flat View: Unified Subdirectory Listing / 平面视图：递归汇总所有子文件夹 | ⌘B |
| 5.7 | Detailed Columns View Step | 1200 | `show_tutorial_step("view_columns")` | Switch to Detailed Columns View / 切换为详细列表视图 | ⌘F2 |
| 5.8 | Switch to Columns View | 1800 | `cm_ColumnsView` + `set_flat_view(False)` | Detailed View: Attributes, Size, Dates / 详细列表：完整文件属性、尺寸与日期 | ⌘F2 |
| 5.9 | Tree View Tutorial Step | 1400 | `show_tutorial_step("view_tree")` | Tree View: Hierarchical Directory Tree / 目录树视图：层级目录树快速导航 | ⌘⇧F8 |
| 5.10 | Single Panel Tree View | 2400 | `cm_TreeView` | Single Panel Tree View (Replace) / 单面板目录树模式 (层级展开) | ⌘⇧F8 |
| 5.11 | Dual-Panel Split Tree View | 2400 | `cm_TreeViewBoth` | Dual-Panel Tree View Split Mode / 双面板目录树分屏模式 | - |
| 5.12 | Asymmetric Combo Layout | 3000 | Left Tree (`split`) + Right Thumbnails in `images/` | Asymmetric Layout: Left Tree + Right Gallery / 组合布局：左侧目录树 + 右侧缩略图画廊 | - |
| 5.13 | Horizontal / Vertical Layout Step | 1200 | `show_tutorial_step("view_layout")` | Toggle Horizontal / Vertical Split / 切换水平/垂直面板分屏 | - |
| 5.14 | Split Horizontally | 2000 | `cm_HorizontalPanels` | Horizontal Panels Split Mode / 水平上下双面板布局 | - |
| 5.15 | Restore Layout & Normal View | 1500 | `cm_HorizontalPanels` + reset tree/view | Restored Normal View & Vertical Split / 恢复标准列表与垂直双面板 | - |

### 2.2 Restoration Logic
To guarantee clean panel state regardless of whether Act 5 runs standalone (`--act 5`) or as part of the full sequence:
```python
def _restore_normal():
    # Restore horizontal split to vertical if needed
    if getattr(window, "is_horizontal_split", lambda: False)():
        window.cmd_HorizontalFilePanels()
    # Reset both panels to columns and no tree
    for panel in [window.left_panel, window.right_panel]:
        tab = panel.current_tab()
        if tab:
            tab.set_tree_mode("none")
            tab.set_flat_view(False)
            tab.set_view_mode("columns")
    window.left_panel.current_model().navigate_to(left_path)
    window.right_panel.current_model().navigate_to(right_path)
```

---

## 3. Verification Plan

1. **Standalone Act Run**:
   ```bash
   PYTHONPATH=src conda run -n ATBCmder python scripts/record_demo.py --act 5 --no-countdown --speed 2.0 --auto-exit
   ```
   Confirm that all 15 actions execute in sequence without exceptions, layout distortions, or crashes.
2. **Automated Unit / Regression Tests**:
   - Create `tests/test_demo_view_modes.py` to verify:
     - Curriculum generation for Act 5 includes all view mode actions.
     - Sequential execution of Act 5 actions against offscreen `MainWindow`.
     - Layout and view modes cleanly restore to initial state upon completion.
3. **Full Test Suite**:
   - Run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_demo_view_modes.py`.
