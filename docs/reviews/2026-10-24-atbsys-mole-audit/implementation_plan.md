# ATBSys Bridge 对照最新 Mole 的审计与修正计划

日期：2026-10-24（Asia/Shanghai）

## 对照范围与结论

本次检查已移植的 `status`、`analyze`、`clean`、`uninstall`，以及它们的 Python bridge、schema 和 Qt 界面消费者。检查了正常操作和权限失败、符号链接、运行中数据、兄弟应用、预览后变化、工具探测失败等边界。没有修改生产代码，没有清理真实用户数据，也没有卸载真实应用。

| 基线 | 内容 |
| --- | --- |
| ATBCmder | `2827a5a131f5bfea245906b038eafbb37c9b340c` |
| 本地 Mole | `3rd/Mole`，`main`，`db704956981f7c1c6d2b4b51ad13eafd9fef3b79`，提交日期 2026-10-24 |
| Bridge 最近提交 | `35d3102d`，2026-09-24；此前包括 Mach CPU、真实 HOME、安装日期和沙盒适配 |
| 开始审计时工作区 | 根仓库只有用户已有的 `.gitignore` 修改；Mole 工作区干净 |

结论：当前 bridge 是独立的精简实现，不能靠更新 `3rd/Mole` 自动获得上游修正。最值得同步的是删除安全合同、残留归属、个人数据保护、统计口径和探针可靠性。以下列出 **7 组 P1 安全问题、11 组 P2 正确性问题**；部分是移植时省略的既有保护，不能全部称为这次上游更新新引入的差异。

上游只作为本地源码基线，没有据此推断某项修正已经发布。`optimize`、`purge`、`slim` 等未移植命令不纳入本次功能扩展。

## P1：优先修正的数据安全问题

### S01：缓存根或祖先符号链接可以把清理导向文档目录

- **位置**：`src/atbsys-bridge/cmd/clean/clean.go:97`、`:124`、`:413`、`:433`。
- **原因**：扫描沿祖先链接读取目录；执行只禁止 `/`、`.` 和 HOME 精确相等，之后直接 `os.RemoveAll`，没有允许范围和真实路径检查。
- **实证**：临时 HOME 中设置 `Library/Caches -> Documents`，扫描会将 `Library/Caches/project` 归为默认勾选的用户缓存。执行扫描返回的路径后，`Documents/project/important.txt` 被删除。无需直接构造危险 CLI 参数。
- **上游**：`3rd/Mole/lib/core/file_ops.sh:1220`（祖先链接检查，`bec8d5ae`）；`lib/clean/user.sh:189`（日志根检查，`8811fcbd`）。
- **修正**：扫描和执行共用路径策略；拒绝不可信的根重定向；保护解析后的真实路径；删除前重验根、父目录和目标身份。仅加末级 `Lstat` 不足以解决问题。覆盖扫描后链接替换、Data volume 别名及越界目标。

### S02：白名单无法保护被整目录删除的子目录，读取失败也会失去保护

- **位置**：`src/atbcmder/ui/system_tools/clean_panel.py:173`、`:384`、`:561`；Go 执行入口没有白名单合同。
- **实证**：白名单为 `.../Caches/Example/Keep` 时，`_is_path_whitelisted(.../Caches/Example)` 返回 `False`。这个父候选仍可被递归删除，连同 `Keep` 一起消失。
- **另一个确定路径**：白名单读取异常只写 warning，列表保持为空，后续仍允许清理。界面的预计回收量也未扣除被排除的路径（`:552`）。
- **上游**：`lib/core/app_protection.sh:710` 明确保护白名单路径的父候选；`lib/core/base.sh:375`、`:402` 区分不存在与不可读取；`file_ops.sh:1527` 在删除入口再检查白名单。
- **修正**：同时保护白名单自身、后代和包含它的父候选；统一真实路径比较；将白名单状态交给 Go 的最终删除入口；存在但无法读取时停止该次清理。回收量按实际计划重算。

### S03：普通缓存缺少持久状态保护，也会删除仍打开的 SQLite/WAL

