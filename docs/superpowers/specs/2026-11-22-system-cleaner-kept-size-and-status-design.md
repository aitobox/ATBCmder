# System Cleaner 保留项体积测算与状态展示完善设计

日期：2026-11-22。状态：已确认（2026-11-22）。

## 1. 背景与意图（Why）

当前 System Cleaner 在扫描 macOS 真实用户目录时，大量条目在列表中显示为 `Size = Unknown`、`Status = Protected data`，且底部状态栏常显示含义模糊的 `Scan incomplete`（实测 167 项中有 102 项显示 `Unknown`，实际占约 3.95 GB，其中 86 项统一被标为 `Protected data`）。

根因分为两层：
1. **Go 扫描引擎在安全检查拒绝后直接跳过体积统计**：`src/atbsys-bridge/cmd/clean/app_scan.go` 的 `scanCleanableWithProbe()` 中，`check()` 一旦返回错误就直接 `continue`，即使已生成 `snapshot` 也直接丢弃体积数据，导致所有保留项 `SizeKnown = false`。
2. **原因码归类过粗与通配符软链误报**：
   - `cleanupReason()` 的 `default` 分支与前端 `reason_text()` 的兜底逻辑把含数据库（主要是 macOS `NSURLCache` 的 `Cache.db`）、文件句柄被进程占用（`lsof`）、含符号链接、真正受保护数据全部合并成 `protected`（`Protected data`）。
   - `src/atbsys-bridge/cmd/clean/app_rules.go` 的 `applicationCandidates()` 在展开 `Microsoft Edge/*/Cache` 等通配符规则时，将 `*` 匹配到的非目录软链（`SingletonLock`、`SingletonCookie`、`SingletonSocket`、`RunningChromeVersion`）误收为 `protected` 候选项。
   - 只要任一候选项命中 25,000 节点上限或无权限，`clean_panel.py` 底部就仅显示一句 `Scan incomplete`，无法说明原因或影响范围。

本次改进的目标是在**完全保持现有保守清理安全边界**的前提下，大幅提升扫描结果的可读性、准确性与可信度。

## 2. 目标、非目标与反目标

### 目标（Goals）
- **保留项可见真实体积**：绝大多数保留项（运行中应用、含数据库缓存、被进程占用项、含内部软链目录、不可写目录、超大缓存目录）都能显示真实或下界磁盘占用，不再满屏 `Unknown`。
- **可清理与保留口径清晰分离（展示方案 1）**：
  - 叶子行显示真实占用大小（保留项整行置灰）；
  - 混合分组（同时含可清理项与保留项）的 `Size` 列仅汇总可清理字节数，与底部 `Total Reclaimable` 一致，并在 `Status` 列/悬浮提示补充保留体积；
  - 纯保留分组整行置灰，在折叠状态下也能直接看到其保留总体积与原因；
  - 按大小排序时，可清理项优先排在纯保留项之前，`Unknown` 排在最后。
- **保留原因精准可读**：拆分 `contains_database`、`in_use`、`handle_unknown`、`contains_symlink`、`too_many_files`、`unwritable`，将 `protected` 仅保留给真正的受保护目录/模型/离线媒体。
- **消除通配符软链误报**：不再把 Edge/Chrome 目录下的 `SingletonLock` 等非目录软链列为清理候选项。
- **底部扫描状态明确**：当 `scan_status != "complete"` 时，明确告知有多少项未能完整检查，而不是仅显示 `Scan incomplete`。
- **完整国际化**：所有新增 UI 文案接入 `tr()` 并同步编译现有 31 种语言目录。

### 非目标（Non-Goals）
- **不放宽任何删除保护策略**：不放行 `Cache.db`/SQLite、不清理运行中应用缓存、不跟随或清理含符号链接的目录、不放宽 25,000 节点的删除快照上限、不自动提权或强制结束进程。
- **不新增 UI 过滤控件**（本次保持当前工具栏结构，通过置灰与排序分层提升可读性；若后续需要“隐藏保留项”开关可独立扩展）。
- **不修改旧版类别表格视图（`protocol_version == 1`）的兼容路径**，仅保证向后兼容不退化。

### 反目标（Anti-Goals）
- 保留项的体积绝不能泄漏到 `CleanScanResult.TotalBytes`、`CleanCategory.SizeBytes`、`Total Reclaimable`、确认删除弹窗或执行计划 `plan.Candidates` 中。
- 测算保留项体积绝不能跟随符号链接（防止循环链接或统计到外部路径），也不能因超大目录拖垮 90 秒总扫描超时。
- 不能把保留项的逐文件 `Allocations` 全量序列化进 JSON 导致 stdout 膨胀。

