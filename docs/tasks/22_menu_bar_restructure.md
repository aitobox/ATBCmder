# Task: Menu Bar Restructure — Align with Original Double Commander

## Overview

当前 Python 端菜单栏仅有 5 个顶级菜单 (File, Mark, Commands, View, Help)，且存在菜单项错位、菜单缺失等问题。本任务将菜单栏重组为原始 Double Commander 的 **9 个顶级菜单**，确保一级菜单与二级菜单的顺序、命令、快捷键与原项目保持一致。

## Status

- **优先级**: High
- **完成状态**: 🔴 Not Started
- **关联文件**: `src/atbcmder/ui/main_window.py` `_init_menu()` (lines 286-548)

## 原始项目 vs 当前项目对比

| 原始菜单 | 当前对应 | Gap |
|----------|----------|-----|
| **&Files** | **File** | 缺失: EditComment, CompareContents, MultiRename, TestArchive, ChecksumCalc, ChecksumVerify, SetFileProperties, FileProperties。多余: View(F3), Edit(F4), Copy(F5), Move(F6), Rename(F2) 等 (这些应通过工具栏/快捷键访问, 不在 Files 菜单) |
| **&Mark** | **Mark** | ✅ 基本完整, 顺序需调整 |
| **&Commands** | **Commands** | 缺失: AddNewSearch, ViewSearches, DirHotList, RunTerm, DoAnyCmCommand, FlatView, OpenVFSList, OpenStash, Exchange, TargetEqualSource, CountDirContent。错位: MultiRename, Checksum, Properties 应移至其他菜单 |
| **&Network** | ❌ **完全缺失** | 需新建菜单 |
| **&Tabs** | ❌ **完全缺失** | 需新建菜单 |
| **F&avorites** | ❌ **完全缺失** | 需新建菜单 |
| **&Show** | **View** (部分) | 缺失: ColumnsView, ThumbnailsView, QuickView, TreeView, Sort 选项, ReverseOrder, HorizontalFilePanels, OperationsViewer。错位: Preferences 应在 Configuration |
| **C&onfiguration** | ❌ **完全缺失** | 需新建菜单 |
| **&Help** | **Help** | 缺失: HelpIndex, Keyboard, VisitHomePage |

## 目标菜单结构 (9 菜单)

### 1. &Files

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 创建符号链接 | Create Symbolic &Link... | cm_SymLink | | ✅ 已实现 |
| 创建硬链接 | Create &Hard Link... | cm_HardLink | | ✅ 已实现 |
| 创建目录 | Create &Directory | cm_MakeDir | F7 | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 修改属性 | Change &Attributes... | cm_SetFileProperties | | 🟡 Stub |
| 文件属性 | Show &File Properties | cm_FileProperties | | 🟡 Stub |
| 编辑注释 | Edit Co&mment... | cm_EditComment | | 🔴 未实现 |
| 计算占用空间 | Calculate &Occupied Space | cm_CalculateSpace | | ✅ 已实现 |
| 按内容比较 | Compare by &Contents | cm_CompareContents | Shift+F3 | ✅ 已实现 |
| 多重命名 | Multi-&Rename Tool | cm_MultiRename | Ctrl+M | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 打包文件 | &Pack Files... | cm_PackFiles | Alt+F5 | ✅ 已实现 |
| 解包文件 | &Extract Files... | cm_ExtractFiles | | ✅ 已实现 |
| 测试归档 | &Test Archive(s) | cm_TestArchive | | 🔴 未实现 |
| 分割文件 | Spl&it File... | cm_FileSpliter | | ✅ 已实现 |
| 合并文件 | Com&bine Files... | cm_FileLinker | | ✅ 已实现 |
| 计算校验和 | Calculate Check&sum... | cm_CheckSumCalc | | ✅ 已实现 |
| 验证校验和 | &Verify Checksum... | cm_CheckSumVerify | | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 擦除 | Wipe | cm_Wipe | Alt+Delete | ✅ 已实现 |
| 删除 | Delete | cm_Delete | F8 | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 退出 | E&xit | cm_Exit | Ctrl+Q | ✅ 已实现 |