- **位置**：`clean.go:102`、`:118`、`:419`。目前短名单主要用于类别去重，其余目录整棵进入默认选中的 `safe` 类别。
- **实证**：临时 `Library/Caches/deno/origin-data/local.db`、`com.apple.controlcenter/settings.db`、含 `com.apple.e5rt.e5bundlecache` 的父目录均成为候选并被删除。Deno origin storage 不能当作可重建缓存。
- **活跃数据实证**：保持 Python SQLite WAL 连接打开，再执行正常扫描结果，主数据库和 WAL 同时被删除；返回 `errors=null`、`freed_bytes=49256`。
- **上游**：`lib/clean/user.sh:248`、`:156`（有效 Deno 根及物理路径，`0bc0a0bd`）；`lib/core/app_protection.sh:315`、`:450`；`lib/core/file_ops.sh:904`、`:1284`、`:1660`（活跃数据和最终句柄复查，`add94717`）。
- **修正**：建立持久数据和系统缓存保护规则；进程/句柄探测区分活跃、空闲、未知，活跃及未知均保留；SQLite 主文件、WAL、SHM 按 family 保护；删除点重新检查。涵盖自定义 `DENO_DIR`、其父候选、浏览器和 sandbox container。

### S04：开发缓存及 Homebrew 清理范围过宽

- **位置**：`clean.go:257`、`:281`、`:291`。
- **实证**：选择现有开发类别后，`.m2/repository/local-only/private.jar`、`.gradle/caches/modules-2/modules-2.lock` 均被删除；Homebrew 类别会删除 `api/formula.json` 和 `locks/package.lock`。Homebrew 当前默认勾选，开发类别默认不选。
- **风险**：Maven 本地仓库可能有无法重新下载的本地依赖；Gradle dependency store 和运行中的 Homebrew 锁不能按下载缓存整棵删除。
- **上游**：`lib/clean/dev.sh:3035` 已明确移除 Maven 自动删除（`745efc5f`）；`:3059` 只枚举特定 Gradle build-cache 等目标并检查 daemon；`:5985` 只广泛清理 Homebrew downloads，保留 API、bootsnap 和 locks（`bfb0a57b`、`9ccbe592`）。
- **修正**：Maven 改为只读提示；Gradle 限定可重建叶子并检查进程；Homebrew 保留状态和锁，只选取已证明可删的下载文件。对应说明应准确表达数据性质。

### S05：卸载残留匹配过宽，没有存活兄弟应用保护

- **位置**：`src/atbsys-bridge/cmd/uninstall/uninstall.go:290`、`:326`、`:387`、`:402`、`:424`、`:437`、`:450`。
- **实证**：`com.audit.foo` 会选中 `Containers/com.audit.foobar`；两个同 ID 的 `Foo.app`、`Foo Copy.app` 并存，卸载前者会删除后者仍在使用的共享缓存；未安装的 `com.audit` 也被当成有效 ID，匹配其他产品的数据。
- **上游**：`lib/core/base.sh:1107` 的 ID 边界；`lib/core/app_protection.sh:1181`、`:1451`；`lib/uninstall/batch.sh:915`、`:1900`、`:2488` 的兄弟应用和库存验证。
- **修正**：使用有效 bundle ID 和严格身份边界，禁止无证据的名称/厂商子串匹配；同 ID 多副本、稳定版/Beta、同名应用及库存不完整时保留共享家族。未知目标不能直接转成宽范围残留清理。

### S06：个人数据被归入普通残留并永久删除

- **位置**：`uninstall.go:408`、`:445`、`:546`、`:566`。
- **实证**：Steam 的 `~/Library/Application Support/Steam` 整棵进入残留候选，包括其下 `steamapps/common/game.dat`。候选执行使用永久删除。现有“仅删残留”模式也没有个人数据分类。
- **上游**：`lib/core/app_protection.sh:349`、`:1400` 保护 Steam 库；`lib/uninstall/review.sh:4`、`:24`、`:62` 将个人数据与可丢弃缓存分开，浏览器 profile、游戏库等默认保留。
- **修正**：候选记录可重建缓存、个人数据、共享数据及保留理由；Steam 游戏库硬保护；个人数据独立选择且默认保留；对可恢复的用户数据采用 Trash。不能把尚未移植的 Group Containers 扫描直接接入自动删除。

