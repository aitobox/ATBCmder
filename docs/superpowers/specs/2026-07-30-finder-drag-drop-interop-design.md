# Finder Drag-Drop & Clipboard Interop Design

## Overview

为 ATBCmder 实现与 macOS Finder 及其他 App 的完整拖放/剪贴板互操作支持，包括：

1. **双向剪贴板互通**：ATBCmder 与 Finder 之间通过 `Cmd+C/X/V` 互相复制、剪切、粘贴文件
2. **拖放增强**：从 ATBCmder 拖文件到 Finder、其他 App、Dock 图标，带文件图标预览
3. **Spring-loaded 文件夹**：拖拽悬停目录自动展开导航
4. **macOS Services 菜单**：注册 ATBCmder 为系统 Service handler
5. **剪切状态视觉反馈**：被剪切的文件在面板中半透明显示

快捷键同时支持 macOS 风格（`Cmd+*`）和 ATBCmder 传统风格（`Ctrl+*`）双绑定。

---

## Architecture

整体分为 4 层：

```
┌─────────────────────────────────────────────────────┐
│                  UI Layer                           │
│  file_panel.py (drag/drop/spring-loaded/cut visual) │
│  main_window.py (hotkeys, context menu)             │
└────────────────────┬────────────────────────────────┘
                     │
┌────────────────────▼────────────────────────────────┐
│             Core Service Layer                      │
│  core/clipboard_service.py  ← NEW                   │
└────────────────────┬────────────────────────────────┘
                     │
┌────────────────────▼────────────────────────────────┐
│          Platform Abstraction Layer                 │
│  platform/finder_bridge.py  ← NEW (接口)            │
│  platform/macos_finder.py   ← NEW (macOS 实现)      │
│  platform/stub_finder.py    ← NEW (其他平台 fallback)│
└─────────────────────────────────────────────────────┘
```

**设计原则：**
- `main_window.py` 只调用 `ClipboardService`，不直接操作 NSPasteboard
- `ClipboardService` 通过 `FinderBridge` 接口委托平台实现
- `file_panel.py` 的拖放增强为纯 Qt 实现，不依赖 macOS 特定 API
- macOS 专属代码严格限制在 `platform/` 目录内

---

## Components

### 1. `platform/finder_bridge.py` — 接口定义

```python
class FinderBridge(Protocol):
    def read_clipboard_files(self) -> list[tuple[str, bool]]:
        """返回 [(path, is_cut), ...] — is_cut=True 表示来自剪切操作"""

    def write_clipboard_files(self, paths: list[str], cut: bool = False) -> None:
        """写入文件 URL 到系统剪贴板，cut=True 时附加 macOS 剪切标记"""

    def get_file_icon_pixmap(self, path: str, size: int = 32) -> "QPixmap | None":
        """获取文件的系统图标，用于拖拽预览"""

    def register_services(self, app: "QApplication") -> None:
        """注册 macOS Services 菜单（非 macOS 平台为空操作）"""
```

### 2. `platform/macos_finder.py` — macOS 实现

- 使用 PyObjC（`AppKit`）读写 `NSPasteboard`
- 剪贴板写入：`public.file-url`（文件 URL 列表）+ `org.nspasteboard.CutBuffer`（剪切标记）
- 剪贴板读取：检测 `public.file-url` 是否存在，检测 `org.nspasteboard.CutBuffer` 判断 cut/copy
- 文件图标：使用 `NSWorkspace.sharedWorkspace().iconForFile_()` 获取系统图标，转为 `QPixmap`
- Services 注册：通过 PyObjC 实现 `NSServicesMenuRequestHandling` 协议

### 3. `platform/stub_finder.py` — 其他平台 Fallback

- `read_clipboard_files`：读取 Qt `QApplication.clipboard().mimeData().urls()`，`is_cut` 恒为 `False`
- `write_clipboard_files`：通过 Qt `QMimeData.setUrls()` 写入
- `get_file_icon_pixmap`：返回 `None`（使用默认图标）
- `register_services`：空操作

### 4. `core/clipboard_service.py` — 剪贴板状态机

**状态：**

```
IDLE → COPY_PENDING（copy 调用后）
     → CUT_PENDING（cut 调用后）
     → IDLE（paste 完成，或系统剪贴板被其他 App 覆盖后）
```

**接口：**

```python
class ClipboardService(QObject):
    clipboard_changed = Signal()  # 通知 FilePanel 刷新（用于灰化/恢复）

    def copy(self, paths: list[str]) -> None: ...
    def cut(self, paths: list[str]) -> None: ...
    def paste(self, dest_dir: str) -> None: ...       # 自动识别 copy/cut
    def paste_as_move(self, dest_dir: str) -> None:   # 强制移动（Cmd+Option+V）
    def get_cut_paths(self) -> frozenset[str]: ...    # 供 delegate 灰化查询
    def clear(self) -> None: ...                       # 粘贴后/剪贴板被覆盖后清除状态
```

**剪贴板监听：** 连接 `QApplication.clipboard().dataChanged` 信号，当系统剪贴板被其他 App
改变时自动清除 ATBCmder 内部的 cut 状态。

---

## UI Changes

### `file_panel.py` — 拖放增强

#### `startDrag()` 改造

- **单选**：取系统文件图标（32×32）+ 文件名，合成拖拽 Pixmap
- **多选**：前两个文件图标堆叠，右下角数量角标（如 "3"）
- 调用 `drag.setPixmap()` 和 `drag.setHotSpot()`
- `supportedActions` 包含 `CopyAction | MoveAction | LinkAction`