## 3. 约束与既有不变式

1. **安全边界不可动摇**：`eligibility == "kept"` 的条目永不进入 `plan.Candidates`，永不设为 `Selected = true`；所有删除边界校验（`validateCandidate`、`ownerState`、`protectContentsForOwner`、`RemoveReviewed`）保持原样。
2. **向后兼容协议 v2**：继续使用 `protocol_version = 2`，仅在 `CleanItem` 增加可选布尔字段 `size_approximate`（默认 `false`），不破坏既有 schema 解析或旧版测试 fixture。
3. **跨平台与沙盒兼容**：Go 测算仅使用标准库 `os.Lstat` / `filepath.WalkDir` 与现有 `internal/diskusage`，不引入新外部进程调用（兼容 macOS App Sandbox）。
4. **开发与打包约定**：修改 Go 源码后须通过 `./scripts/build_atbsys.sh` 重编开发及本地安装 helper，并保持 `go test -race` 与 `pytest`、`ruff check src` 通过。

## 4. 方案比选（Approaches）

我们评估了两种保留项体积测算与表达架构（已排除“展开时懒加载测算”，因其违背折叠状态下直接查看各应用占用的核心诉求）：

| 维度 | 方案 A：复用快照 + 轻量只读测算 + 支持近似体积标记（已选） | 方案 B：复用快照 + 严格精确测算（无近似标记） |
| --- | --- | --- |
| 已有 `snapshot` 的保留项 | 直接复用 `snapshot.Nodes` 统计，零额外遍历 | 相同 |
| 未建快照项（运行中 / 含软链 / >25k 节点） | 纯只读遍历（不跟软链，独立 1.5s / 20 万节点预算）；超预算或跳过无权限子目录时置 `size_approximate=true`，UI 显示 `≥ X MB` | 纯只读遍历；但一旦超上限或遇任何无权限子目录则直接丢弃已测体积，退回 `Unknown` |
| 协议改动 | `CleanItem` 新增可选字段 `size_approximate: bool` | 无新增字段 |
| 覆盖率与体验 | 覆盖包括 1.6 GB `codex-runtimes`、487 MB `Caches/Microsoft Edge` 及个别含无权限子目录在内的几乎全部保留项，同时诚实标识下界估值 | 超大目录或含单个无读权限子目录的缓存仍显示 `Unknown` |

**用户决策**：采用 **方案 A** 配合 **UI 展示方案 1**。

## 5. 详细设计

### 5.1 协议与 Schema 扩展

- **Go (`src/atbsys-bridge/cmd/clean/app_scan.go`)**：`CleanItem` 新增字段：
  ```go
  SizeApproximate bool `json:"size_approximate,omitempty"`
  ```
- **Python (`src/atbcmder/core/atbsys/schemas.py`)**：`CleanItem` 新增字段：
  ```python
  size_approximate: bool = False
  ```
  `CleanItem.from_json()` 使用 `_safe_bool(d.get("size_approximate"), False)` 解析，缺省为 `False`。`to_dict()` 自动包含该字段。

### 5.2 Go 扫描引擎改动 (`src/atbsys-bridge/cmd/clean/`)

#### A. 保留项只读体积测算（`app_scan.go`）
在 `scanCleanableWithProbe()` 中，当 `check()` 返回错误时，先设置 `item.ReasonCode = cleanupReason(err)` 和必要的 `result.ScanStatus = "partial"`，然后调用 `measureKeptItem(ctx, &item, snapshot)`：

1. **优先复用已有 `snapshot`（`snapshot != nil`）**：
   - 使用局部 `counter := diskusage.NewCounter()` 遍历 `snapshot.Nodes`（跳过目录），对每个节点调用 `os.Lstat` 并累加 `counter.Measure(node.Path, info)`。
   - 若个别节点 `Lstat` 失败（如扫描期间临时文件被应用删掉），记录 `approximate = true` 并继续，不放弃整个条目。
   - 设置 `item.SizeBytes = total`、`item.Items = len(snapshot.Nodes)`、`item.SizeKnown = true`、`item.SizeApproximate = approximate`。
   - 保持 `item.Allocations` 为空 map（已在单条目内去重，避免大目录 JSON 体积膨胀；保留项永不参与可清理勾选汇总）。