### 2. &Mark

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 选择组... | Select a &Group... | cm_MarkPlus | Num+ | ✅ 已实现 |
| 取消选择组... | Unselect a Gro&up... | cm_MarkMinus | Num- | ✅ 已实现 |
| 全选 | &Select All | cm_MarkMarkAll | Ctrl+A | ✅ 已实现 |
| 全不选 | &Unselect All | cm_MarkUnmarkAll | Ctrl+D | ✅ 已实现 |
| 反选 | &Invert Selection | cm_MarkInvert | Ctrl+I | ✅ 已实现 |
| 选同扩展名 | Select All with Same E&xtension | cm_MarkCurrentExtension | Alt+Num+ | ✅ 已实现 |
| 反选同扩展名 | Unselect All with Same Ex&tension | cm_UnmarkCurrentExtension | Alt+Num- | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 保存选择 | Sa&ve Selection | cm_SaveSelection | | 🟡 Stub |
| 恢复选择 | &Restore Selection | cm_RestoreSelection | | 🟡 Stub |
| 选择保存到文件 | Save S&election to File... | cm_SaveSelectionToFile | | 🟡 Stub |
| 从文件加载选择 | &Load Selection from File... | cm_LoadSelectionFromFile | | 🟡 Stub |
| 从剪贴板加载选择 | Load Selection from Clip&board | cm_LoadSelectionFromClip | | 🟡 Stub |
| ─ | ─ | ─ | ─ | ─ |
| 复制文件名到剪贴板 | Copy &Filename(s) to Clipboard | cm_CopyNamesToClip | | ✅ 已实现 |
| 复制完整路径到剪贴板 | Copy Filename(s) with Full &Path | cm_CopyFullNamesToClip | | ✅ 已实现 |
| 复制所有列 | Copy all shown &columns | cm_CopyFileDetailsToClip | | 🟡 Stub |
| ─ | ─ | ─ | ─ | ─ |
| 比较目录 | Compare Directories | cm_CompareDirectories | | ✅ 已实现 |

### 3. &Commands

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 搜索 | &Search... | cm_Search | Alt+F7 | ✅ 已实现 |
| 新搜索实例 | New search instance... | cm_AddNewSearch | | 🔴 未实现 |
| 查看搜索实例 | View current search instances | cm_ViewSearches | | 🔴 未实现 |
| 目录热列表 | Directory &Hotlist | cm_DirHotList | Ctrl+D | 🟡 Stub |
| 同步目录 | Syn&chronize dirs... | cm_SyncDirs | | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 运行终端 | Run &Terminal | cm_RunTerm | | 🟡 Stub |
| 执行内部命令 | Execute &internal command... | cm_DoAnyCmCommand | | 🔴 未实现 |
| ─ | ─ | ─ | ─ | ─ |
| 扁平视图 | &Flat view | cm_FlatView | | ✅ 已实现 (可勾选) |
| 打开VFS列表 | Open &VFS List | cm_OpenVirtualFileSystemList | | 🔴 未实现 |
| 交换面板 | Swap &Panels | cm_Exchange | | 🟡 Stub |
| 目标=源 | Target &= Source | cm_TargetEqualSource | Ctrl+Left/Right | 🟡 Stub |
| ─ | ─ | ─ | ─ | ─ |
| 显示占用空间 | Sho&w Occupied Space | cm_CountDirContent | | 🟡 Stub |

### 4. &Network

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 网络连接 | Network &Connect... | cm_NetworkConnect | | 🔴 未实现 (见 task 01) |
| 快速连接 | Network &Quick Connect... | cm_NetworkQuickConnect | | 🔴 未实现 (隐藏项) |
| 断开网络 | Network &Disconnect | cm_NetworkDisconnect | | 🔴 未实现 (禁用) |

