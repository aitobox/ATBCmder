# Spec: fix(search) — 修复搜索框按回车双重事件触发导致搜索立即中止

**Issue**: #95  
**Branch**: `agent/issue-95-fix-search-enter-double-trigger`  
**Priority**: High / Bug

---

## Root Cause

`SearchDialog.__init__` 中同时存在两个触发路径：
1. `self.search_btn.setDefault(True)` — 将"开始搜索/停止搜索"按钮设为 QDialog 的默认按钮
2. `pattern_input / path_input / content_input` 的 `returnPressed` 信号连接到 `_trigger_enter_search()`

按下 Enter 键时触发顺序：
- **事件1**: `returnPressed` → `_trigger_enter_search()` → `_start_default_search()` → `_is_searching = True`
- **事件2**: QDialog 键处理识别 Enter，触发默认按钮 `clicked` → `_on_search_btn_clicked()` → 检测 `_is_searching==True` → `_stop_search()`

结果：搜索在毫秒内被取消，显示 0 个文件。

---

## Fix Design

**最小侵入性修复**：移除 `self.search_btn.setDefault(True)` 这一行。

理由：
- Enter 键启动搜索的路径已由各输入框的 `returnPressed` 信号处理（`_trigger_enter_search`），该方法已有 `if not self._is_searching` 保护
- 鼠标点击按钮的路径（`_on_search_btn_clicked`）保持不变，仍支持 Start 和 Stop
- 无需修改 `_on_search_btn_clicked` 逻辑
- `setAutoDefault(False)` 也要显式设置，防止按钮在获得焦点时被 Enter 激活

**最终修改（search_dlg.py）**：
```python
# 修改前（第170行）:
self.search_btn.setDefault(True)

# 修改后:
self.search_btn.setDefault(False)
self.search_btn.setAutoDefault(False)
```

---

## Edge Cases Covered

| 场景 | 行为 |
|------|------|
| 输入框 Enter — 未搜索 | `returnPressed` → `_trigger_enter_search` → `_start_default_search` ✅ |
| 输入框 Enter — 已搜索 | `returnPressed` → `_trigger_enter_search` → `if not _is_searching` → 忽略 ✅ |
| 鼠标点击按钮 — 未搜索 | `clicked` → `_on_search_btn_clicked` → `_start_default_search` ✅ |
| 鼠标点击按钮 — 已搜索 | `clicked` → `_on_search_btn_clicked` → `_stop_search` ✅ |
| Escape 键停止 | `keyPressEvent` 处理 Escape → `_stop_search` ✅ |
| 三个输入框统一 | pattern_input / path_input / content_input 均连接 `_trigger_enter_search` ✅ |

---

## Affected Files

- `src/atbcmder/ui/search_dlg.py` — 移除 `setDefault(True)`，加 `setAutoDefault(False)`
- `tests/ui/test_search_dlg.py` — 新增回归测试：Enter 键触发搜索，不触发 stop

---

## Test Strategy (TDD)

1. 先写测试 `test_enter_key_starts_search_not_stops` — 验证按 Enter 后 `_is_searching` 为 True 且 `_stop_search` 未被调用
2. 运行测试 → 预期 FAIL（复现 bug）
3. 应用修复（移除 setDefault）
4. 运行测试 → 预期 PASS
5. 运行全套测试确认无回归
