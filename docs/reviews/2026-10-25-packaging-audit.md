# Mole 移植更新后的 macOS 打包审计

日期：2026-10-25。范围包括本地 Nuitka、DMG、App Store 构建，CI 单架构构建与 Universal PKG 签名、工作流生成器、版本管理，以及新增确认计划在沙盒内的存储。修正基于 PR #80，已合并 `main@fa12f372` 的焦点、菜单图标与此前 CSV/i18n 更新。

## 结论与版本策略

需要更新打包策略，同时准备 **2.4.2** 补丁版本。仓库已存在 2.4.1 标签，本次不复用旧版本；20 处受版本管理器管理的字段已同步，九种语言的发布说明已整理。本次只更新 PR，不创建标签、不发布安装包或提交 App Store。

继续支持 macOS 12，保留 Nuitka **4.2.2** 和 AppKit 强制链接参数。桥接模块语言最低版本仍为 Go 1.25；发布编译器统一固定到 `.go-version` 中的 **1.26.10**。macOS 的 PySide6 依赖统一为 **>=6.8,<6.10**，非 macOS 的现有依赖选择保持兼容。

选择依据：

- [Go 1.25 发布说明](https://go.dev/doc/go1.25#darwin)规定最低 macOS 12；[Go 1.26 发布说明](https://go.dev/doc/go1.26#darwin)说明 1.26 是最后支持 macOS 12 的系列，1.27 起要求 macOS 13。
- [Go 工具链选择](https://go.dev/doc/toolchain)支持指定确切的 GOTOOLCHAIN；不依赖开发机安装的 Go 恰好适合发布。
- [cgo 文档](https://pkg.go.dev/cmd/cgo)说明交叉编译默认关闭 cgo。我们的 Mach CPU 探针以 `darwin && cgo` 为条件，Intel helper 必须显式启用。
- [Qt 6.9 支持平台](https://doc.qt.io/archives/qt-6.9/supported-platforms.html)覆盖 macOS 12；[Qt 6.10 支持平台](https://doc.qt.io/qt-6.10/supported-platforms.html)从 macOS 13 开始。只修改 Info.plist 无法降低二进制本身的系统要求。

## 已发现并修正的问题

| 问题 | 修正及影响 |
| --- | --- |
| 工作流生成器仍生成 Go 1.22，重建工作流会撤销桥接代码所需的版本升级 | 四个工作流与生成器共同读取 `.go-version`。 |
| 各入口直接使用本机 Go；仅设置 deployment 环境变量可能复用较新系统目标的 cgo 缓存 | 共用 `build_atbsys_bridge.py`，固定 GOTOOLCHAIN，显式设置 CGO、SDK、架构及编译/链接的最低系统参数。 |
| Intel 交叉构建默认禁用 cgo，原生 CPU 采样实现可能不被编入 | ARM64、x86_64 均 `CGO_ENABLED=1`，检查构建元数据及 Mach-O。 |
| ARM64 未限制 Qt 版本，可能生成标称 macOS 12、实际需要 13 的包 | 两种 macOS 架构统一 Qt 上限；Nuitka 前检查实际 Python 环境，不仅检查依赖声明。 |
| 打包时回退到用户目录中旧 helper，或 helper 编译失败后仍报告成功 | 每次从当前源代码构建；失败立即停止，不再使用旧二进制替代。 |
| 本地 helper 脚本先删除旧文件，再尝试编译 | 临时构建、验证后原子替换；失败保留之前可用的 helper。 |
| Universal 组装可能掩盖缺少一个 helper 切片 | Store 封装前核验 helper 的完整架构集合和各切片最低 OS；缺少 Intel 或 ARM64 时拒绝继续。 |
| 无标签的 Store CI 把应用版本改写成硬编码 1.8.0 | 共用 `package_metadata.py`，以 pyproject 为准，标签必须匹配；封装前校验已编译 app 的版本。 |
| 本地构建号硬编码为 1/2，标签没有传到部分 CI 阶段 | 统一正整数构建号策略；完整 Git 历史计数为默认值，支持显式覆盖，浅克隆需要补齐历史或显式指定。编译和 PKG 阶段同步 RELEASE_TAG。 |
| 版本管理器可能把 Nuitka 的动态版本引用替换为字面量 | 版本管理器只修改 APP_VERSION 默认字段，保留运行时元数据引用。 |
| Store 清理输出目录重复拼接绝对路径且未引用，可能遗留旧产物 | 正确引用绝对输出目录，覆盖路径带空格的重建场景。 |
| 本地 DMG 忽略命令行架构，公证拒绝后仍返回成功 | 正确解析架构及拒绝未知参数；公证失败使构建失败。 |
| Store CI 吞掉 codesign、pkgutil 错误，仍可能产出无效 PKG | 签名和验签错误直接退出，最终执行深度严格验签，失败时不运行 productbuild。 |
| 新确认计划写入真实 HOME 的 .config/.cache，可能被沙盒拒绝 | QProcess 显式传递容器内的 ATBSYS_PLAN_HOME；仅改变计划文件的位置。真实 HOME、白名单和删除边界保持一致，执行仍核验计划所属 HOME。 |

计划目录仍限制私有权限并拒绝符号链接重定向；不能通过更换存储目录扩大删除范围。普通 CLI 默认路径保持原行为。真实 HOME 的白名单不可读取时仍拒绝危险操作，不会退化为忽略排除项。

## 验证

新增测试位于 `tests/codereview/20261025_packaging/`。关键问题先用失败用例复现，再修正并复跑，包括旧 helper 丢失、版本错配、较新 Qt 被错误打包、架构参数忽略、公证拒绝仍成功，以及真实 HOME 只读时计划保存失败。

实际构建了 ARM64、x86_64 和 Universal helper，检查两种切片均启用 CGO、使用 Go 1.26 且最低系统为 12.0。原生执行新的清理计划协议；用临时 app 对真实 helper 做 ad-hoc 沙盒继承签名并验签。模拟签名失败时确认不会调用 productbuild。所有清理和卸载执行仅涉及测试临时目录及假应用。

开发 Conda 环境实际安装 Qt 6.11.1，未修改共享环境；使用隔离环境安装 Qt **6.9.3** 验证发布依赖，并运行全库回归。现有开发环境如需面向 macOS 12 打包，应先在打包环境运行 `python -m pip install -e .` 应用依赖约束。

| 验证 | 结果 |
| --- | --- |
| 打包、版本、生成器、CI 入口和真实 helper 产物专项 | **74 passed**（10.37 秒） |
| Go 1.26.10 全包 `go test -race ./...` 与 `go vet ./...` | 通过 |
| Go 1.26.10 全包 race + 原审计 overlay（状态、卸载、快照边界） | 通过，`-count=1 -timeout=90s` |
| ARM64 / Intel / Universal 实际 helper 构建、Mach-O、原生执行、临时签名及失败中止 | 专项测试通过；两个切片均为 CGO=1、minos 12.0 |
| 九个修改的 shell 入口 `bash -n`、`git diff --check` | 通过 |
| 版本管理器 `--show` | 20 个目标全部为 2.4.2 |
| Qt 6.9.3 环境的全库 `pytest tests/ -q --tb=short` | **3068 passed, 7 skipped, 3 failed**（755.89 秒） |
| 全库三个失败在未修改 `main@fa12f372` 与当前分支单独复现 | 两边均为相同三项失败；没有认定全库全绿 |

三个基线失败：

- `tests/test_macos_xattr.py::test_is_network_filesystem_real_or_mock_darwin`：本机 `/Volumes/NASPool` 存在，但当前并非网络挂载。
- `tests/test_options_system_status_capsule.py::test_main_window_set_status_widget_visible`：offscreen 模式中状态胶囊的可见性断言失败。
- `tests/test_paywall_dialog.py::test_main_window_toolbar_badge_position_and_click`：offscreen 模式中许可徽章的可见性断言失败。

全库运行期间补充的架构/公证及计划消费用例已通过最后一次 74 项专项回归覆盖。未改写或屏蔽上述三项基线断言。

## 验证边界

本次没有执行完整 Nuitka 应用编译、使用发布证书签名、Apple 在线公证、Transporter 上传或发布 Release。临时 helper 签名验证的是二进制/entitlements 兼容性，不能替代实际 App Store 沙盒应用的运行验收。macOS 12 真机、Intel 真机及已签完整包仍应在发布流水线验收；Mach-O 最低系统检查不等于运行矩阵验证。