### 5. &Tabs

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 新建标签 | &New Tab | cm_NewTab | Ctrl+T | ✅ 已实现 |
| 重命名标签 | &Rename Tab | cm_RenameTab | | 🟡 Stub |
| 新标签打开目录 | Open &Folder in a New Tab | cm_OpenDirInNewTab | | 🟡 Stub |
| ─ | ─ | ─ | ─ | ─ |
| 关闭标签 | &Close Tab | cm_CloseTab | Ctrl+W | ✅ 已实现 |
| 关闭所有标签 | Close &All Tabs | cm_CloseAllTabs | | 🟡 Stub |
| 关闭重复标签 | Close Duplicate Tabs | cm_CloseDuplicateTabs | | 🟡 Stub |
| ─ | ─ | ─ | ─ | ─ |
| 标签选项 ► (子菜单) | Tab &Options | | | |
| └─ 普通 | &Normal | cm_SetTabOptionNormal | | 🟡 Stub |
| └─ 锁定 | &Locked | cm_SetTabOptionPathLocked | | 🟡 Stub |
| └─ 锁定允许目录切换 | Locked with &Directory Changes Allowed | cm_SetTabOptionPathResets | | 🟡 Stub |
| └─ 锁定新标签打开目录 | Locked with Directories Opened in New &Tabs | cm_SetTabOptionDirsInNewTab | | 🟡 Stub |
| └─ ─ | ─ | ─ | ─ | ─ |
| └─ 所有标签普通 | Set all tabs to Normal | cm_SetAllTabsOptionNormal | | 🟡 Stub |
| └─ 所有标签锁定 | Set all tabs to Locked | cm_SetAllTabsOptionPathLocked | | 🟡 Stub |
| └─ 所有标签锁定允许切换 | All tabs Locked with Dir Changes Allowed | cm_SetAllTabsOptionPathResets | | 🟡 Stub |
| └─ 所有标签锁定新标签打开 | All tabs Locked with Dir Opened in New Tabs | cm_SetAllTabsOptionDirsInNewTab | | 🟡 Stub |
| ─ | ─ | ─ | ─ | ─ |
| 下一标签 | Switch to Nex&t Tab | cm_NextTab | Ctrl+Tab | ✅ 已实现 |
| 上一标签 | Switch to &Previous Tab | cm_PrevTab | Ctrl+Shift+Tab | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 保存标签到文件 | &Save Tabs to File | cm_SaveTabs | | 🟡 Stub |
| 从文件加载标签 | &Load Tabs from File | cm_LoadTabs | | 🟡 Stub |
| 保存到收藏标签 | Save current tabs to a New Favorite Tabs | cm_SaveFavoriteTabs | | 🔴 未实现 |
| 加载收藏标签 | Load tabs from Favorite Tabs | cm_LoadFavoriteTabs | | 🔴 未实现 |
| ─ | ─ | ─ | ─ | ─ |
| 标签配置 | Configuration of folder tabs | cm_ConfigFolderTabs | | 🟡 Stub |
| 收藏标签配置 | Configuration of Favorite Tabs | cm_ConfigFavoriteTabs | | 🟡 Stub |

### 6. F&avorites

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 保存当前标签为收藏 | Save current tabs to a New Favorite Tabs | cm_SaveFavoriteTabs | | 🔴 未实现 |
| 重新保存收藏标签 | Resave on the last Favorite Tabs loaded | cm_ResaveFavoriteTabs | | 🔴 未实现 |
| 重新加载收藏标签 | Reload the last Favorite Tabs loaded | cm_ReloadFavoriteTabs | | 🔴 未实现 |
| 收藏标签配置 | Configuration of Favorite Tabs | cm_ConfigFavoriteTabs | | 🟡 Stub |