### S07：应用本体删除失败后，仍继续删除它的数据

- **位置**：`uninstall.go:559`。
- **实证**：只将临时假应用的 `Contents` 设为不可写，本体移除报 `permission denied` 且应用仍存在，随后其 `Application Support/Locked/important-data` 被删除。最终 `Success=false`、Go `err=nil`。
- **上游**：`lib/uninstall/batch.sh:2755` 记录本体失败，`:2774` 仅本体移除成功才进入残留删除阶段。
- **修正**：将本体和残留拆成阶段；本体失败后停止该应用的后续数据操作；明确的 remnants-only 模式独立处理。结果返回已完成、失败、跳过的精确路径。

## P2：现有功能的正确性与可靠性问题

### C01：清理错误在 bridge 中丢失，UI 和审计日志误报成功

- **位置**：`src/atbcmder/core/atbsys/bridge.py:585`；`clean_panel.py:638`、`:650`。
- **实证**：输入 `clean_done`，`freed_bytes=0` 且 `errors=["fixture: permission denied"]`，仍发出 `clean_completed(0)`，不发错误。界面随后显示“Cleanup complete!”并记录 `success=True`。
- **上游**：`lib/core/file_ops.sh:1825`、`:1852` 分别保留失败和原因；成功、部分成功、失败有独立证据。
- **修正**：保留完整结果对象和部分成功状态；UI 展示实际失败，日志按每个实际执行项记录。不能仅依据进程退出码或收到 done 判定全部成功。

### C02：预览没有成为执行计划；沙盒版移入 Trash 后残留清理会失效

- **位置**：`uninstall_panel.py:632`、`:655`、`:667`；`uninstall.go:290`、`:515`。
- **实证**：先对假应用预览（1 项残留），再模拟将应用本体移走，最后按原路径执行 remnants-only，返回 `success=true`，原缓存仍在。GUI 实际执行的就是这个顺序。
- **原因**：执行重新发现目标和残留；本体已移走时失去名称和 bundle ID。反过来，预览后新出现的候选也可能直接进入删除范围（代码检查确认，未以真实用户数据执行）。
- **上游**：`lib/uninstall/batch.sh:2222`、`:2449` 保存/读取已审核计划，`:2478`、`:2488` 在本体或安装集合变化时使计划失效。
- **修正**：保存名称、bundle ID、候选和身份，执行同一计划并在删除点复查；沙盒移走本体后仍保留原身份。临时改传 bundle ID 只能修复一部分问题。

### C03：合法 plist 的降级解析可能读错 bundle ID

- **位置**：`uninstall.go:224`、`:252`、`:268`。
- **实证**：合法 plist 含 `<date>` 时，整体 `plutil -convert json` 失败；正则降级把嵌套 `CFBundleIdentifier=com.audit.wrong` 当根 ID，忽略真实根 ID `com.audit.actual`，且把 `Fish &amp; Chips` 当作未解码的名称。
- **上游**：`bin/uninstall.sh:592` 逐键 `plutil -extract ... raw` 读取根属性。
- **修正**：使用真正的 plist 解析器或逐根键提取，支持 XML/二进制、日期、实体和类型校验；解析不可信时不允许进入破坏性残留搜索。

### C04：磁盘分析按逻辑大小累加，硬链接和 APFS clone 会重复统计

- **位置**：`src/atbsys-bridge/cmd/analyze/analyze.go:54`、`:134`、`:177`；clean/uninstall 的 `measurePath` 也有相同逻辑大小口径。
- **实证**：1 GiB、已分配块为 0 的稀疏文件，被报告占用 `1073741824` 字节；同一个 1 MiB inode 的两个硬链接，合计为 `2097152` 字节。
- **上游**：`cmd/analyze/scanner.go:1244`、`:1279`；`clone_darwin.go`；`8aeddbbe` 同时处理 hardlink、完全共享 APFS clone 及排序。
- **修正**：区分逻辑大小、磁盘占用与预计可回收量；按扫描范围去重 `(device,inode)`，按上游合同处理完全共享 clone。删除单个链接/clone 不等于释放同等物理空间，不能复用分析数值作精确释放承诺。已编辑 clone 和折叠目录估算边界需明确。

