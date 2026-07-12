# Task: Missing Menu Commands — Gap List for Future Development

## Overview

菜单栏重组 (task 22) 之后, 大量菜单项调用的 `cm_*` 命令仍为 stub (空实现) 或完全未实现。本文档整理所有缺失的菜单命令, 按功能域分类, 供后续分阶段开发。

## 命令状态说明

| 标记 | 含义 |
|------|------|
| ✅ 已实现 | 功能完整, 可正常使用 |
| 🟡 Stub | `cmd_*` 方法存在但 `pass` 或仅 `print`, 无实际功能 |
| 🔴 未实现 | 无 `cmd_*` 方法或方法完全缺失 |

## 优先级定义

| 优先级 | 含义 |
|----------|------|
| P0 | 核心文件管理功能, 用户高频使用 |
| P1 | 增强功能, 提升用户体验 |
| P2 | 辅助功能, 可延后实现 |

## 复杂度评估

| 复杂度 | 含义 |
|--------|------|
| Low | < 1 天, 逻辑简单 |
| Med | 1-3 天, 需新建对话框或中等逻辑 |
| High | > 3 天, 需深入系统集成 |

---

## 1. Files 菜单 — 缺失命令

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_SetFileProperties | Change &Attributes... | 🟡 Stub | P0 | Med | 需属性对话框 (权限/时间戳), 参见 `properties_dlg.py` 可复用部分 |
| cm_FileProperties | Show &File Properties | 🟡 Stub | P0 | Low | 调用已有 `cmd_Properties` 或 `properties_dlg.py` |
| cm_EditComment | Edit Co&mment... | 🔴 未实现 | P2 | Med | 文件注释编辑 (NTFS ADS / 自定义存储), 需设计存储方案 |
| cm_TestArchive | &Test Archive(s) | 🔴 未实现 | P1 | Med | 调用 archive_drivers 测试归档完整性, 需 UI 进度反馈 |

---

## 2. Mark 菜单 — 缺失命令

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_SaveSelection | Sa&ve Selection | 🟡 Stub | P1 | Low | 内存中保存当前选择集, 配合 Restore |
| cm_RestoreSelection | &Restore Selection | 🟡 Stub | P1 | Low | 恢复上次保存的选择集 |
| cm_SaveSelectionToFile | Save S&election to File... | 🟡 Stub | P2 | Low | 将选择文件名列表写入文本文件 (每行一个) |
| cm_LoadSelectionFromFile | &Load Selection from File... | 🟡 Stub | P2 | Low | 从文本文件读取文件名列表, 匹配并标记 |
| cm_LoadSelectionFromClip | Load Selection from Clip&board | 🟡 Stub | P2 | Low | 从剪贴板文本读取文件名列表, 匹配并标记 |
| cm_CopyFileDetailsToClip | Copy all shown &columns | 🟡 Stub | P1 | Med | 复制所有可见列 (名称/大小/日期/属性等) 到剪贴板, TAB 分隔 |

---

## 3. Commands 菜单 — 缺失命令

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_AddNewSearch | New search instance... | 🔴 未实现 | P1 | Low | 打开新的搜索对话框实例 (多实例搜索) |
| cm_ViewSearches | View current search instances | 🔴 未实现 | P2 | Med | 列出所有活动搜索实例, 可切换/关闭 |
| cm_DirHotList | Directory &Hotlist | 🟡 Stub | P0 | Med | 目录热列表弹出菜单, 快速跳转常用目录, 需配置存储 |
| cm_RunTerm | Run &Terminal | 🟡 Stub | P0 | Low | 在当前目录打开系统终端 (macOS: Terminal.app, Linux: xterm) |
| cm_DoAnyCmCommand | Execute &internal command... | 🔴 未实现 | P2 | Med | 命令输入对话框, 执行任意 cm_* 命令, 自动补全 |
| cm_OpenVirtualFileSystemList | Open &VFS List | 🔴 未实现 | P1 | High | VFS 列表面板, 显示已挂载的虚拟文件系统 |
| cm_OpenStash | Open Stash | 🔴 未实现 | P2 | Med | Stash 临时存放区面板 (跨目录收集文件) |
| cm_Exchange | Swap &Panels | 🟡 Stub | P0 | Low | 交换左右面板的路径 (左右互换) |
| cm_TargetEqualSource | Target &= Source | 🟡 Stub | P0 | Low | 将目标面板路径设为源面板路径 |
| cm_CountDirContent | Sho&w Occupied Space | 🟡 Stub | P1 | Low | 计算并显示所有目录的占用空间 (递归) |

