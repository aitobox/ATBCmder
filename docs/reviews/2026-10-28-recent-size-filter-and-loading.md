# 最近修改大小过滤与目录加载竞态

最近修改对话框新增默认关闭的“忽略小于以下大小的文件”：1 KB、1 MB、10 MB 或自定义 B/KB/MB/GB，支持三位小数。按逻辑文件大小比较，1 KB 为 1024 字节，等于阈值保留，换算为整字节时向上取整。条件在当前窗口保留，关闭后恢复默认值。

小文件不出现在文件结果中，也不通过其修改时间使父目录匹配。目录自身修改时间仍可独立命中，完整目录占用仍包含全部内容，包括被忽略文件、旧文件与深层内容。Spotlight 先用大小条件缩小候选，再按真实文件信息验证；完整补扫使用相同规则。仅查找文件时，忽略的小文件也省去占用计量；查找目录时仍需遍历全部内容以保证完整占用。

后端增加非负 64 位参数 `--min-file-bytes`，0 表示关闭。自定义无效输入禁用查找并显示本地化提示，运行时切换语言保留阈值。

## 排序测试超时的根因与修复

用户报告 `tests/test_sort_folder_mode.py::TestSortFolderMode::test_files_first_asc` 在等待 `not model.is_loading` 时超时。路径检查线程可以先发出 `result_ready`，随后才退出；目录加载器可能在其退出前就发布全部行。原逻辑根据 `_isdir_checkers` 是否为空来清除加载标志，该列表还包含正在退出的检查线程，因而标志未被清除，线程清理后也不会再更新它。

修复记录最新导航尚未返回的路径检查令牌。接受当前检查结果后解除等待；已交付目录结果即可结束加载，不受检查线程退出先后影响。若较旧目录结果到达时仍在等待新导航的检查结果，则保留加载状态。原用例的等待上限维持 10 秒。

新增两个真实工作线程回归用例，用事件闩锁确定性控制交付与退出顺序：

- `test_loaded_directory_finishes_while_path_checker_retires`：目录行已发布、检查线程仍在退出时，应结束加载并允许“文件优先”排序。
- `test_old_directory_result_keeps_new_navigation_loading`：旧目录结果不结束较新导航的等待，最新目录结果交付后正常结束加载。

两个用例在修复前均稳定失败，修复后通过。

## 专项验证

- 最近修改与国际化组合：65 项通过，其中最近修改 28 项。覆盖预设、自定义、空白输入、禁用开关、向上取整、超 2 GiB 阈值、31 种语言及运行时切换。
- 排序、文件系统模型、导航、路径切换和 I/O 工作池：38 项通过。
- 原失败用例及两个强制竞态用例在 20 个独立测试进程中全部通过，共 60 次执行。
- Go 全量、`go test -race ./cmd/recent`、`go vet ./...` 通过。覆盖阈值边界、完整目录大小、小文件不触发父目录、目录自身时间、稀疏大文件、缩小的候选清理和 Spotlight 条件。
- macOS arm64 后端通过项目构建脚本重建，Windows/Linux amd64 交叉构建通过。
- 真实后端验证：1023 字节文件被忽略，1024 字节文件保留，父目录完整占用为 2047 字节，跳过数量为 1。
- 真实 Spotlight 验证：大小条件减少文件候选，并保留目录候选；未依赖应用缓存。
- 明暗 Fusion 主题在 720×560 窗口检查通过；键盘操作和德语、法语、英语数字格式均可正确输入和换算。
- 字符串提取 3379 条、0 警告；31 组 PO/MO 已更新并验证。

## 全量回归

包含两项改动的 `QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m pytest tests/ -q`：3144 项通过、3 项跳过、2 项失败，用时 636.98 秒。用户报告的排序用例及两个新增竞态回归均通过。

两项失败均为离屏模式下的界面可见性断言，在改动前的基线中同样失败（见 [基线验证记录](2026-10-28-recent-changes-spotlight.md)）：

- `tests/test_options_system_status_capsule.py::test_main_window_set_status_widget_visible`
- `tests/test_paywall_dialog.py::test_main_window_toolbar_badge_position_and_click`

本轮日志：`/tmp/atbcmder-minimum-size-and-loading-full-pytest.log`；原失败用例和强制竞态的重复测试日志：`/tmp/atbcmder-loading-repeated.log`。
