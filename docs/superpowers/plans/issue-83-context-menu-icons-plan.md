# Implementation Plan: Issue #83 - 为文件面板右键上下文菜单各项统一配置操作图标

## Context & Approach
- Issue: aitobox/ATBCmder#83
- Branch: `agent/issue-83-context-menu-icons`
- Core goal: 为右键上下文菜单的所有菜单项添加图标，参考已有的 `act_terminal = QAction(get_action_icon("cm_RunTerm"), tr("Open System Terminal Here"), menu)` 模式。

---

## Step-by-Step Implementation

### Step 1: 图标映射增强 (`src/atbcmder/ui/utils.py`)
- 在 `_CMD_LUCIDE_MAP` 中补充剪贴板和编辑命令的映射：
  - `"cm_cuttoclipboard": "edit-cut"`
  - `"cm_copytoclipboard": "edit-copy"`
  - `"cm_pastefromclipboard": "edit-paste"`
  - `"cm_renameonly": "edit-rename"`
  - `"cm_editnew": "document-edit"`
  - `"cm_execute": "document-preview"`
  - `"cm_calculatespace": "document-properties"`
- 在 `_LUCIDE_MAP` 中补充：
  - `"edit-paste": "edit-copy"`
  - `"view-file": "document-preview"`
  - `"view-sort-ascending": "view-list-details"`
  - `"view-sort-descending": "view-list-details"`

### Step 2: 主窗口前景右键菜单更新 (`src/atbcmder/ui/main_window.py`)
- 为 `show_context_menu` 中的前景菜单动作统一调用 `setIcon` 或在创建时传入图标：
  - `act_goto`: `get_action_icon(None, "go-jump")`
  - `act_open`: `get_action_icon("cm_Execute", "document-open")`
  - `open_with_menu`: `setIcon(get_action_icon(None, "preferences-system"))`
  - `act_other`: `get_action_icon(None, "preferences-system")`
  - `act_pack`: `get_action_icon("cm_PackFiles")`
  - `act_extract`: `get_action_icon("cm_ExtractFiles")`
  - `act_move`: `get_action_icon("cm_Move")`
  - `act_copy`: `get_action_icon("cm_Copy")`
  - `act_rename`: `get_action_icon("cm_RenameOnly")`
  - `act_del`: `get_action_icon("cm_Delete")`
  - `act_mkdir`: `get_action_icon("cm_MakeDir")`
  - `act_newfile`: `get_action_icon("cm_EditNew", "document-new")`
  - `act_cut_clip`: `get_action_icon("cm_CutToClipboard", "edit-cut")`
  - `act_copy_clip`: `get_action_icon("cm_CopyToClipboard", "edit-copy")`
  - `act_paste`: `get_action_icon("cm_PasteFromClipboard", "edit-paste")`
  - `act_props`: `get_action_icon("cm_FileProperties")`
  - `act_reveal`: `get_action_icon(None, "view-file")`
  - `act_analyze_disk`: `get_action_icon("cm_CalculateSpace")`

### Step 3: 主窗口背景右键菜单更新 (`src/atbcmder/ui/main_window.py`)
- 为 `show_context_menu` 中的背景菜单动作统一配置图标：
  - `act_refresh`: `get_action_icon("cm_Refresh")`
  - `sort_menu`: `setIcon(get_action_icon(None, "view-sort-ascending"))`
  - `act_mkdir_bg`: `get_action_icon("cm_MakeDir")`
  - `act_newfile_bg`: `get_action_icon("cm_EditNew", "document-new")`
  - `act_paste`: `get_action_icon("cm_PasteFromClipboard", "edit-paste")`
  - `act_props`: `get_action_icon("cm_Properties")`
  - `act_analyze_bg`: `get_action_icon("cm_CalculateSpace")`

### Step 4: 面板独立回退右键菜单更新 (`src/atbcmder/ui/file_panel.py`)
- 为 `FilePanel._create_context_menu` 的所有动作配置图标：
  - 前景: `act_open`, `act_mkdir`, `act_newfile`, `act_analyze`, `act_props`
  - 背景: `act_refresh`, `act_mkdir`, `act_newfile`, `act_analyze`

### Step 5: 单元测试与回归验证 (`tests/test_file_panel.py`)
- 新增单元测试：
  - `test_context_menu_actions_have_icons`:
    - 遍历前景菜单的所有有效 Action（非分隔符），断言每个 Action 的 `icon().isNull()` 均为 `False`。
    - 遍历背景菜单的所有有效 Action（非分隔符），断言每个 Action 的 `icon().isNull()` 均为 `False`。
    - 验证 `open_with_menu` 和 `sort_menu` 的子菜单图标非空。
    - 验证 `FilePanel._create_context_menu` 中的 Action 图标非空。
- 运行 pytest 验证无回归。
