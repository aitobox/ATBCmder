# Session Restore — Design Spec

## Overview

当用户点击「配置 → 保存位置」时，除了现有的窗口坐标之外，额外保存完整的 UI 会话状态：两侧面板的所有 Tab（路径、视图模式、排序）、当前激活的 Tab 索引、窗口大小与 splitter 比例。下次启动时自动恢复到保存的状态。

关闭窗口时也自动触发一次完整保存，确保用户即使不手动点击也能在重启后恢复。

Session 状态存储在独立 XML 文件 `atbcmder_session.xml`（与 `atbcmder.xml` 同目录、同格式），并纳入配置导出/导入 ZIP。

---

## 要保存的状态

| 类别 | 字段 | 来源 |
|------|------|------|
| 窗口 | x, y, width, height, maximized | `QMainWindow` geometry |
| 面板分割 | splitter_ratio | `QSplitter.sizes()` |
| 每侧面板 | active_tab（激活 Tab 索引） | `QTabWidget.currentIndex()` |
| 每个 Tab | path | `FilePanelTab.model.current_path` |
| 每个 Tab | view_mode（normal/brief/thumbnail/flat） | `FilePanelTab` 内部状态 |
| 每个 Tab | sort_col（整数 0-n） | `FsModel._sort_col` |
| 每个 Tab | sort_order（asc/desc） | `FsModel._sort_order` |

---

## XML 格式（`atbcmder_session.xml`）

```xml
<?xml version='1.0' encoding='utf-8'?>
<SESSION app_version="1.x.x">
  <window>
    <x>100</x>
    <y>50</y>
    <width>1400</width>
    <height>900</height>
    <maximized>false</maximized>
    <splitter_ratio>0.5</splitter_ratio>
  </window>
  <left active_tab="1">
    <tab>
      <path>/Users/foo/Desktop</path>
      <view_mode>brief</view_mode>
      <sort_col>0</sort_col>
      <sort_order>asc</sort_order>
    </tab>
    <tab>
      <path>/Users/foo/Downloads</path>
      <view_mode>normal</view_mode>
      <sort_col>1</sort_col>
      <sort_order>desc</sort_order>
    </tab>
  </left>
  <right active_tab="0">
    <tab>
      <path>/Users/foo/Documents</path>
      <view_mode>normal</view_mode>
      <sort_col>0</sort_col>
      <sort_order>asc</sort_order>
    </tab>
  </right>
</SESSION>
```

`view_mode` 取值：`normal` | `brief` | `thumbnail` | `flat`

---

## 架构

### 新模块：`src/atbcmder/core/session_manager.py`

纯数据 + 序列化层，不依赖任何 Qt 类。

```python
@dataclass
class TabState:
    path: str
    view_mode: str   # "normal" | "brief" | "thumbnail" | "flat"
    sort_col: int
    sort_order: str  # "asc" | "desc"

@dataclass
class PanelState:
    tabs: list[TabState]
    active_tab: int  # 索引越界时回退到 0

@dataclass
class SessionState:
    window_x: int | None    # None = 不恢复位置（首次启动或无数据）
    window_y: int | None
    window_width: int
    window_height: int
    maximized: bool
    splitter_ratio: float
    left: PanelState
    right: PanelState

class SessionManager:
    SESSION_FILE = _CONFIG_DIR / "atbcmder_session.xml"

    @classmethod
    def save(cls, state: SessionState) -> None:
        """序列化 SessionState 到 atbcmder_session.xml（原子写，chmod 600）。"""

    @classmethod
    def load(cls) -> SessionState | None:
        """从 atbcmder_session.xml 读取，文件不存在或解析失败返回 None。"""
```

### 修改 `src/atbcmder/ui/file_panel.py`

**`FilePanelTab`** 新增：
- `collect_tab_state() -> TabState`：读取当前视图模式 + 排序，打包为快照
- `restore_tab_state(state: TabState) -> None`：应用视图模式和排序

**`FilePanel`** 新增：
- `collect_state() -> PanelState`：遍历所有 Tab 调用 `collect_tab_state()`
- `restore_state(state: PanelState) -> None`：关闭现有 Tab、重建、恢复视图/排序/激活索引

### 修改 `src/atbcmder/ui/main_window.py`

- `cmd_ConfigSavePos()`：追加调用 `_collect_session_state()` + `SessionManager.save()`
- `closeEvent()`：在 `self._cfg.save()` 之后，try/except 调用 `SessionManager.save()`
- `__init__()`：创建面板后尝试 `SessionManager.load()`，成功则调用各面板 `restore_state()`
- 新增 `_collect_session_state() -> SessionState` 私有辅助方法

### 修改 `src/atbcmder/core/config.py`

实现目前已被调用但未定义的两个方法（调用时会抛 `AttributeError`）：

```python
def export_all_to_zip(self, zip_path: str | Path) -> None:
    """将配置目录下所有 *.xml 文件打包导出（含 atbcmder_session.xml）。"""

def import_all_from_zip(self, zip_path: str | Path) -> None:
    """从 ZIP 还原所有 *.xml 配置文件并重新加载主配置。"""
```

---

## 边缘情况与健壮性

| 情况 | 处理方式 |
|------|---------|
| session 文件不存在（首次启动） | `load()` 返回 None，走原有 `panels.left_path` 路径 |
| session 文件 XML 损坏 | 捕获异常，返回 None，记录 warning 日志 |
| Tab 路径已不存在或无权访问 | 回退到 home 目录（`_safe_fallback`，与现有逻辑一致） |
| VFS 路径（`vfs://`） | 保存原始 path 字符串；挂载失败时回退 home |
| `active_tab` 索引越界 | 回退到 0（第一个 Tab） |
| 最大化状态下保存 | 用 `normalGeometry()` 保存还原前的窗口尺寸 |
| session 保存失败（磁盘满等） | 捕获异常 + `logger.warning`，不阻止程序关闭 |

---

## 文件变更清单

| 文件 | 类型 | 描述 |
|------|------|------|
| `src/atbcmder/core/session_manager.py` | **NEW** | SessionState 数据类 + XML 读写 |
| `src/atbcmder/core/config.py` | MODIFY | 实现 `export_all_to_zip` / `import_all_from_zip` |
| `src/atbcmder/ui/file_panel.py` | MODIFY | `collect_tab_state`, `restore_tab_state`, `collect_state`, `restore_state` |
| `src/atbcmder/ui/main_window.py` | MODIFY | `cmd_ConfigSavePos`, `closeEvent`, `__init__`, `_collect_session_state` |
| `src/atbcmder/locale/zh_CN/.../atbcmder.po` | MODIFY | 新增 i18n 字符串 |
| `tests/test_session_manager.py` | **NEW** | 单元测试 |

---

## 验证计划

### 自动化测试
```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_session_manager.py -v
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -v
```

覆盖：round-trip 序列化、XML 损坏回退 None、路径不存在回退 home、`active_tab` 越界回退 0、最大化状态下 `normalGeometry`。

### 手动验证
1. 打开多个 Tab，切换视图模式，调整排序
2. 点击「配置 → 保存位置」，确认状态栏提示更新
3. 关闭并重启应用，确认 Tab 数量、路径、视图模式、排序全部恢复
4. 不点「保存位置」直接退出重启，确认同样恢复（closeEvent 触发）
5. 导出配置 ZIP，解压确认包含 `atbcmder_session.xml`
