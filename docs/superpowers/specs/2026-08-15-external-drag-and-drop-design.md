# External Drag & Drop to Third-Party Applications Design

## Overview

实现将 ATBCmder 文件面板中的文件拖动到第三方应用程序（如 Chrome 浏览器上传窗口、VS Code/文本编辑器、图片处理软件、Finder 等）的完整拖拽交互与数据载荷支持。

支持的交互与功能包含：
1. **主面板双视图拖出支持**：在主文件面板的**列表/详情视图**（`FileTableView`）与**缩略图/网格视图**（`ThumbnailView`）中拖拽文件到任何外部程序。
2. **多文件与单文件选择解析**：选中多个文件时拖出所有选中文件；未选中时拖出当前光标所在项；自动过滤上级目录 `..`。
3. **虚拟/压缩包（VFS）文件智能拖出**：
   - `< 100MB` 的虚拟/压缩包文件：静默自动提取至应用级临时缓存目录，将本地真实文件路径提供给外部应用。
   - `≥ 100MB` 的虚拟/压缩包文件：弹出确认对话框提示用户解压后再拖出；用户取消时安全终止。
4. **临时缓存生命周期管理**：在应用退出时自动清空临时缓存，防止磁盘残留无用文件。
5. **富 MIME 载荷与视觉反馈**：
   - 提供标准 `text/uri-list` (`file://` URLs) 以及 `text/plain` (换行符分隔路径)。
   - 高分屏高 DPI 拖拽预览图，多选文件显示带数量徽章（如 `📄 3`）。
6. **模型层拖拽标志修正**：在 `FileSystemModel.flags` 和 `VfsTableModel.flags` 中正确返回 `Qt.ItemFlag.ItemIsDragEnabled`。

---

## Architecture & Data Flow

```
┌────────────────────────────────────────────────────────────────────────┐
│                          UI Layer (Views)                              │
│   FileTableView (startDrag)         ThumbnailView (startDrag)          │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │ delegates
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                   DragPayloadHelper (drag_helper.py)                   │
│  - resolve_drag_entries(view, model)                                   │
│  - resolve_local_paths(entries, parent_widget)                          │
│    ├── Local files  ──> Return real paths                              │
│    └── VFS files    ──> Size check (<100MB auto, >=100MB confirm)      │
│                         └── Extract to atbcmder_drag_cache             │
│  - create_mime_data(paths) ──> text/uri-list + text/plain              │
│  - create_drag_pixmap(paths, view) ──> High-DPI icon + badge           │
│  - execute_drag(view, mime_data, pixmap, actions)                      │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼────────────────────────────────────┐
│                       Model & Platform Layer                           │
│  - FileSystemModel.flags / VfsTableModel.flags (ItemIsDragEnabled)     │
│  - Archive & VFS extract utilities                                     │
│  - Cache cleanup on QCoreApplication.aboutToQuit / atexit              │
└────────────────────────────────────────────────────────────────────────┘
```

---

## Components & Modules

### 1. `src/atbcmder/ui/drag_helper.py` (NEW)

集中封装拖拽数据包构建、路径解析、VFS 缓存及视觉渲染：

```python
class DragPayloadHelper:
    """Helper for preparing and executing Drag & Drop payloads to external apps."""
    
    CACHE_DIR_NAME = "atbcmder_drag_cache"
    LARGE_FILE_THRESHOLD_BYTES = 100 * 1024 * 1024  # 100 MB

    @classmethod
    def get_cache_root(cls) -> str:
        """Returns the base temp directory for extracted drag files."""

    @classmethod
    def cleanup_cache(cls) -> None:
        """Removes the base temp cache directory completely."""

    @classmethod
    def resolve_drag_entries(cls, view: QAbstractItemView) -> list[FileEntry]:
        """Resolves the list of FileEntry items to drag (selection or current item, excluding '..')."""

    @classmethod
    def resolve_local_paths(cls, entries: list[FileEntry], parent_widget: QWidget | None = None) -> list[str]:
        """Resolves FileEntry items into local absolute file paths.
        Extracts VFS/archive items to cache (<100MB silent, >=100MB confirmation dialog)."""

    @classmethod
    def create_mime_data(cls, paths: list[str]) -> QMimeData:
        """Constructs QMimeData with text/uri-list (QUrl.fromLocalFile) and text/plain paths."""

    @classmethod
    def create_drag_pixmap(cls, paths: list[str], view: QWidget) -> tuple[QPixmap, QPoint]:
        """Creates high-DPI drag pixmap with multi-item badge when paths > 1."""

    @classmethod
    def start_drag(cls, view: QAbstractItemView, supported_actions: Qt.DropAction) -> Qt.DropAction:
        """Orchestrates the entire drag initiation flow."""
```

