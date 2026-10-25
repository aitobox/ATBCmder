# 按应用细分垃圾清理：源码对照与实现设计

日期：2026-10-25。状态：首版已实现，详见[实现与验证记录](../../reviews/2026-10-25-per-application-cleanup.md)。本文保留实施前的源码对照与设计依据；图标、独立 profile 标签和更多应用规则仍属于后续扩展。

## 目标与对照版本

让用户能够选择某个应用及其具体缓存、日志或临时文件，并了解哪些项目因运行状态、权限或数据保护而保留。继续使用“扫描 → 勾选 → 确认 → 校验原计划 → 执行”的流程。

- ATBCmder 基线：`main@7708f30a`，版本 2.4.2。
- 本地 `3rd/Mole` 工作目录：`db704956981f7c1c6d2b4b51ad13eafd9fef3b79`。
- 经 `git ls-remote origin HEAD` 和只读 fetch 核对，上游最新提交：`a1ba2fb477bc7b319dc8f62063cf65ee316fa078`（2026-10-25 06:01:38 UTC）。fetch 只更新 Git 对象/引用，没有切换 vendor 工作目录。
- 本设计参考最新提交的文件内容；下方上游链接固定到该提交，便于之后复核。

## 已确认的缺口

| 层次 | 当前行为 | 缺失能力 |
| --- | --- | --- |
| Go 扫描 | `candidatePaths()` 返回八类路径；普通缓存主要检查 `Library/Caches` 和 `.cache` 的直接子项 | Application Support、应用容器、多 profile 等专用缓存路径不完整；没有应用身份和规则来源 |
| JSON / Python schema | `CleanCategory` 包含类别、路径列表与 path_bytes | 没有逐项的应用、缓存种类、是否可选及保留原因 |
| UI | `CleanPanel` 一行一个类别，选择后提交整个类别的路径列表 | 无法单独取消某个应用、某个 profile 或某个缓存路径 |
| 安全与报告 | 已有白名单、私有审核计划、快照、SQLite 保护和删除前复查；部分候选直接被跳过 | 用户无法区分“没有垃圾”和“应用运行中 / 不可访问 / 状态未知 / 内容受保护” |

现有安全执行能力可以复用，无须另建一套绕过计划的删除入口。

### 临时目录验证

用当前源码、Go 1.26.10 编译临时 helper，只执行 `clean --dry-run --json --home <临时目录>`。临时目录中创建以下文件：

| 测试路径 | 当前扫描结果 |
| --- | --- |
| `Library/Caches/org.atbaudit.disposable/test-cache` | 发现所属缓存候选 |
| `Library/Application Support/Code/Cache/test-cache` | 未发现 |
| `Library/Application Support/Slack/Cache/test-cache` | 未发现 |
| `Library/Containers/com.tencent.xinWeChat/Data/Documents/app_data/log/test.log` | 未发现 |
| `Library/Caches/org.atbaudit.mixed/Cache/test-cache`，旁边存在 `state.sqlite` | 整个父候选被保护，没有单列其中可清理子项 |

返回八个类别和有效 plan_id；全部测试文件仍然存在。没有扫描或清理真实用户的应用数据。最后一项说明：粒度过粗也会让本可分开的缓存与受保护数据库一起消失在结果中，不能靠放宽数据库保护解决。

## Mole 的实现依据

Mole 的主要依据是“应用专用路径 + 通用容器扫描 + 所有者/文件保护”，不能简单从文件夹名称推断哪些内容可删。其命令行按应用标签报告缓存，不等于已有可直接复用的 Qt 应用选择模型。

