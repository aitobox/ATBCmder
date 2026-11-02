# Plan: fix(search) #95 — 修复搜索框按回车双重事件导致搜索立即中止

**Branch**: `agent/issue-95-fix-search-enter-double-trigger`

## Tasks

### Task 1: 写回归测试（TDD — 先红后绿）
**File**: `tests/ui/test_search_dlg.py`  
**Action**: 在文件末尾追加3个测试函数

```
test_enter_key_on_pattern_input_starts_search_not_stops
test_enter_key_on_path_input_starts_search
test_enter_key_on_content_input_starts_search
```

每个测试：
- monkeypatch `_start_default_search` 和 `_stop_search`，记录调用
- 使用 `QTest.keyClick` 或直接 `emit()` returnPressed
- 断言 start 调用了1次，stop 调用了0次

**Verify RED**: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ui/test_search_dlg.py::test_enter_key_on_pattern_input_starts_search_not_stops -v`

### Task 2: 应用修复
**File**: `src/atbcmder/ui/search_dlg.py`  
**Action**: 将第170行 `self.search_btn.setDefault(True)` 改为：
```python
self.search_btn.setDefault(False)
self.search_btn.setAutoDefault(False)
```

### Task 3: 验证测试 GREEN
**Command**: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ui/test_search_dlg.py -v`

### Task 4: 运行全套测试，确认无回归
**Command**: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -x --tb=short -q`

### Task 5: Git commit
```bash
git add src/atbcmder/ui/search_dlg.py tests/ui/test_search_dlg.py
git commit -m "fix(#95): remove setDefault(True) to prevent Enter key double-trigger aborting search"
```