---

## 4. Network 菜单 — 缺失命令

> 详见 task `01_network_vfs.md`

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_NetworkConnect | Network &Connect... | 🔴 未实现 | P0 | High | FTP/SFTP/Samba/WebDAV 连接对话框, 需 VFS 驱动 |
| cm_NetworkQuickConnect | Network &Quick Connect... | 🔴 未实现 | P1 | High | 快速连接 (直接输入 URI), 连接到最近或书签服务器 |
| cm_NetworkDisconnect | Network &Disconnect | 🔴 未实现 | P1 | Med | 断开当前网络 VFS 连接, 卸载虚拟文件系统 |

---

## 5. Tabs 菜单 — 缺失命令

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_RenameTab | &Rename Tab | 🟡 Stub | P1 | Low | 标签重命名对话框, 修改标签显示文本 |
| cm_OpenDirInNewTab | Open &Folder in a New Tab | 🟡 Stub | P0 | Low | 在新标签打开当前选中目录 |
| cm_CloseAllTabs | Close &All Tabs | 🟡 Stub | P1 | Low | 关闭面板中所有标签 (保留至少一个) |
| cm_CloseDuplicateTabs | Close Duplicate Tabs | 🟡 Stub | P2 | Low | 关闭指向相同路径的重复标签 |
| cm_SetTabOptionNormal | &Normal | 🟡 Stub | P1 | Low | 设置当前标签为普通模式 (可自由导航) |
| cm_SetTabOptionPathLocked | &Locked | 🟡 Stub | P1 | Low | 锁定标签路径, 阻止导航 |
| cm_SetTabOptionPathResets | Locked with &Directory Changes Allowed | 🟡 Stub | P2 | Low | 锁定但允许目录切换 (返回时回到锁定路径) |
| cm_SetTabOptionDirsInNewTab | Locked with Directories Opened in New &Tabs | 🟡 Stub | P2 | Low | 锁定, 子目录在新标签打开 |
| cm_SetAllTabsOptionNormal | Set all tabs to Normal | 🟡 Stub | P2 | Low | 设所有标签为普通模式 |
| cm_SetAllTabsOptionPathLocked | Set all tabs to Locked | 🟡 Stub | P2 | Low | 设所有标签为锁定 |
| cm_SetAllTabsOptionPathResets | All tabs Locked with Dir Changes Allowed | 🟡 Stub | P2 | Low | 设所有标签为锁定+允许切换 |
| cm_SetAllTabsOptionDirsInNewTab | All tabs Locked with Dir Opened in New Tabs | 🟡 Stub | P2 | Low | 设所有标签为锁定+新标签打开 |
| cm_SaveTabs | &Save Tabs to File | 🟡 Stub | P2 | Low | 保存所有标签路径到文件 |
| cm_LoadTabs | &Load Tabs from File | 🟡 Stub | P2 | Low | 从文件加载标签配置 |
| cm_SaveFavoriteTabs | Save current tabs to a New Favorite Tabs | 🔴 未实现 | P1 | Med | 保存收藏标签集 (命名), 需配置存储 |
| cm_LoadFavoriteTabs | Load tabs from Favorite Tabs | 🔴 未实现 | P1 | Med | 加载已保存的收藏标签集 |
| cm_ConfigFolderTabs | Configuration of folder tabs | 🟡 Stub | P2 | Med | 标签行为配置对话框 |
| cm_ConfigFavoriteTabs | Configuration of Favorite Tabs | 🟡 Stub | P2 | Med | 收藏标签管理对话框 (重命名/删除/排序) |

---

## 6. Favorites 菜单 — 缺失命令

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_SaveFavoriteTabs | Save current tabs to a New Favorite Tabs | 🔴 未实现 | P1 | Med | 同 Tabs 菜单中的命令 |
| cm_ResaveFavoriteTabs | Resave on the last Favorite Tabs loaded | 🔴 未实现 | P1 | Low | 覆盖更新上次加载的收藏标签集 |
| cm_ReloadFavoriteTabs | Reload the last Favorite Tabs loaded | 🔴 未实现 | P1 | Low | 重新加载上次使用的收藏标签集 |
| cm_ConfigFavoriteTabs | Configuration of Favorite Tabs | 🟡 Stub | P2 | Med | 收藏标签管理界面 |