### C05：无权限子目录被当作 0 B，结果仍显示完整扫描成功

- **位置**：`analyze.go:99`、`:112`、`:164`；`disk_analyze_panel.py:543`。
- **实证**：临时子目录权限为 `000`，返回该目录 `bytes=0`、总量为 0，无 `scan_status` 或错误，insight 为 `Total scanned: 1 items (0 B)`。GUI 会显示“Analysis complete.”。
- **上游**：`cmd/analyze/scanner.go:285`、`:607`；`cmd/analyze/json.go:15`、`:25` 对根和条目提供 complete/partial/unavailable；相关提交 `1cbaad5e`、`53c4d362`。
- **修正**：协议和 schema 携带覆盖状态及失败原因；可读兄弟继续扫描，但总量显示为部分结果；不能混淆空目录、权限不足和取消。

### C06：每层静默截断到 100 项，深层也没有继续浏览接口

- **位置**：`analyze.go:70`、`:119`、`:155`；Qt `DiskTreeModel` 无 `canFetchMore` / `fetchMore`。
- **实证**：105 个直接子项只返回 100 个；总量 5565 B，显示节点合计 5550 B。缺失项无法在树和 treemap 中选中；第四层以下只有汇总。
- **上游**：`6307d735`（2026-10-19，#1764）修复相同类型问题：直接子项全量可浏览，递归摘要和缓存继续受限；`cmd/analyze/json.go:65` 使用 all-entries 扫描。
- **修正**：直接子项完整返回或显式分页，深层按需获取；摘要可限制数量，但必须说明未展示部分，并支持进入原目录继续浏览。不要简单移除所有层级限制而无限构建整棵树。

### C07：桌面 PATH 和 locale 可以使指标归零或消失

- **位置**：`cmd/status/metrics.go:31`、`:68`、`:115`、`:154`、`:266`、`:280`、`:342`；Python `bridge.py:218` 未设置采集环境。
- **实证**：`PATH=/usr/bin:/bin` 时，正常为 16 GiB 的 RAM 总量变成 0，GPU 变 null；`LC_ALL=ru_RU.UTF-8` 时，进程列表由 10 项变 0，原因是 `ps` 使用逗号小数。
- **上游**：`cmd/status/metrics.go:716`、`:726` 强制 C locale（`afc83fc5`）；`b03c0f54` 使用绝对 `/usr/sbin/sysctl`。
- **修正**：固定系统工具路径，采集子进程固定 `LC_ALL=C`；读取失败保留 unavailable，不能伪装成有效 0 或 normal。

### C08：单个状态探针卡住会阻塞整条监控流

- **位置**：`cmd/status/status.go:75`、`:129`；`metrics.go` 的所有 `exec.Command(...).Output()`。
- **实证**：只在临时 PATH 中替换 pmset 为 sleep 10，启动后发 SIGTERM，0.5 秒后仍运行且没有首帧。收集串行执行，只有结束后才检查信号。Python 只在进程退出时重启，无法发现活着但不产出帧的进程。
- **上游**：`5405601e` 修复 pmset 超时；`cmd/status/metrics_battery.go:38` 设置 1 秒 deadline；`metrics.go:716` 使用 `CommandContext`；`collection.go:43` 分离快慢指标。
- **修正**：带超时和取消的统一执行器；允许部分有效帧；型号等慢变信息缓存。检查取消后子进程生命周期，避免只杀 bridge 后遗留探针。

### C09：VPN 隧道网速为零，采样失败恢复还可能出现尖峰

