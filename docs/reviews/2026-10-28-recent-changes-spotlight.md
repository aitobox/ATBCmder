# 最近修改查询：Spotlight 改造验证

实现每次重新查询、不建立应用缓存的两阶段搜索：macOS Spotlight 提前展示经文件系统校验的候选，随后完整补扫。目录未知大小与已知数值零分开表示，原地更新、排序和移除均以路径保持行身份。修改匹配仅归到直接父目录，完整目录大小沿用既有磁盘计量。

设计与协议见 [最近修改查询设计](../wiki/design/recent_changes_spotlight.md)。

## 专项验证

- 最近修改功能：`tests/test_recent_changes.py`，22 项通过。
- 最近修改与国际化相关组合：59 项通过；覆盖 31 个翻译目录及运行时语言切换，待统计状态和选中项保持正常。
- 系统工具、桥接、数据结构和打包相关组合：64 项通过。
- Go：`GOTOOLCHAIN=go1.26.10 go test ./...`、`go test -race ./cmd/recent`、`go vet ./...` 通过。
- macOS arm64 开发后端通过项目打包构建脚本重建；Windows、Linux amd64 后端交叉构建通过。
- 字符串提取：3367 条，0 警告；所有 31 种语言的 PO/MO 已同步，保留无关条目。
- 真实 macOS 链路：后端、异步桥接和可见对话框依次经过 Spotlight、完整扫描；观察到目录未知大小随后变成完整大小，最终 12 项路径不重复，摘要与界面数量一致。
- Qt `QAbstractItemModelTester` 严格检查、所有列双向排序、过滤、更新与删除、键盘导航、Fusion 明暗主题均已验证。

独立审查复现的三处问题均已修复，并有失败后转绿的 Go 回归测试：目录尚未枚举就失去权限时保留未知大小；其他目录权限错误不再使已删除候选残留；候选文件变成目录时正确更新分类计数。复审另验证了祖先目录被符号链接替换时清理后代候选，以及首次读取前取消时保持未知大小。

## 大量结果

同一台机器、离屏 Fusion 可见窗口、每批 512 项，仅测界面插入和更新，不含文件扫描。5 万项已知/未知大小混合结果插入约 1.89 秒，单批最长 30.9 毫秒；5 万次原地更新约 2.74 秒，单批最长 46.7 毫秒，最终仍为 5 万条唯一结果。

平面结果使用 `QTableView`，避免树形视图重复遍历行层级。此测量不是文件系统搜索总耗时承诺；完整补扫仍受目录规模和磁盘访问速度影响。

## 全量运行与未通过项

`QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m pytest tests/ -q`：3133 项通过，3 项跳过，5 项失败，用时 968.97 秒。本次功能的 22 项测试在全量运行和专项重跑中均通过。

四项在未修改的 `85b8b57e` 基线副本中也失败：

- `tests/codereview/20261025_app_cleaning/test_app_cleaning.py::test_application_starting_after_scan_is_kept_at_execution`：应用身份探测返回 `app_unknown`，用例预期可清理。
- `tests/codereview/20261025_app_cleaning/test_app_cleaning.py::test_known_idle_app_can_actually_be_selected_with_real_process_probe`：同样返回 `app_unknown`。
- `tests/test_options_system_status_capsule.py::test_main_window_set_status_widget_visible`：离屏模式下状态控件可见性断言失败。
- `tests/test_paywall_dialog.py::test_main_window_toolbar_badge_position_and_click`：离屏模式下许可徽标可见性断言失败。

另有 `tests/test_fs_model.py::test_flat_model_streams_batches` 在全量运行失败；当前工作区单独重跑通过（1.18 秒），基线副本单独运行也通过。本次没有修改平面目录加载代码。

相关日志：`/tmp/atbcmder-spotlight-full-pytest.log`、`/tmp/atbcmder-spotlight-baseline-tests.log`、`/tmp/atbcmder-spotlight-baseline-ui.log`、`/tmp/atbcmder-spotlight-flat-isolated.log`。
