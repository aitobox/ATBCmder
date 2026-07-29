# Favorite Tabs 配置分离设计文档

## 概述

将 Favorite Tabs 的配置数据从主配置文件 `atbcmder.xml` 中独立出来，
存放在与之平行的专属配置文件 `atbfavtab.xml`，并提供一套充实的 macOS
常用路径作为首次安装时的默认配置。

---

## 动机

- `atbcmder.xml` 承担全局配置（窗口、UI、工具、插件等数十个 section），
  Favorite Tabs 数据夹杂其中，导致文件内容庞杂，职责不清晰。
- Favorite Tabs 是用户高频定制的功能，将其独立后：
  - 用户可单独备份 / 分享 tab 配置；
  - 未来支持多套配置文件切换更加自然；
  - 主配置文件更精简，减少误操作风险。

---

## 设计决策

| 决策项 | 选择 | 理由 |
|---|---|---|
| 文件格式 | 沿用 `CONFIG` 根元素 | 与 `atbcmder.xml` 工具链一致，零额外解析代码 |
| 架构 | `FavTabConfig` 独立单例，与主 `Config` 完全解耦 | 清晰边界，测试友好 |
| 升级迁移 | 自动迁移，首次运行无感知 | 用户无需任何手动操作 |

---

## 文件结构变化

```
atbcmder/
  core/
    config.py            # 删除 favorite_tabs defaults 及相关迁移代码
    favorite_tabs.py     # 重构：数据源从 Config() 改为 FavTabConfig()
    fav_tab_config.py    # [NEW] 独立 Favorite Tabs 配置单例
  resources/
    default_config.xml   # 删除 <Item Key="favorite_tabs"> 节点
    default_favtab.xml   # [NEW] macOS 常用路径默认配置
  main.py                # 添加 atbfavtab.xml 初始化 + 自动迁移逻辑
```

---

## 详细设计

### 1. fav_tab_config.py — 新建轻量配置类

**文件路径**：`src/atbcmder/core/fav_tab_config.py`

**职责**：读写 `<config_dir>/atbfavtab.xml`，仅管理两个字段：

- `sets`：`list[dict]`，每个 dict 含 `name`, `left_tabs`, `right_tabs`
- `last_loaded`：`str`，上次加载的 set 名称

**接口**：

```python
class FavTabConfig:
    """Singleton. Manages <config_dir>/atbfavtab.xml."""

    def load(self) -> None:
        """Load from disk; fallback to built-in defaults if file absent."""

    def save(self) -> None:
        """Persist to atbfavtab.xml using same xml serialization as Config."""

    def get_sets(self) -> list[dict]: ...
    def set_sets(self, data: list[dict]) -> None: ...
    def get_last_loaded(self) -> str: ...
    def set_last_loaded(self, name: str) -> None: ...
```

**实现要点**：

- 复用 `config.py` 中的 `xml_to_dict`、`dict_to_xml`、`_write_xml` 工具函数
  （直接 import，`fav_tab_config` 不 import `Config` 类，无循环依赖）
- 文件路径：`config_directory() / "atbfavtab.xml"`
- 内置默认值：`{"last_loaded": "", "sets": []}`
- Singleton 模式与 `Config` 完全一致

---

### 2. favorite_tabs.py — 重构数据源

将所有对 `Config()` 的调用替换为 `FavTabConfig()`。

**Before:**

```python
self._cfg = Config()
sets_data = self._cfg.get("favorite_tabs", "sets", default=[])
self._cfg.set("favorite_tabs", "sets", data)
self._cfg.save()
```

**After:**

```python
self._fav_cfg = FavTabConfig()
sets_data = self._fav_cfg.get_sets()
self._fav_cfg.set_sets(data)
self._fav_cfg.save()
```

`last_loaded` 的读写（目前在 `main_window.py` 中通过
`self._cfg.get/set("favorite_tabs", "last_loaded")`）也迁移到 `FavTabConfig`。

---

### 3. default_favtab.xml — macOS 默认收藏配置

**文件路径**：`src/atbcmder/resources/default_favtab.xml`