---

## 7. Show 菜单 — 缺失命令

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_ColumnsView | Full | 🟡 Stub | P1 | Med | 完整列视图 (详细列), 与 BriefView 互斥; 需列模型支持 |
| cm_ThumbnailsView | Thumbnails | 🔴 未实现 | P2 | High | 缩略图视图模式, 需图像加载缓存, 详见 task `10_thumbnails.md` |
| cm_QuickView | &Quick View Panel | 🟡 Stub | P1 | Low | 快速查看面板 (对面板显示选中文件预览) |
| cm_TreeView | &Tree View Panel | 🔴 未实现 | P2 | High | 目录树面板, 详见 task `16_tree_view_mode.md` |
| cm_HorizontalFilePanels | &Horizontal Panels Mode | 🟡 Stub | P1 | Low | 切换左右/上下面板布局 |
| cm_OperationsViewer | Operations &Viewer | 🔴 未实现 | P2 | Med | 操作查看器, 显示后台文件操作队列/历史 |

---

## 8. Configuration 菜单 — 缺失命令

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_ConfigDirHotList | Configuration of Directory Hotlist | 🟡 Stub | P1 | Med | 目录热列表编辑器 (增删改常用目录) |
| cm_ConfigFavoriteTabs | Configuration of Favorite Tabs | 🟡 Stub | P2 | Med | 收藏标签管理 (同 Favorites 菜单) |
| cm_FileAssoc | Configuration of File &Associations | 🔴 未实现 | P1 | Med | 文件关联配置, 详见 task `11_file_associations.md` |
| cm_ConfigFolderTabs | Configuration of folder tabs | 🟡 Stub | P2 | Med | 标签行为配置对话框 |
| cm_ConfigArchivers | Configuration of Archivers | 🟡 Stub | P2 | Med | 归档器配置 (外部压缩程序路径/参数) |
| cm_ConfigSavePos | Save Position | 🟡 Stub | P2 | Low | 保存窗口位置/大小到配置 |
| cm_ConfigSaveSettings | Save Settings | 🟡 Stub | P2 | Low | 保存所有设置到 doublecmd.xml |

---

## 9. Help 菜单 — 缺失命令

| Command | Caption | 状态 | 优先级 | 复杂度 | 说明 |
|---------|---------|------|--------|--------|------|
| cm_HelpIndex | &Contents | 🔴 未实现 | P2 | Med | 帮助内容索引, 详见 task `20_help_system.md` |
| cm_Keyboard | &Keyboard | 🔴 未实现 | P2 | Low | 快捷键参考列表对话框 |
| cm_VisitHomePage | &Visit Double Commander Website | 🔴 未实现 | P2 | Low | 在浏览器打开官方网站 URL |

---

## 统计汇总

| 状态 | 数量 |
|------|------|
| ✅ 已实现 | ~45 |
| 🟡 Stub (需补全) | ~38 |
| 🔴 未实现 (需新建) | ~22 |
| **总计** | **~105** |

## 按优先级排序

### P0 — 核心功能 (需优先实现)

| Command | 菜单 | 复杂度 | 依赖 |
|---------|------|--------|------|
| cm_DirHotList | Commands | Med | 配置存储 |
| cm_RunTerm | Commands | Low | 无 |
| cm_Exchange | Commands | Low | 无 |
| cm_TargetEqualSource | Commands | Low | 无 |
| cm_FileProperties | Files | Low | 已有 `properties_dlg.py` |
| cm_SetFileProperties | Files | Med | 已有 `properties_dlg.py` |
| cm_OpenDirInNewTab | Tabs | Low | 无 |
| cm_NetworkConnect | Network | High | VFS 驱动 (task 01) |

### P1 — 增强功能