### 2. `src/atbcmder/core/fs_model.py` & `src/atbcmder/core/vfs_table_model.py` (MODIFY)

在 `flags(index)` 中：
```python
def flags(self, index: QModelIndex) -> Qt.ItemFlag:
    default_flags = super().flags(index)
    if not index.isValid():
        return default_flags
    row = index.row()
    if row < len(self._entries):
        entry = self._entries[row]
        if entry.name != "..":
            default_flags |= Qt.ItemFlag.ItemIsDragEnabled
        if index.column() == COL_IDX.get("name", 0) and entry.name != "..":
            default_flags |= Qt.ItemFlag.ItemIsEditable
    return default_flags
```

### 3. `src/atbcmder/ui/file_panel.py` & `src/atbcmder/ui/thumbnail_view.py` (MODIFY)

在 `startDrag(supportedActions)` 中：
```python
def startDrag(self, supportedActions: Qt.DropAction) -> None:
    DragPayloadHelper.start_drag(self, supportedActions)
```

### 4. `src/atbcmder/main.py` (MODIFY)

在应用初始化时注册缓存清理钩子：
- `QCoreApplication.instance().aboutToQuit.connect(DragPayloadHelper.cleanup_cache)`
- `atexit.register(DragPayloadHelper.cleanup_cache)`
- 启动时执行一次 `DragPayloadHelper.cleanup_cache()` 清理上次残留。

---

## Edge Case Handling

1. **VFS 大文件提示与用户取消**：
   - 若虚拟文件总大小 $\ge 100\text{ MB}$，弹出 `QMessageBox.question` 确认。
   - 若用户选择【取消】，`resolve_local_paths` 返回空列表，`start_drag` 立即安全退出，无任何卡顿。
2. **提取异常/网络中断/压缩包损坏**：
   - 提取过程中如果抛出异常，捕获并记录日志，在主窗口状态栏显示错误信息，避免拖拽异常崩溃。
3. **空选择或仅包含 `..`**：
   - 忽略 `..`，若有效路径为空则直接返回，不触发空拖拽。
4. **高分屏渲染**：
   - 使用 `devicePixelRatioF()` 处理多选 Badge 绘制，确保在 Retina 屏上文字清晰不发虚。
5. **i18n 完整覆盖**：
   - 确认框与错误提示文本全部通过 `tr(...)` 进行多语言包装。

---

## Verification Plan

### Automated Unit Tests (`tests/test_drag_helper.py`)
- `test_resolve_drag_entries_selection_and_current()`: 测试多选与单光标条目解析。
- `test_create_mime_data()`: 验证 `urls()` 与 `text()` 的格式正确性。
- `test_resolve_local_paths_local_files()`: 验证本地文件路径直通。
- `test_resolve_local_paths_vfs_small_file()`: 验证 `<100MB` VFS 文件解压到临时缓存。
- `test_resolve_local_paths_vfs_large_file_confirm_and_cancel()`: 验证 `≥100MB` 弹窗确认与取消逻辑。
- `test_drag_pixmap_badge_rendering()`: 验证单文件与多选文件预览 Pixmap 生成。
- `test_fs_model_drag_flags()`: 验证 `FileSystemModel.flags` 对正常文件包含 `ItemIsDragEnabled`，对 `..` 排除。
- `test_cache_cleanup()`: 验证临时缓存目录创建与清空。

### Regression Testing
- 运行全量测试：`PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`，保证所有用例绿灯。

### Manual Testing
- 拖拽本地文件至 Chrome 网页上传框，确认正常上传。
- 拖拽本地文件至 VS Code / 文本编辑器，确认正常打开。
- 拖拽 `.zip` 压缩包内小文件至 Chrome / 编辑器，确认自动提取并成功打开。