包含一个默认 Set，左右面板预置以下 macOS 常用路径：

**左面板（日常文件）**：

| 路径 | 说明 |
|---|---|
| `~/Desktop` | 桌面 |
| `~/Downloads` | 下载 |
| `~/Documents` | 文稿 |
| `~/Pictures` | 图片 |
| `~/Movies` | 影片 |

**右面板（系统 & 开发）**：

| 路径 | 说明 |
|---|---|
| `/Applications` | 应用程序 |
| `~/Music` | 音乐 |
| `~/Library/CloudStorage` | 云盘挂载点（坚果云/iCloud Drive 等）|
| `/Volumes` | 外接磁盘 & 网络挂载 |
| `~` | 用户主目录 |

> 路径使用 `~` 形式，展开时机由 `FavoriteTabsManager` 或 UI 层负责，与现有逻辑一致。

---

### 4. main.py — 初始化与自动迁移

新增 `_initialize_favtab_config()` 函数：

```
if atbfavtab.xml 不存在:
    old_sets = Config().get("favorite_tabs", "sets", default=[])
    if old_sets:
        # 情况 A：老用户自动迁移
        写入 atbfavtab.xml（sets + last_loaded）
        清空主配置中的 favorite_tabs 节点并 save
    else:
        # 情况 B：全新安装
        拷贝 resources/default_favtab.xml 到配置目录
```

在 `main()` 中于 `_initialize_configuration()` 之后调用。

---

### 5. config.py 清理

- **删除** `_DEFAULTS` 中的 `"favorite_tabs"` 条目
- **删除** `_load()` 中 JSON tabs 迁移代码块（移入 `FavTabConfig._load()`）
- `_LIST_TAGS` 保留 `"left_tabs"`, `"right_tabs"`

### 6. default_config.xml 清理

删除 `<Item Key="favorite_tabs">` 节点（约 20 行）。

---

## 迁移场景矩阵

| 场景 | atbfavtab.xml | atbcmder.xml favorite_tabs | 结果 |
|---|---|---|---|
| 全新安装 | 不存在 | 不存在 | 拷贝 `default_favtab.xml` |
| 老用户升级 | 不存在 | 有数据 | 自动迁移，主配置清空该节点 |
| 正常启动 | 存在 | 任意 | 直接加载 `atbfavtab.xml` |

---

## 测试计划

### 自动化测试

```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_favorite_tabs.py -v
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_fav_tab_config.py -v
```

覆盖：

- `FavTabConfig` 读写 `atbfavtab.xml`（增删改查）
- `FavTabConfig` 首次加载（文件不存在时返回默认值）
- 迁移逻辑：旧配置有数据时正确迁移并清空原始节点
- `FavoriteTabsManager` 完整 CRUD 操作（经由 `FavTabConfig`）

### 手动验证

1. **全新安装**：删除 `atbfavtab.xml`，启动应用，验证默认 macOS 路径 set 已加载
2. **老用户升级**：`atbcmder.xml` 保留 `favorite_tabs`，删除 `atbfavtab.xml`，
   启动后验证数据正确迁移，主配置中该节点已清空
3. **UI 验证**：Favorite Tabs 对话框增删改 set 操作正常，重启后数据持久化

---

## 受影响文件

| 文件 | 变更类型 |
|---|---|
| `src/atbcmder/core/fav_tab_config.py` | **[NEW]** |
| `src/atbcmder/resources/default_favtab.xml` | **[NEW]** |
| `src/atbcmder/core/favorite_tabs.py` | MODIFY |
| `src/atbcmder/core/config.py` | MODIFY（删 `favorite_tabs` defaults） |
| `src/atbcmder/main.py` | MODIFY（初始化 + 迁移） |
| `src/atbcmder/ui/main_window.py` | MODIFY（`last_loaded` 改用 `FavTabConfig`） |
| `src/atbcmder/resources/default_config.xml` | MODIFY（删 `favorite_tabs` 节点） |
| `tests/test_favorite_tabs.py` | MODIFY（适配新接口） |
| `tests/test_fav_tab_config.py` | **[NEW]** |