2. **未建快照时的纯只读遍历（`snapshot == nil`）**：
   - 若父 `ctx.Err() != nil`，直接返回（保持 `SizeKnown = false`）。
   - 先校验路径祖先及自身均无符号链接（`safety.ValidateNoLinks(item.Path)`，我方决定，避免 `check()` 在 `validateCandidate` 之前失败时穿过软链祖先目录）再执行 `os.Lstat(item.Path)`：若任一失败或根路径本身是符号链接，直接返回（保持 `SizeKnown = false`）。
   - 若根路径是普通文件：`item.SizeBytes = diskusage.AllocatedBytes(info)`、`item.Items = 1`、`item.SizeKnown = true`、`item.SizeApproximate = false`。
   - 若根路径是目录：
     - 创建独立受限子上下文：`walkCtx, cancel := context.WithTimeout(ctx, 1500*time.Millisecond)`，节点上限 `maxKeptMeasureNodes = 200_000`（我方默认调优参数，可在实现中按常量集中定义）。
     - 使用 `filepath.WalkDir(item.Path, ...)`（天然不跟随软链）和局部 `diskusage.NewCounter()`：
       - 若 `walkCtx.Err() != nil` 或 `visited >= maxKeptMeasureNodes`：置 `approximate = true` 并返回 `fs.SkipAll` 提前结束。
       - 若 `walkErr != nil`：若发生在根路径 `cur == item.Path`，直接中止并返回（保持 `SizeKnown = false`）；若发生在子路径，置 `approximate = true` 并返回 `nil` 跳过该无权限子树继续测算。
       - 若 `d.Type()&os.ModeSymlink != 0`：跳过，不跟随、不报错、不标为近似（软链目标不属于本目录占用的磁盘块）。
       - 若 `d.IsDir()`：计数后返回 `nil`。
       - 普通文件调用 `d.Info()`（失败则 `approximate = true` 并继续），累加 `counter.Measure(cur, info)`。
     - 遍历结束后设置 `item.SizeBytes = total`、`item.Items = visited`、`item.SizeKnown = true`、`item.SizeApproximate = approximate`。
3. **扫描中期变更或受计划容量限制降级为保留的路径（`!measureOK || snapshot.Validate() != nil` 与 `len(plan.Candidates) >= 512`）**：
   - 原逻辑在 `measureOK` 失败或校验失败时置 `ReasonCode = "changed"` 且 `SizeKnown` 保持 `false`；同时在 `changed` 与 `len(plan.Candidates) >= 512` 降级分支需显式清空 `item.Allocations = map[string]int64{}`（我方决定，避免保留项序列化逐文件 allocations 导致 JSON 膨胀）。在 `changed` 分支中改为调用 `measureKeptItem(ctx, &item, snapshot)` 并置 `item.SizeApproximate = true`（如测算成功），使“扫描中发生变化”的项也尽量显示参考体积且诚实标明近似。
4. **`candidate.issue != ""` 路径**：
   - `unavailable`（根不可访问）、`contains_symlink`（固定叶子根本身是软链）、`scan_incomplete`（通配符命中 4096 上限）均保持 `SizeKnown = false`。
   - 注意原第 272 行 `if candidate.issue != "protected"` 需同步更新为：仅 `candidate.issue == "unavailable" || candidate.issue == "scan_incomplete"` 时置 `result.ScanStatus = "partial"`（`contains_symlink` 与 `protected` 不应触发扫描不完整）。

#### B. 细分 `reason_code`（`app_scan.go`）
更新 `cleanupReason(err error)` 的匹配顺序（从具体到兜底）：

| 错误匹配条件 | 返回 `reason_code` | 是否触发 `ScanStatus = "partial"` |
| --- | --- | --- |
| `text == "app_running"` | `"app_running"` | 否 |
| `text == "app_unknown"` | `"app_unknown"` | 否 |
| `errors.Is(err, context.DeadlineExceeded)` | `"scan_incomplete"` | **是** |
| `strings.Contains(text, "traversal limit")` | `"too_many_files"` | **是** |
| `strings.Contains(text, "whitelist")` | `"whitelisted"` | 否 |
| `strings.Contains(text, "changed")` | `"changed"` | 否 |
| `strings.Contains(text, "database family") \|\| strings.Contains(text, "SQLite family")` | `"contains_database"` | 否 |
| `strings.Contains(text, "open-handle state is active")` | `"in_use"` | 否 |
| `strings.Contains(text, "open-handle state is unknown") \|\| strings.Contains(text, "open-handle probe unavailable")` | `"handle_unknown"` | 否 |
| `strings.Contains(text, "symbolic link")` | `"contains_symlink"` | 否 |
| `strings.Contains(text, "unwritable")` | `"unwritable"` | 否（目录已完整读取和测算，仅无写权限） |
| `strings.Contains(text, "permission") \|\| strings.Contains(text, "unavailable") \|\| strings.Contains(text, "cannot inspect") \|\| strings.Contains(text, "cannot be inspected")` | `"unavailable"` | **是** |
| `default`（Deno、Spotify、模型文件、受保护系统缓存等） | `"protected"` | 否 |

