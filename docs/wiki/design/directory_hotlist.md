<!-- Source: docs/superpowers/specs/2026-07-12-directory-hotlist-crud-design.md -->

# Directory Hotlist CRUD — Design Spec

Date: 2026-07-12
Author: AI-assisted (Google Antigravity / Claude Sonnet 4.6)

## Background

当前 ATBCmder Python Port 已有简单的 Directory Hotlist（书签）弹出菜单功能，但：

- 数据以纯路径字符串数组 (`cfg.get("bookmarks", [])`) 存储，无 FriendlyName
- Preferences 的 "Directory Hotlist" 页面只有选项配置，无增删改查功能
- Popup 菜单用 `QMenu` 实现，不支持模糊搜索

本设计为这三块补充完整功能，参考原版 ATBCmder 的实现风格。

## Goals

1. 在 Preferences → Directory Hotlist 页新增 CRUD 管理界面（增删改排序）
2. 每条书签有 `name`（FriendlyName 昵称）和 `path` 两个字段
3. Popup 改为自定义 Widget（支持顶部搜索框实时过滤）
4. Popup 最后一行固定"管理书签"入口，跳转到 Preferences 对应页
5. 数据格式升级，废弃旧的纯路径字符串列表

## Non-Goals

- Target 面板（原版有 Target 字段，本次不实现）
- Import / Export / Backup 功能
- 树形结构（本次只做平铺列表）
- Stash 面板

## Data Model

新格式：
```python
"hotlist": {
    "items": [
        {"name": "下载", "path": "/Users/brainzhang/Downloads"},
    ],
    "add_target": False,
    ...
}
```

迁移策略：直接重置，移除旧的 root-level `bookmarks` 字段。

## Components

### A - Data Layer (core/config.py)
- hotlist.items 改为 List[dict]，含 name 和 path
- 移除 root-level "bookmarks": [] 默认值

### B - HotlistPopup (ui/hotlist_popup.py — NEW)
- QFrame with Qt.Popup flag
- 顶部搜索框，实时过滤（匹配 name + path）
- 中间 QListWidget
- 底部固定：添加当前目录 + 管理书签入口
- 键盘支持：↑↓选择, Enter导航, Esc关闭

### C - Preferences Page (ui/options/page_hotlist.py — REWRITE)
- 左侧 QListWidget（拖拽排序）
- 右侧 Add / Delete / Move Up / Move Down 按钮
- 底部内嵌编辑：Name + Path 字段（含 Browse 按钮）
- 保留原有 checkbox 选项组

### D - FilePanel (ui/file_panel.py — UPDATE)
- _show_bookmarks_menu() 改用 HotlistPopup
- 数据源改为 hotlist.items

## Files Affected

| File | Change |
|------|--------|
| core/config.py | 更新 hotlist defaults |
| ui/hotlist_popup.py | NEW |
| ui/options/page_hotlist.py | REWRITE |
| ui/file_panel.py | UPDATE |
| tests/test_hotlist.py | NEW |


---

