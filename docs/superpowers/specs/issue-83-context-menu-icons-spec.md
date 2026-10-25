# Specification: Issue #83 - 为文件面板右键上下文菜单各项统一配置操作图标

## Overview & User Need
在双面板文件管理器的文件列表与缩略图面板中，用户右键点击文件、文件夹或空白区域时弹出的上下文菜单中，除最底部的“在终端中打开此路径”配置了操作图标（`get_action_icon("cm_RunTerm")`）外，其余菜单项均为纯文本，视觉层级不统一且缺乏视觉锚点。
本规范旨在参考终端操作项的设计，为所有上下文菜单项（包括前景文件/目录菜单、背景空白处菜单、子菜单及独立回退菜单）统一配置规范、美观且自适应浅色/深色主题的操作图标。

---

## Architecture & Design Decisions

### 1. 图标映射策略 (`src/atbcmder/ui/utils.py`)
- `get_action_icon(command_id: str | None, icon_name: str | None = None, size: int = 16)`:
  - 优先级：Lucide SVG -> Qt theme fallback -> legacy PNG fallback -> internal command fallback.
  - 在 `_CMD_LUCIDE_MAP` 中扩充映射：
    - `"cm_cuttoclipboard": "edit-cut"`
    - `"cm_copytoclipboard": "edit-copy"`
    - `"cm_pastefromclipboard": "edit-paste"` (支持 legacy PNG / SVG)
    - `"cm_renameonly": "edit-rename"`
    - `"cm_editnew": "document-edit"`
    - `"cm_execute": "document-preview"` (或 `"document-open"`)
  - 在 `_LUCIDE_MAP` 中扩充映射：
    - `"edit-paste": "edit-copy"` 或对应剪贴板图标 / PNG
    - `"open-with": "preferences-system"`
    - `"view-sort": "view-list-details"` / `view-sort-ascending`
    - `"folder-open": "view-preview"` / `folder-sync`

### 2. 主窗口上下文菜单图标装载 (`MainWindow.show_context_menu`)
- **前景菜单 (File / Folder Selected)**:
  - `act_goto`: `get_action_icon(None, "go-jump")`
  - `act_open`: `get_action_icon("cm_Execute")` 或 `get_action_icon(None, "document-open")`
  - `open_with_menu`: `open_with_menu.setIcon(get_action_icon("cm_Options", "preferences-system"))`
    - `act_other`: `get_action_icon("cm_Options", "preferences-system")`
  - `act_pack`: `get_action_icon("cm_PackFiles")`
  - `act_extract`: `get_action_icon("cm_ExtractFiles")`
  - `act_move`: `get_action_icon("cm_Move")`
  - `act_copy`: `get_action_icon("cm_Copy")`
  - `act_rename`: `get_action_icon("cm_RenameOnly")`
  - `act_del`: `get_action_icon("cm_Delete")`
  - `act_mkdir`: `get_action_icon("cm_MakeDir")`
  - `act_newfile`: `get_action_icon("cm_EditNew")`
  - `act_cut_clip`: `get_action_icon("cm_CutToClipboard", "edit-cut")`
  - `act_copy_clip`: `get_action_icon("cm_CopyToClipboard", "edit-copy")`
  - `act_paste`: `get_action_icon("cm_PasteFromClipboard", "edit-paste")`
  - `act_props`: `get_action_icon("cm_FileProperties")`
  - `act_reveal`: `get_action_icon(None, "view-file")` (在访达中显示)
  - `act_analyze_disk`: `get_action_icon("cm_CalculateSpace")` (分析磁盘空间...)
  - `act_terminal`: 保留 `get_action_icon("cm_RunTerm")`

- **背景菜单 (Empty Space Selected)**:
  - `act_refresh`: `get_action_icon("cm_Refresh")`
  - `sort_menu`: `sort_menu.setIcon(get_action_icon(None, "view-sort-ascending"))`
    - `act_sort_name`, `act_sort_ext`, `act_sort_size`, `act_sort_date`, `act_sort_attr` 按需保留或设置图标
  - `act_mkdir_bg`: `get_action_icon("cm_MakeDir")`
  - `act_newfile_bg`: `get_action_icon("cm_EditNew")`
  - `act_paste`: `get_action_icon("cm_PasteFromClipboard", "edit-paste")`
  - `act_props`: `get_action_icon("cm_Properties")`
  - `act_analyze_bg`: `get_action_icon("cm_CalculateSpace")`
  - `act_terminal`: 保留 `get_action_icon("cm_RunTerm")`

### 3. 面板回退上下文菜单 (`FilePanel._create_context_menu`)
- 对 `act_open`, `act_mkdir`, `act_newfile`, `act_analyze`, `act_props`, `act_refresh` 同步调用 `get_action_icon` 设置图标。

---

## Implementation Task List

- [x] Task 1: 补充并验证 `src/atbcmder/ui/utils.py` 中的图标与命令映射
- [x] Task 2: 为 `MainWindow.show_context_menu` 前景菜单与子菜单统一设置图标
- [x] Task 3: 为 `MainWindow.show_context_menu` 背景菜单统一设置图标
- [x] Task 4: 为 `FilePanel._create_context_menu` 回退菜单统一设置图标
- [x] Task 5: 编写单元测试验证所有右键菜单 Action 的 `icon().isNull()` 为 False 并执行完整测试套件