| Command | 菜单 | 复杂度 | 依赖 |
|---------|------|--------|------|
| cm_TestArchive | Files | Med | `archive_drivers.py` |
| cm_AddNewSearch | Commands | Low | 已有 `search_dlg.py` |
| cm_CountDirContent | Commands | Low | 无 |
| cm_OpenVFSList | Commands | High | VFS 系统 |
| cm_RenameTab | Tabs | Low | 无 |
| cm_CloseAllTabs | Tabs | Low | 无 |
| cm_SetTabOption* (4 项) | Tabs | Low | 无 (4 个命令) |
| cm_SaveFavoriteTabs | Tabs/Favorites | Med | 配置存储 |
| cm_LoadFavoriteTabs | Tabs/Favorites | Med | 配置存储 |
| cm_ResaveFavoriteTabs | Favorites | Low | 配置存储 |
| cm_ReloadFavoriteTabs | Favorites | Low | 配置存储 |
| cm_ColumnsView | Show | Med | 列模型 |
| cm_QuickView | Show | Low | 无 |
| cm_HorizontalFilePanels | Show | Low | 无 |
| cm_ConfigDirHotList | Configuration | Med | 配置存储 |
| cm_FileAssoc | Configuration | Med | 详见 task 11 |
| cm_SaveSelection / RestoreSelection | Mark | Low | 无 (2 项) |
| cm_CopyFileDetailsToClip | Mark | Med | 无 |
| cm_NetworkQuickConnect | Network | High | VFS 驱动 |
| cm_NetworkDisconnect | Network | Med | VFS 驱动 |

## 实现建议

### 阶段一: 快速补全 Low 复杂度 P0/P1 (~20 项)
这些命令逻辑简单, 可批量实现:
- `cm_RunTerm` — 用 `subprocess` 在当前目录启动终端
- `cm_Exchange` — 交换两个面板的路径
- `cm_TargetEqualSource` — 设置目标面板路径
- `cm_OpenDirInNewTab` — 在新标签打开目录
- `cm_RenameTab` / `cm_CloseAllTabs` — 标签操作
- `cm_SetTabOption*` (8 项) — 标签锁定模式切换
- `cm_HorizontalFilePanels` — 面板布局切换
- `cm_QuickView` — 快速查看面板
- `cm_SaveSelection` / `cm_RestoreSelection` — 内存选择集
- `cm_ConfigSavePos` / `cm_ConfigSaveSettings` — 保存配置
- `cm_VisitHomePage` / `cm_Keyboard` — 帮助相关

### 阶段二: 中等复杂度 P0/P1 (~12 项)
- `cm_DirHotList` — 目录热列表 (需配置存储 + 弹出菜单)
- `cm_SetFileProperties` — 属性编辑对话框
- `cm_FileProperties` — 文件属性显示
- `cm_TestArchive` — 归档测试
- `cm_CountDirContent` — 递归空间计算
- `cm_ColumnsView` — 完整列视图模式
- `cm_SaveFavoriteTabs` / `cm_LoadFavoriteTabs` — 收藏标签系统
- `cm_ConfigDirHotList` — 热列表编辑器
- `cm_FileAssoc` — 文件关联 (详见 task 11)
- `cm_CopyFileDetailsToClip` — 复制完整列

### 阶段三: 高复杂度 / 依赖外部系统 (~8 项)
- `cm_NetworkConnect` / `cm_NetworkQuickConnect` / `cm_NetworkDisconnect` — 网络文件系统 (详见 task 01)
- `cm_OpenVFSList` — VFS 列表
- `cm_ThumbnailsView` — 缩略图 (详见 task 10)
- `cm_TreeView` — 目录树 (详见 task 16)
- `cm_OperationsViewer` — 操作查看器
- `cm_DoAnyCmCommand` — 命令执行对话框

## Dependencies

- 网络命令依赖 VFS 驱动 → task `01_network_vfs.md`
- 文件关联依赖系统注册 → task `11_file_associations.md`
- 缩略图依赖图像加载库 → task `10_thumbnails.md`
- 目录树依赖树模型 → task `16_tree_view_mode.md`
- 帮助系统依赖文档 → task `20_help_system.md`

## Files Affected

| File | Change |
|------|--------|
| `src/atbcmder/ui/main_window.py` | 补全 `cmd_*` stub 方法实现 |
| `src/atbcmder/core/commands/*.py` | 补全 stub command 注册 |
| `src/atbcmder/ui/file_panel.py` | 标签操作支持 (锁定模式等) |
| `src/atbcmder/core/config.py` | 新增配置项 (热列表/收藏标签/Stash等) |
| 新增 `src/atbcmder/ui/dir_hotlist.py` | 目录热列表弹出菜单 |
| 新增 `src/atbcmder/ui/cmd_line_dialog.py` | 命令行对话框 (可选) |
| 新增 `src/atbcmder/ui/operations_viewer.py` | 操作查看器 (可选) |