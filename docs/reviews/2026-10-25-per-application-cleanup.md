# 按应用细分垃圾清理：实现与验证

日期：2026-10-25。基于 `main@7708f30a`，参考 Mole `a1ba2fb477bc7b319dc8f62063cf65ee316fa078`。对应[实施前设计](../superpowers/specs/2026-10-25-per-application-cleanup-design.md)。

## 使用行为

系统清理现在可以按“应用 → 类别 → 具体路径”查看、取消或选择缓存和日志，也可切换为按类别分组。搜索、排序、切换分组和切换语言保持同一组项目选择；搜索不会取消隐藏项目。父节点选择只作用于可清理的后代，不能解除运行状态、权限或白名单保护。

运行中、状态未知、不可访问和受保护的项目保留在结果里并显示原因。未测量的文件及其分组显示“未知”；确认框与总计只计算已选可执行项目。硬链接和可识别的完全共享 APFS 克隆使用共享贡献标识，避免跨应用重复相加；显示的空间仍是估算，不承诺独占物理回收量。

新增 11 个界面消息，补齐现有 31 个语言目录及编译后的 MO；原有译文保持不变。

![中文界面预览，使用演示路径和模拟扫描结果](per-application-cleanup/preview-zh_CN.png)

## 清理范围

保留原有八类清理入口，并加入编译在 helper 内的应用专用规则，无外部规则文件或运行时 Bash 依赖。

| 应用 / 范围 | 首版覆盖 |
| --- | --- |
| VS Code、Cursor | Cache、Code Cache、GPUCache、日志、CachedData；扩展安装包缓存默认不选 |
| Zed | Node 下载缓存 |
| Slack、Discord、Teams、Claude、ChatGPT、Notion | 明确的缓存、网页缓存和日志叶子 |
| 微信、企业微信、飞书 | 已审计的容器缓存、日志和网页缓存；微信 WMPF 缓存默认不选 |
| Chrome、Edge、Brave、Firefox | 各 profile 的明确缓存叶子，保留账号与 profile 根 |
| UUID 应用容器 | 核对 MCMMetadataIdentifier 后，仅继承已支持应用的具体叶子规则 |
| 通用缓存 | 既有安全范围内可单列 Cache、Code Cache、GPUCache、logs，与数据库兄弟项分开审核 |

应用归属通过 bundle ID、明确别名和轻量 plist 元数据确定，不递归统计所有已安装应用。支持传统 macOS bundle、扁平 iOS 移植应用和 App Store Wrapper。运行进程的元数据也参与识别，因此改名或移出 Applications 的应用仍受保护。同名但不同 bundle ID 的应用单独分组。

共享 CodeBuddy / WorkBuddy 缓存单列，无法确认所有者均空闲时保留。未识别缓存按原有通用安全策略处理。没有自动清理任意应用数据目录，也没有添加 Service Worker CacheStorage / ScriptCache、聊天记录、附件、账号库、离线媒体和模型数据的广泛删除规则。

## 协议与删除保护

- 扫描协议 v2 增加逐项结果、应用身份、规则标识、资格和原因码、扫描完整性及空间贡献。旧类别摘要继续保留；默认安全类别中不夹带需要主动选择的警告项。
- Qt bridge 先发送兼容类别信号，再发送完整结果，避免 PySide 的列表复制让旧信号覆盖新界面。
- 新应用路径必须携带当前 v2 审核计划；执行再次校验 HOME、有效期、规则、应用身份、白名单和快照，不接受无计划或旧计划为新路径授权。
- 扫描前后及执行时检查应用进程；每 128 个删除项再次检查运行状态和访问边界。文件删除仍逐一核验身份和祖先，并使用已验证的目录句柄。
- 内容审核在删除前完成；周期活动检查不再重读本轮已经删除的文件，避免大目录在删到一半时误报失败。
- SQLite/WAL/SHM、模型文件和明确的离线媒体存储保留。符号链接、重定向、规则变化、无法完整审核和进程探针失败均不扩大删除范围。
- 单候选 25000 节点、执行计划 512 候选 / 24 MiB 快照预算、结果 4096 项和扫描 90 秒预算。达到预算时不授权未完成审核的候选。

外部应用随时可能启动，周期检查不等于与第三方进程建立原子互斥；发现启动后停止后续删除。App Sandbox 授权和 Full Disk Access 仍按原有机制处理，不提升权限或强制结束应用。

## 验证

新增回归位于 `tests/codereview/20261025_app_cleaning/`，缺口先用失败用例复现，再实现和复跑。覆盖独立选择、重分组、搜索、翻译、白名单、零字节项、重复 ID、同名应用、完整 bridge 信号、权限失败、UUID 归属、数据库兄弟项、浏览器账号保护、共享所有者、进程未知、改名应用、扫描后启动、扁平应用、进程参数换行、计划规则变化、扫描预算、长目录周期检查及扫描取消。

| 检查 | 结果 |
| --- | --- |
| 全库回归，Qt 6.9.3 | 3097 passed、7 skipped、3 failed，589.10 秒 |
| 最终清理 / schema / 安全 / 打包专项 | 107 passed，48.06 秒 |
| Go 1.26.10 全包 race、vet；Go 1.25 最低语言版本构建 | 通过 |
| 31 语言相关额外回归 | 10 passed；逐项新译文及 MO 覆盖也在功能专项中检查 |
| 开发 helper | `scripts/build_atbsys.sh` 成功构建并原子更新开发副本和用户安装副本 |
| 版本一致性 | 20 个目标均为 2.4.2；未创建标签或发布版本 |

全库回归后增加的真实空闲应用、扁平 bundle、进程换行、大目录清理及未知分组大小修正，由最终专项与 Go 检查覆盖。没有把全库结果认定为全绿。三项失败与此前主分支确认的环境基线一致：

- `tests/test_macos_xattr.py::test_is_network_filesystem_real_or_mock_darwin`：本机存在 `/Volumes/NASPool`，但不是网络挂载。
- `tests/test_options_system_status_capsule.py::test_main_window_set_status_widget_visible`：offscreen 的可见性断言。
- `tests/test_paywall_dialog.py::test_main_window_toolbar_badge_position_and_click`：offscreen 的可见性断言。

## 打包与验收边界

现有打包专项从当前源码实际构建 ARM64、Intel 和 Universal helper，并检查 CGO、Go 工具链、Mach-O 最低系统和临时签名。继续使用 Go 1.26.10、CGO=1、macOS 12.0 与 Qt 6.9.3 验证环境；无需新增运行依赖或修改 Nuitka 的资源收集策略。

没有执行完整 Nuitka 应用编译、发布证书签名、Apple 在线公证、Transporter 上传或 Release 发布。完整签名包的真实沙盒授权与 macOS 12 / Intel 真机运行仍应在发布流水线验收。所有清理执行仅涉及临时 HOME 和假应用，没有清理真实用户数据。

## 审查中修正的问题

首次独立审查指出同名应用合并、改名应用漏检和 glob 隐藏权限错误，均已复现并修正。后续真实进程验证补齐扁平 bundle 和多行参数处理；实际删除测试补齐长目录周期检查。独立审查没有给出最终复审结论，本记录不把专项通过等同于独立批准。

2026-10-26 补充：[x86 CI 扫描测试修正](2026-10-26-clean-scan-ci.md)，隔离分类测试对宿主机活动状态的依赖，公开入口继续使用真实探针。