同时检查 `result.ScanStatus = "partial"` 的触发条件：
```go
if item.ReasonCode == "scan_incomplete" || item.ReasonCode == "too_many_files" || item.ReasonCode == "unavailable" {
    result.ScanStatus = "partial"
}
```
这保持与现有测试（如无读权限 Slack 目录返回 `unavailable` 且 `scan_status == "partial"`）完全兼容。

#### C. 修复通配符展开软链误报（`app_rules.go`）
在 `applicationCandidates()` 中，给递归函数 `walk` 增加布尔参数 `viaWildcard bool`（初始为 `false`；从 `*`/`?`/`[` 分支递归时传 `true`；从固定路径段递归时传 `false`）：
- 当 `info.Mode()&os.ModeSymlink != 0` 时：
  - 若 `index < len(parts) && viaWildcard`：说明是通配符在父目录中枚举到的软链兄弟项（如 `Microsoft Edge/SingletonLock`），直接 `return` 静默跳过，不再生成伪候选项。
  - 否则（固定祖先目录被换成软链，或最终叶子本身是软链）：继续发出 `ruleCandidate{base, rule, "contains_symlink"}`，安全保护不弱化。
- 当 `err != nil` 或 `info.IsDir() && info.Mode().Perm()&0500 != 0500` 时：保持现有跳过含通配符未展开中间目录的逻辑，并将 `viaWildcard` 纳入判断，避免枚举到其它无关无权限兄弟项时误报。

### 5.3 UI 展示与排序改动 (`src/atbcmder/ui/system_tools/`)

#### A. 翻译映射（`application_clean_view.py`）
扩展 `reason_text(code: str)`，保留 `Protected data` 作为未知码的兜底：
- `"app_running"` → `tr("Application is running")`
- `"app_unknown"` → `tr("Application state is unknown")`
- `"whitelisted"` → `tr("Excluded by whitelist")`
- `"unavailable"` → `tr("Cannot access this item")`
- `"unwritable"` → `tr("No write permission")`
- `"contains_database"` → `tr("Contains database")`
- `"in_use"` → `tr("In use by a process")`
- `"handle_unknown"` → `tr("Cannot verify if in use")`
- `"contains_symlink"` → `tr("Contains symbolic link")`
- `"too_many_files"` → `tr("Too many files")`
- `"scan_incomplete"` → `tr("Scan incomplete")`
- `"changed"` → `tr("Scan again before continuing.")`
- default / `"protected"` → `tr("Protected data")`

#### B. 方案 1 渲染规则与文本示意（`application_clean_view.py`）
新增辅助格式函数 `_format_size(size: int | None, approximate: bool = False) -> str`：
- `size is None` → `tr("Unknown")`
- `approximate` → `f"≥ {format_bytes(size)}"`
- 否则 → `format_bytes(size)`

分组行（一级 Category/App 与二级 App/Category）按以下互斥状态展示（我方决定：执行失败项 `item.path in self._failed_reasons` 与已清理项 `item.path in self._cleaned_paths` 均从普通保留统计 `kept` 中排除，避免清理失败项被误归为“保留”）：
1. **含可清理项（`eligible` 非空，含纯可清与混合组）**：
   - `Size`：`format_bytes(self._estimate(eligible))`（正常前景色，口径与底部 `Total Reclaimable` 一致）。
   - `Status`：若同时存在未清理且未失败的保留项且有已知大小，用置灰前景色显示 `tr("+%1 kept").replace("%1", _format_size(kept_bytes, kept_approx))`；若仅有未知大小保留项则显示 `tr("Some items kept")`；无保留项则留空。
   - `ToolTip`：混合组显示 `tr("Reclaimable: %1\nKept: %2")` 方便核对。
   - 排序层级 `tier = 2`，排序数值 `eligible_bytes`。