- **位置**：`metrics.go:284`、`:315`、`:328`。
- **实证**：真实 utun Link 行无 MAC，只有 10 列，被“至少 11 列”的条件跳过；模拟累计字节连续增长，三帧仍输出收发 0。
- **代码确认**：失败采集将 0 写入 baseline，恢复后可能把启动以来的累计流量除以短间隔；同时要求 Rx/Tx 都大于 0，会遗漏单向新接口。
- **上游**：`cmd/status/metrics_network.go:63`、`:88`、`:141`；默认隧道修正 `df24cded`。
- **修正**：采用可靠的原生计数或表头解析；每接口保存成功采样基线，分别处理收发、回退、接口变化和 VPN 载体去重。

### C10：APFS 根盘可用空间口径错误

- **位置**：`metrics.go:222`、`:234`；`system_status_panel.py:748`。
- **实证**：本机同一轮检查 bridge 报根盘 used=496.9、total=926.4 GiB，界面推算空闲 429.5 GiB；`df` Available 为约 402.0 GiB，高估约 27.5 GiB。这是该时刻的只读测量，不是固定差值。
- **原因**：Data 卷 used 没有包括容器内其他共享卷等占用，不能从整个容器 total 中相减来得到可用空间。
- **上游**：`cmd/status/metrics_disk.go:376` 明确 Finder、容器空闲和原始 statfs 的分层口径，`:308` 共享有超时的 plist probe。
- **修正**：传递实际 available，并说明物理空闲、可回收空间和容器总量的区别。沙盒版优先使用允许的原生/statfs 能力，不直接照搬会触发 Finder 自动化授权的上游分支。

### C11：GPU 使用率和电池健康是常量，界面当作真实读数显示

- **位置**：`metrics.go:369` 永远 `Usage:0.0`；`:397` 永远 `Health:"normal"`；`system_status_panel.py:688` 和 `status_popup.py:306` 直接消费。
- **证据类型**：确定代码路径，未人为制造真实故障电池。
- **上游**：`cmd/status/metrics_gpu.go:137`、`:166`；`metrics_battery.go:129`、`:194`（`62593c44`）。
- **修正**：分别记录型号和利用率可用状态，读取不到显示未知；健康状态读取系统实际 condition。不能将通常需要 root 的 powermetrics 作为沙盒必需条件。

## 另外值得完善，但不应阻塞上述修正的内容

1. **i18n**：Go `analyze.go:66`、`:77`、`:84` 生成英文句子，`disk_analyze_panel.py:529` 原样显示；清理、卸载、分析三个面板也未实现 `retranslate_ui`。改为结构化 insight 代码和参数，由 Python 翻译并支持切换语言；保留现有动态类别名称的翻译。
2. **日志真实性与转义**：当前日志主要在 GUI 成功完成后记录；取消或 CLI 直接运行缺少逐项证据，`core/atbsys/audit.py:30`、`:80` 没有对应用名/路径控制字符转义。可参考 Mole 的逐项结果和 `lib/core/base.sh` 日志转义；不要求与 Mole 使用同一日志文件或产品格式。
3. **性能和生命周期**：扫描串行、反复完整遍历，状态每帧重复查型号。可移植有界并发、静态元数据缓存和请求身份校验，参考 `a6f37ec1`、`8f2671cd`。Python 已有 QProcess 异步取消，这是已有能力；进一步做 request ID，防止旧请求或其他面板的结果污染当前界面。
4. **卸载前置保护**：补充 running-app、官方卸载器/endpoint security 保护，参考 `lib/uninstall/batch.sh:1894`、`:2012` 和 `app_protection.sh:134`。本轮没有终止真实应用来验证这些路径。
5. **CPU 需进一步验证**：上游 `704d4c70` 修复 Apple Silicon 停驻核心的墙钟采样口径；bridge 仍按 tick 总和计算。应先验证 bridge 的 Mach aggregate 是否有同样偏差，当前不列为已确认缺陷。

不建议直接增加统一“文件至少保留 N 天”的策略：最新 Mole 对 Trash 和普通缓存没有通用保留期。应同步的是精确目标、持久数据保护、活跃/未知状态保留和最终删除点复查。

## 分批实施计划

> [!IMPORTANT]
> 先修正当前破坏性操作的安全合同，再扩展扫描覆盖面。不要把规则只补在 Qt 面板：CLI 与最终删除入口必须执行同一策略。