### 7. &Show

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 简要视图 | Brief view | cm_BriefView | | ✅ 已实现 (可勾选) |
| 完整视图 | Full | cm_ColumnsView | | 🟡 Stub (可勾选) |
| 缩略图视图 | Thumbnails | cm_ThumbnailsView | | 🔴 未实现 (见 task 10) |
| ─ | ─ | ─ | ─ | ─ |
| 快速查看面板 | &Quick View Panel | cm_QuickView | | 🟡 Stub |
| 树视图面板 | &Tree View Panel | cm_TreeView | | 🔴 未实现 (见 task 16) |
| ─ | ─ | ─ | ─ | ─ |
| 按名称排序 | Sort by &Name | cm_SortByName | | ✅ 已实现 (可勾选) |
| 按扩展名排序 | Sort by &Extension | cm_SortByExt | | ✅ 已实现 (可勾选) |
| 按大小排序 | Sort by &Size | cm_SortBySize | | ✅ 已实现 (可勾选) |
| 按日期排序 | Sort by &Date | cm_SortByDate | | ✅ 已实现 (可勾选) |
| 按属性排序 | Sort by &Attributes | cm_SortByAttr | | ✅ 已实现 (可勾选) |
| ─ | ─ | ─ | ─ | ─ |
| 反向排序 | Re&verse Order | cm_ReverseOrder | | ✅ 已实现 (可勾选) |
| 刷新 | &Refresh | cm_Refresh | Ctrl+R | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 显示隐藏/系统文件 | Show &Hidden/System Files | cm_ShowSysFiles | | ✅ 已实现 (可勾选) |
| ─ | ─ | ─ | ─ | ─ |
| 水平面板模式 | &Horizontal Panels Mode | cm_HorizontalFilePanels | | 🟡 Stub |
| ─ | ─ | ─ | ─ | ─ |
| 操作查看器 | Operations &Viewer | cm_OperationsViewer | | 🔴 未实现 |

### 8. C&onfiguration

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 选项 | &Options... | cm_Options | Cmd+, | ✅ 已实现 |
| ─ | ─ | ─ | ─ | ─ |
| 目录热列表配置 | Configuration of Directory Hotlist | cm_ConfigDirHotList | | 🟡 Stub |
| 收藏标签配置 | Configuration of Favorite Tabs | cm_ConfigFavoriteTabs | | 🟡 Stub |
| 文件关联配置 | Configuration of File &Associations | cm_FileAssoc | | 🔴 未实现 (见 task 11) |
| 标签配置 | Configuration of folder tabs | cm_ConfigFolderTabs | | 🟡 Stub |
| 归档器配置 | Configuration of Archivers | cm_ConfigArchivers | | 🟡 Stub |
| ─ | ─ | ─ | ─ | ─ |
| 保存位置 | Save Position | cm_ConfigSavePos | | 🟡 Stub |
| 保存设置 | Save Settings | cm_ConfigSaveSettings | | 🟡 Stub |

### 9. &Help

| 菜单项 | Caption | Command | Shortcut | 说明 |
|--------|---------|---------|----------|------|
| 内容 | &Contents | cm_HelpIndex | | 🔴 未实现 (见 task 20) |
| 键盘 | &Keyboard | cm_Keyboard | | 🔴 未实现 |
| 访问官网 | &Visit Double Commander Website | cm_VisitHomePage | | 🔴 未实现 |
| ─ | ─ | ─ | ─ | ─ |
| 关于 | &About | cm_About | | ✅ 已实现 |

## Implementation Plan

### Phase 1: 重写 `_init_menu()` 方法 (本次实现)
- 将 `src/atbcmder/ui/main_window.py` 的 `_init_menu()` 完全重写为 9 菜单结构
- 所有动作仍连接到现有 `self.cmd_*` 方法 (即可用的功能立即生效, stub 的调用空方法)
- 保持快捷键绑定不变
- macOS Spotlight Search 作为 Commands 菜单中的平台条件项保留

### Phase 2: 补全 stub 命令 (后续任务, 见 task 23)
- 详见 `docs/tasks/23_missing_menu_commands.md`

## Dependencies

- 无外部依赖, 纯 UI 重组
- 所有 `cmd_*` 方法已存在于 `MainWindow` 类中

## Files Affected

| File | Change |
|------|--------|
| `src/atbcmder/ui/main_window.py` | 重写 `_init_menu()` (lines 286-548) |