2. **纯保留组且至少一项已知大小（`eligible` 为空，`kept_known` 非空）**：
   - `Size`：`_format_size(kept_bytes, is_approx)`，其中 `is_approx = any(i.size_approximate for i in kept_known) or bool(kept_unknown)`。
   - 整行前景色置灰（`self.palette().placeholderText()`），不可勾选。
   - `Status`：若所有保留子项的生效原因码一致（含白名单覆盖），直接显示 `reason_text(common_reason)`；否则显示 `tr("Kept")`。
   - `ToolTip`：`tr("Kept: %1 (not included in cleanup)")`。
   - 排序层级 `tier = 1`，排序数值 `kept_bytes`。
3. **纯保留组且全部大小未知（`eligible` 为空、`kept_known` 为空、`kept_unknown` 非空）**：
   - `Size`：`tr("Unknown")`，整行置灰，不可勾选。
   - `Status`：同原因则显示 `reason_text(common_reason)`，否则显示 `tr("Kept")`。
   - 排序层级 `tier = 0`，排序数值 `-1`。
   - 注：完全兼容现有以 `size_known=False` 构造的单元测试预期。
4. **全部执行失败或全部已清理（`eligible` 与普通 `kept` 均为空）**：
   - 若仅存在 `_cleaned_paths`：`Size` 为 `"0 B"`，`Status` 为 `tr("Cleaned")`（绿色 `#34c759`），其余列置灰，排序层级 `tier = 0`，排序数值 `0`。
   - 若含 `_failed_reasons`：`Size` 按失败项已知大小汇总或 `Unknown`，`Status` 为对应 `format_error_reason`（橙色 `#ff9500`，多条不同则 `tr("Cleanup failed")`），排序层级 `tier = 0`。

叶子行规则：
- 可清理项：`tier = 2`，正常颜色，显示精确大小。
- 保留项（`size_known=True`）：`tier = 1`，整行置灰，显示 `_format_size(item.size_bytes, item.size_approximate)`；若 `size_approximate=True`，Size 单元格 tooltip 补充 `tr("Approximate size (partial scan or unreadable subfolders)")`。
- 保留项（`size_known=False`）：`tier = 0`，整行置灰，显示 `tr("Unknown")`。
- 注意：保留项中若 `item.path in self._failed_reasons`（执行阶段失败），也沿用 `_format_size(item.size_bytes if item.size_known else None, item.size_approximate)`。

效果示意：
```text
Category                     Size        Status                Path
▼ User Caches                855.2 MB    +≥ 3.1 GB kept
  ├─ Feishu                  191.7 MB
  ├─ WeChat                   44.2 MB    +165.0 MB kept
  │  ├─ multitab.../Cache     44.2 MB    Ready                 .../radium/web/profiles/.../Cache
  │  └─ WMPF                 165.0 MB    Contains database     .../Data/.wxapplet/WMPF
  ├─ Gemini                  217.5 MB    Application is running
  ├─ Xcode                   704.3 KB    Contains database
  └─ Microsoft Edge (cache) ≥ 487.2 MB   Too many files        .../Library/Caches/Microsoft Edge
```

#### C. 分层排序代理（`application_clean_view.py`）
将 `self.proxy` 替换为轻量子类 `_CleanSortProxyModel(QSortFilterProxyModel)`：
- 新增自定义 role `_SORT_ROLE = Qt.ItemDataRole.UserRole + 1` 和 `_TIER_ROLE = Qt.ItemDataRole.UserRole + 2`。
- 当排序列为第 1 列（`Size`）时，`lessThan(left, right)` 比较 `(left_tier, left_size) < (right_tier, right_size)`：降序排列时保证 `tier=2`（可清理）始终排在 `tier=1`（保留有体积）之上，`tier=0`（`Unknown`）排在末尾；避免大整型溢出，且不依赖 Qt 对 Python tuple 的 `QVariant` 比较。
- 其它列（Name / Status / Path）仍按 `_SORT_ROLE`（小写文本）走默认比较，且需要为 Status（列 2）和 Path（列 3）同步填充 `_SORT_ROLE`（此前未填充，顺手补齐避免按 Status/Path 排序异常）。
- 初始化时调用 `self.tree.sortByColumn(1, Qt.SortOrder.DescendingOrder)`（用户决策：默认按 Size 降序）；切换分组/重建模型时保留用户当前的排序列与方向（代理模型保持排序状态，不重置）。