#### `dropEvent()` 改造

- 优先读 `event.dropAction()`（Qt 已从 macOS drop operation 映射）
- Option 键按下（`Alt modifier`）→ `MoveAction`（macOS 约定）
- 跨 App 拖入默认 → `CopyAction`
- 同一 App 内两个面板互拖 → 默认 `MoveAction`（双面板约定）

#### Spring-loaded 文件夹

在 `dragMoveEvent()` 中：
- 检测鼠标悬停的 row 是否是目录
- 启动 800ms 单次 `QTimer`（`_spring_timer`）
- 超时且鼠标未移离 → 调用 `navigate_to(folder_path)`
- 鼠标离开或拖拽结束 → 取消计时器

### `file_panel.py` — 剪切视觉反馈

在 `FileTableView` 的 item delegate（或 `paint()` override）中：
- 查询 `ClipboardService.get_cut_paths()`
- 若当前行的文件路径在 cut 集合中，绘制时设置 `painter.setOpacity(0.4)`
- `clipboard_changed` 信号触发后调用 `viewport().update()` 刷新

### `main_window.py` — 快捷键绑定

| 快捷键 | 命令 | 说明 |
|--------|------|------|
| `Cmd+C` / `Ctrl+C` | `cm_CopyToClipboard` | 写 file URL 格式到系统剪贴板 |
| `Cmd+X` / `Ctrl+X` | `cm_CutToClipboard` | 写 file URL + cut marker，面板灰化 |
| `Cmd+V` / `Ctrl+V` | `cm_PasteFromClipboard` | 自动识别 copy/cut，执行复制或移动 |
| `Cmd+Option+V` | `cm_PasteAsMove` | 强制移动粘贴（Finder 习惯） |

`cmd_CopyToClipboard`、`cmd_CutToClipboard`、`cmd_PasteFromClipboard` 均重写，委托给
`ClipboardService`。

### `main.py` — Services 注册

启动时调用 `FinderBridge.register_services(app)`，在 macOS 上注册一个 Service handler：
- 接收其他 App 发来的文件 URL
- 在 ATBCmder 当前活跃面板中导航到该路径

---

## New Files

| 文件 | 说明 |
|------|------|
| `src/atbcmder/platform/finder_bridge.py` | Protocol 接口定义 |
| `src/atbcmder/platform/macos_finder.py` | macOS PyObjC 实现 |
| `src/atbcmder/platform/stub_finder.py` | 其他平台 fallback |
| `src/atbcmder/core/clipboard_service.py` | 跨平台剪贴板状态机 |
| `tests/test_clipboard_service.py` | ClipboardService 单元测试 |

## Modified Files

| 文件 | 变更摘要 |
|------|---------|
| `src/atbcmder/ui/file_panel.py` | startDrag 图标预览、dropEvent 动作检测、spring-loaded、cut 灰化 |
| `src/atbcmder/ui/main_window.py` | 重写 cmd_Copy/Cut/PasteFromClipboard，添加 Cmd+* 双绑定，新增 cm_PasteAsMove |
| `src/atbcmder/main.py` | 启动时调用 FinderBridge.register_services() |
| `src/atbcmder/core/commands/mark_commands.py` | 新增 cm_PasteAsMove 命令注册 |

---

## i18n

所有新增 UI 文本须通过 `tr()` 包裹，并在 `locale/` 中添加对应翻译字符串：

- `"Copy to Clipboard"` / `"复制到剪贴板"`
- `"Cut to Clipboard"` / `"剪切到剪贴板"`
- `"Paste from Clipboard"` / `"从剪贴板粘贴"`
- `"Paste as Move"` / `"粘贴并移动"`

---

## Verification Plan

| 场景 | 验证方式 |
|------|---------|
| Finder `Cmd+C` → ATBCmder `Cmd+V` 复制文件 | 手动测试 |
| Finder `Cmd+C` → ATBCmder `Cmd+Option+V` 移动文件 | 手动测试 |
| ATBCmder `Cmd+C` → Finder `Cmd+V` 粘贴 | 手动测试 |
| ATBCmder `Cmd+X` → Finder `Cmd+V` 粘贴（Finder 识别剪切）| 手动测试 |
| 剪切文件在面板中呈半透明显示 | 视觉验证 |
| 粘贴完成后灰化消除 | 视觉验证 |
| ATBCmder 拖文件到 Finder（带图标预览）| 手动测试 |
| ATBCmder 拖文件到 VS Code / Preview | 手动测试 |
| ATBCmder 拖文件到 Dock App 图标 | 手动测试 |
| 悬停目录 800ms 自动展开（spring-loaded）| 手动测试 |
| macOS Services 菜单接收其他 App 文件 URL | 手动：TextEdit → Services → ATBCmder |
| `Ctrl+C/X/V` 双绑定与 `Cmd+C/X/V` 功能一致 | 手动测试 |
| `ClipboardService` 单元测试 | `pytest tests/test_clipboard_service.py` |
| 全量回归测试通过 | `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/` |

---

## Dependencies

- **PyObjC** (`pyobjc-framework-Cocoa`, `pyobjc-framework-AppKit`)：macOS 平台已在
  `environment.yml` 中，需确认版本
- **Qt drag/drop**：已有，无需新增依赖