| 上游代码 | 可移植的行为 |
| --- | --- |
| [app_caches.sh：clean_code_editors](https://github.com/tw93/Mole/blob/a1ba2fb477bc7b319dc8f62063cf65ee316fa078/lib/clean/app_caches.sh#L443) | VS Code、Cursor、Zed 等的缓存、日志和特定 webview 路径 |
| [app_caches.sh：clean_wechat_container_caches](https://github.com/tw93/Mole/blob/a1ba2fb477bc7b319dc8f62063cf65ee316fa078/lib/clean/app_caches.sh#L853) | 微信/企业微信容器的具体日志与可再生成缓存，保留聊天、账号及收到的文件 |
| [app_caches.sh：clean_communication_apps](https://github.com/tw93/Mole/blob/a1ba2fb477bc7b319dc8f62063cf65ee316fa078/lib/clean/app_caches.sh#L915) | Slack、Discord、Teams、飞书等专用路径 |
| [user.sh：process_container_cache](https://github.com/tw93/Mole/blob/a1ba2fb477bc7b319dc8f62063cf65ee316fa078/lib/clean/user.sh#L1336) | 在 `Data/Library/Caches` 下逐项检查白名单、链接、特殊缓存与扫描预算 |
| [user.sh：clean_browsers](https://github.com/tw93/Mole/blob/a1ba2fb477bc7b319dc8f62063cf65ee316fa078/lib/clean/user.sh#L1973) | 浏览器多 profile、Code Cache / GPUCache 等明确路径，保护扩展 ScriptCache 等状态 |
| [base.sh：mole_safe_clean_app_cache](https://github.com/tw93/Mole/blob/a1ba2fb477bc7b319dc8f62063cf65ee316fa078/lib/core/base.sh#L1831) | 指定真实所有者，测量后及删除点再次检查进程；不能拿通用进程名 Electron 当所有者 |
| [app_caches.sh：共享 CodeBuddy 保护](https://github.com/tw93/Mole/blob/a1ba2fb477bc7b319dc8f62063cf65ee316fa078/lib/clean/app_caches.sh#L437) | CodeBuddy/WorkBuddy 共用缓存需要检查所有相关应用，不能只看一个编辑器是否退出 |
| [app_caches.sh：媒体播放器](https://github.com/tw93/Mole/blob/a1ba2fb477bc7b319dc8f62063cf65ee316fa078/lib/clean/app_caches.sh#L1755) | Spotify 等的离线内容不能仅凭路径含 Cache 就授权删除 |

相较本地 vendor 快照，上游最新代码在 VS Code、Slack、Teams 等处增加了命名所有者保护，并补充了共享缓存和删除点身份复核。新功能应以最新保护语义实现。

## 推荐实现

### 1. 先建立统一的逐项结果

增加 `CleanItem`，作为 UI 勾选和审核计划之间的唯一选择对象。建议包含：

- `id`：扫描内稳定的项目标识，不能依赖翻译后的名称。
- `rule_id`、`app_id`、`owners`：规则和应用身份；共享项可有多个所有者。
- `app_name`、`app_path`、`icon_path`：仅供显示，不能赋予删除权限。
- `kind`、`profile`、`path`：缓存/日志/临时文件、profile 标签及具体审核路径。
- `size_bytes`、`size_known`、`items`：估算大小是否有效，不能把不可读取显示成 0 B。
- `eligibility`、`reason_code`、`risk`、`selected`：是否可选、阻止原因、风险及默认选择。

`CleanScanResult` 增加协议版本、items、扫描完整性及结构化保留/失败报告。旧 `categories/paths/path_bytes` 可由同一批 items 生成作为兼容摘要，不能独立再扫描一遍。现有大类视图和新增应用视图共享相同的 item 选择集合。

桥接层需保留完整扫描结果；目前 `clean_scan_completed(list[CleanCategory])` 会丢失应用与报告信息。可增加完整结果信号，同时保留旧信号供过渡期调用方使用。

初期保留扫描结束输出单个 JSON 的约定；若以后增加扫描进度流，需要明确的消息分帧，不能直接向当前 `json.loads(buffer)` 协议混入 NDJSON 进度。

### 2. 在 Go 内实现可审计规则目录

建议文件分工：

- `cmd/clean/rules.go`：通用缓存和旧类别的规则注册、优先级、路径去重。
- `cmd/clean/app_rules.go`：按应用定义的具体路径、kind、风险、保护项、进程策略及上游出处。
- `cmd/clean/app_scan.go`：候选展开、应用分组、profile 发现、预算与扫描结果。
- `internal/appmeta/`：读取应用身份及 plist 元数据，供 clean 与 uninstall 共用。
- `cmd/clean/clean.go`：编排扫描/计划/执行，继续使用现有 safety 和 diskusage。

规则先用编译进 Go 的结构体定义，避免运行时解析 Mole Bash、执行 shell 或新增需要 Nuitka 收集的外部规则文件。每条规则记录上游提交、函数和至少一份保护/清理 fixture，后续同步 Mole 时可逐条核对。

应用识别优先使用 Info.plist 的 bundle ID；缓存别名由明确规则映射。UUID 容器需要读取其归属元数据，不能把 UUID 当作 bundle ID。同名应用、多个安装副本、共享目录均需保留明确身份。

不要直接调用当前 `uninstall.ListApps/ReadAppBundle` 获取显示名称：该路径还会递归计算整个 app 的大小并查询安装日期，容易把垃圾扫描变成所有应用的全量磁盘扫描。应提取有大小/超时限制的元数据读取，避免 clean 依赖卸载的删除语义。

没有安装元数据不等于已经卸载。归属不明的通用缓存保留为“未识别缓存”，显示实际路径；共享缓存单列，不能重复分配给几个应用或按名称相似度自动归属。

### 3. 使用分层应用视图

推荐 `QTreeView + QAbstractItemModel`，按“应用 → 清理种类 → 审核路径”显示，不一次展开所有文件。支持应用名称/路径搜索、按大小排序，以及已有类别视图。

以下为结构示意，大小由扫描结果填入：

```text
应用                   清理项目                  大小        状态
微信                   日志                      …          可选择
                       小程序可再生成缓存          …          需单独确认
                       网页缓存 / profile A       …          应用运行中，保留
Visual Studio Code     程序缓存                  …          可选择
                       下载的扩展安装包缓存        …          可选择
                       日志                      …          可选择
共享缓存               CodeBuddy / WorkBuddy     …          默认不选
未识别缓存             实际缓存目录               …          按现有安全规则判断
系统与其他             废纸篓、工具链等            …          保留现有分类
```

父节点三态复选框只影响可选择的后代，不能解锁因权限、运行状态或保护规则被禁用的项。切换视图、排序、搜索和语言不能丢失用户取消的选择；“全选”与“仅选择搜索结果”需要明确区分。

应用名称和路径按普通文本显示；新界面字符串使用 tr、安全占位符及 retranslate_ui，并同步现有 31 种语言。品牌名、用户目录名称不依赖翻译来建立项目身份。

### 4. 扩展审核计划，保留现有执行接口

继续通过 `--plan-id` 和用户选择的审核路径执行，无须增加“按名称清理整个应用”的危险入口。item ID 用于 UI 状态；提交时只能映射到当前计划中已批准的 path。

当前 `validateCandidate()` 只接受八类枚举中的精确路径，专用应用规则必须同时接入扫描与删除前授权，不能只在扫描中增加新路径。计划记录 rule_id、规则版本、owners 与快照；执行时在当前内置规则中重新验证，并检查原 HOME、计划有效期、白名单、路径身份和所有者状态。

不兼容的旧计划要求重新扫描，不能把没有 rule_id 的旧快照自动升级成新路径的删除权限。继续使用容器内的 ATBSYS_PLAN_HOME，不能改变真实 HOME 的删除范围。

同一路径的多个规则合并为一个项目；专用叶子规则优先于粗粒度父目录，不能同时执行父子候选。不能删除包含未选、白名单或受保护子项的父目录。包含数据库的父目录可拆出已明确授权的缓存兄弟项，数据库保护本身保持不变。

已选大小、确认框和执行结果使用一致估算口径，考虑重叠候选及硬链接/APFS 共享，不能把各视图的小计重复相加。执行按钮按有效计划和已选可执行项目判断，不以字节数大于零代替“有选择”；无法测量的项也不能显示为确定的物理回收量。

## 必须保留的保护

1. 只允许规则明确指定的缓存叶子；禁止泛化清空 Application Support、Documents、Containers 或 Group Containers。
2. 保护聊天记录、附件、账号和登录状态、Cookies、IndexedDB、Local Storage、扩展状态、草稿、工作区、模型及离线媒体。
3. SQLite/WAL/SHM 和有数据库头的内容继续保留；不为了扩大清理结果而放宽现有保护。
4. 应用/辅助进程状态采用 idle/running/unknown。运行或未知时保留；发现、测量后及候选删除前复核，长操作周期性检查并响应取消。检测到启动即停止后续删除；不承诺对外部应用并发启动具有原子互斥能力。
5. 共享目录检查所有相关所有者；禁止将 Electron 等公共宿主名作为精确应用身份。
6. 禁止符号链接祖先/目标重定向、计划后替换和新增文件借道；继续使用目录句柄删除。
7. Service Worker CacheStorage 涉及离线内容，需要专门规则和保护测试；不能直接清空 Service Worker 根或 ScriptCache。来源/离线语义不明时保留，首版先覆盖可明确识别的普通缓存与日志。
8. 扫描超时、权限不足、安装清单不完整均输出结构化状态，不伪装成“没有垃圾”。无法完整审核的候选不授权删除；其他已完整审核的独立候选仍可显示。
9. App Store 版沿用授权与书签机制；Full Disk Access 不能替代 App Sandbox 的访问授权。不可访问项目显示具体原因，不自动申请 sudo 或强制关闭应用。

## 分批落地顺序

| 批次 | 工作 | 验收重点 |
| --- | --- | --- |
| 1：现有候选按应用细分 | 元数据读取、CleanItem、协议/schema/bridge、应用树与三态选择；先保持现有清理范围 | 同类两应用可独立取消；切换视图/语言保持选择；执行只影响选中项目 |
| 2：专用规则首批 | VS Code/Cursor、Slack/Discord/Teams、微信/企业微信、飞书、Chrome/Edge/Firefox 的明确缓存和日志 | 临时目录中原来遗漏的路径能发现；实际用户数据始终保留；运行状态保护生效 |
| 3：扩展覆盖 | ChatGPT/Claude、Notion 等已审计路径，再补设计/影音/Xcode 等；Service Worker 和共享容器另做专项 | 每条规则有上游来源与正反测试，不能用一个广泛 glob 假装支持所有应用 |
| 4：兼容与打包验收 | 全库回归、31 语言、沙盒计划与权限、双架构 helper 和现有打包检查 | 继续使用当前 Go/Qt/Nuitka 约束，不在扫描时引入额外安装依赖 |

第一批解决“能否逐应用选择”，第二批解决“是否能找到应用专用垃圾”，两者都需要完成才能达到用户期望的首个可用版本。规则目录保留扩展空间，但不承诺未知应用的所有数据都可自动判定为垃圾。

## 验证计划

- Go：精确所有者/多安装副本/同名应用/共享缓存、profile 目录、大小未知、目录和规则重叠、取消与预算。
- 删除边界：应用在扫描后启动、进程探针不可用、白名单变化、目录替换/重定向、数据库及离线内容混在缓存旁、计划跨 HOME/跨规则版本重用。
- Python：旧/新扫描结果解析、完整结果信号、按 item 保留选择、部分失败和原因码本地化。
- UI：父节点三态、禁用后代、搜索与全选语义、切换视图和语言、确认金额、仅清选中应用和选中路径。
- 沙盒与打包：只读真实 HOME + 可写计划容器，权限失败状态，ARM64/Intel/Universal helper 编译与现有打包回归。
- 所有新增清理/卸载测试使用临时 HOME 与假应用；不执行真实用户垃圾删除。

新增回归位于 `tests/codereview/20261025_app_cleaning/`，先复现缺口再实现。实施后的回归结果及范围边界以实现与验证记录为准。