### 第 1 批：关键缺陷、数据完整性和 i18n

- S01–S07：共用路径策略、白名单、持久/活跃数据保护、精确残留归属、个人数据分类、本体失败后的阶段阻断。
- C01–C03：完整结果对象、已确认的卸载计划、可靠 plist 身份解析。
- 新增的风险/拒绝/部分成功提示和 insight 均由 Python 翻译；相关面板补 `retranslate_ui`。
- 测试重点：临时 HOME、祖先链接/替换竞态、白名单子路径、真实临时 SQLite WAL、Maven 私有 JAR、兄弟 app、Steam、主 app 权限失败、先 Trash 再残留、date/嵌套 plist。

> [!WARNING]
> 本批会有可见行为变化：默认清理量可能减少，个人数据和共享数据默认保留，旧预览可能需要重扫。协议应新增结构化候选/计划/结果并兼容过渡，不能只改 Go 的字段而遗漏 Python schema、信号和 UI。

### 第 2 批：并发、超时与取消

- C08：有 deadline 的工具执行器、取消传播、状态部分结果、慢信息缓存。
- 同步扫描请求身份和结果归属；保留现有非阻塞 QProcess 机制。
- 测试卡住的假探针、超时、取消、新旧请求交错，确认没有遗留子进程和过期结果发布。

### 第 3 批：分析准确性和性能

- C04–C06：占用/逻辑/回收量口径、hardlink/clone、扫描覆盖状态、直接子项可浏览、深层按需加载。
- 保持递归摘要和并发数有界，避免为了解决截断而一次构建无限大 JSON 树。
- 以 sparse/hardlink/clone、无权限子目录、105 项以上目录及深层 fixture 验证正确性；性能测量采用人工 fixture，不扫描全用户目录。

### 第 4 批：指标可靠性与架构收敛

- C07、C09–C11：系统工具环境、VPN 网络采样、APFS available、未知指标；静态型号缓存。
- 将平台探针、纯解析和业务策略分离，但避免无关的大规模重构。
- 建立本地 Mole 源码基线和逐能力同步记录：Implemented / Pending / Intentional difference / Not applicable。

按项目审计规范，后续回归测试放在 `tests/codereview/<YYYYMMDD_HHMMSS>/`；每批运行相应 Go 测试和 Python bridge/schema/UI 测试后再继续。此文档是审计与实施建议，不代表修复已完成。

## 已执行验证

| 检查 | 结果 |
| --- | --- |
| `cd src/atbsys-bridge && go test ./...` | 6 个包全部通过 |
| `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_atbsys_bridge.py tests/test_atbsys_schemas.py tests/test_atbsys_audit.py tests/test_atbsys_integration_e2e.py tests/test_atbsys_packaging_integration.py -q` | `59 passed in 5.54s` |
| 只在临时文件中执行的定向复现 | 祖先链接误删；持久/活跃缓存误删；包管理范围；兄弟应用/前缀邻居；Steam 候选；主 app 失败仍删数据；Trash 后遗漏残留；错误 plist 身份；sparse/hardlink；100 项截断；权限被当 0 B；白名单与失败消息 |
| 只读指标实验 | 精简 PATH、逗号小数 locale、假挂起 pmset、utun 格式和本机 APFS 空闲对照 |
| 未执行 | 全 Python 仓库套件、Mole 全量 Bats/Go 套件、真实系统清理、真实应用卸载、实际沙盒包运行、真实故障电池和停驻核心偏差验证 |

现有测试全部通过并不否定以上缺陷：大部分测试只覆盖字段存在、基本成功路径和范围检查。复现没有改动生产源码。

临时复现脚本（仅本次机器保留，非长期交付依赖）：

- `/tmp/atbsys-review-20261024-root/probe.py`
- `/tmp/atbsys-clean-audit-20261024.py`
- `/tmp/atbsys-uninstall-audit.go`
- `/tmp/atbsys-uninstall-plist-audit.go`
- `/tmp/atbsys-uninstall-failure-audit.go`