#### D. 底部扫描状态说明（`clean_panel.py`）
在 `_on_full_scan_completed()` 中：
- `scan.scan_status == "complete"` → 保持 `tr("Scan completed. Select items to clean.")`。
- `scan.scan_status != "complete"`：统计 `incomplete_count = sum(1 for i in scan.items if i.reason_code in ("scan_incomplete", "too_many_files", "unavailable"))`：
  - `incomplete_count > 0` → `tr("Scan completed (%1 item(s) could not be fully verified). Select items to clean.").replace("%1", str(incomplete_count))`；
  - `incomplete_count == 0` → `tr("Scan incomplete (limit reached). Select available items to clean.")`。
- 同时在 `retranslate_ui()` 中仅当当前处于扫描完成态（非清理中/清理完成/清理部分失败/错误态）时，同步刷新 `step_label` 文本（我方决定，避免在执行清理完成后切换语言把 `"Cleanup complete!"` 或失败提示误刷回 `"Scan completed..."`）。

### 5.4 国际化清单（31 语言）
新增并需通过 `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs` 同步、补齐高质量地道译文并编译 `.mo` 的字符串：
1. `"Contains database"`
2. `"In use by a process"`
3. `"Cannot verify if in use"`
4. `"Contains symbolic link"`
5. `"Too many files"`
6. `"No write permission"`
7. `"Kept"`
8. `"+%1 kept"`
9. `"Some items kept"`
10. `"Approximate size (partial scan or unreadable subfolders)"`
11. `"Reclaimable: %1\nKept: %2"`
12. `"Kept: %1 (not included in cleanup)"`
13. `"Scan completed (%1 item(s) could not be fully verified). Select items to clean."`
14. `"Scan incomplete (limit reached). Select available items to clean."`

## 6. 留给实现者决定的细节（Left to the Builder）

- `measureKeptItem` 内部具体的 helper 函数拆分命名与单元测试 fixture 目录组织方式；
- `maxKeptMeasureNodes`（建议 200,000）与单目录只读超时（建议 1.5s）的常量命名与可测注入点（便于在 Go 单测中用小阈值测试截断与 `SizeApproximate = true`）；
- `_CleanSortProxyModel` 的具体类名、文件内位置及列宽微调；
- 现有测试中若有断言依赖旧行为（例如某测试造了真实含 DB 文件并断言 `size_known == False` 或 `reason_code == "protected"`），按新设计同步更新对应断言并补充新回归测试（Go + Python）。

## 7. 验证标准

- **Go 测试**：`cd src/atbsys-bridge && go test -race ./...` 全绿，新增覆盖：
  - 含 `Cache.db` / SQLite 的目录返回 `reason_code == "contains_database"`、`eligibility == "kept"`、`size_known == true`、`size_approximate == false`、且不在 `plan.Candidates` 中；
  - 运行中应用目录返回 `reason_code == "app_running"`、`size_known == true` 且不可清理；
  - 含内部软链目录返回 `reason_code == "contains_symlink"`、`size_known == true` 且不跟随软链目标大小；
  - `openHandleState` 返回 `active` / `unknown` 分别映射 `in_use` / `handle_unknown` 并复用快照体积；
  - 不可写目录返回 `unwritable`、`size_known == true` 且不触发 `ScanStatus = "partial"`；
  - 超过只读节点上限或含无读权限子目录时返回 `size_known == true, size_approximate == true`；
  - 超过 25,000 快照上限返回 `too_many_files` 且测得体积（精确或近似）并标记 `ScanStatus = "partial"`；
  - Edge/Chrome 父目录下存在 `SingletonLock` 等软链时，`applicationCandidates` 静默跳过不产生候选项，但显式目标叶子为软链时仍报 `contains_symlink`。
- **Python / UI 测试**：`QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_clean_panel.py tests/test_atbsys_schemas.py tests/codereview/20261025_app_cleaning/ -v` 全绿，覆盖：
  - `CleanItem.size_approximate` 解析；
  - 方案 1 的 4 种分组状态展示、置灰样式、混合组 `+%1 kept` 与 tooltip；
  - 降序 Size 排序时可清理项始终排在纯保留项与 `Unknown` 之前；
  - 初次加载后表头排序指示为第 1 列降序，代理第 0 行为最大可清理组；
  - `Total Reclaimable` 与确认框严格不包含任何保留项体积；
  - 底部状态栏在 `partial` 扫描时显示具体计数，且 `retranslate_ui` 刷新正确；
  - 所有新 `reason_code` 均有译文。
- **构建与 Lint**：`./scripts/build_atbsys.sh` 成功编译新 helper；`conda run -n ATBCmder ruff check src` 通过；31 语言 `.po`/`.mo` 同步编译无缺失。
