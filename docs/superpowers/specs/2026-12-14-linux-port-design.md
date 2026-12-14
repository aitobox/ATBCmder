# ATBCmder Linux 移植设计

日期：2026-12-14　状态：待审批

## 1. 意图
发布 ATBCmder 的 Linux 版本，作为**宣传渠道**扩大 ATBCmder 的知名度。Linux 版不以盈利为目标，而是引流到 macOS 版。

## 2. 目标 / 非目标 / 反目标
**目标**
- Linux（x86_64）上可运行完整的双面板文件管理核心功能。
- 尽可能多的发行版可安装：AppImage（通用）、.deb（Debian/Ubuntu/Mint/Deepin/UOS）、.rpm（Fedora/RHEL/openSUSE）、.tar.gz（通用）、AUR PKGBUILD（Arch）。
- 新增独立的 GitHub Actions Linux 测试 workflow 与 Linux 发布 workflow。
- Linux 版自动检测更新，扫描 CDN：`https://storage.aitobox.com/@s/atbcenter/ATBCmder`。

**非目标**
- aarch64（仓库私有，无免费 ARM runner；以后再议）。
- Flatpak / Flathub、Snap（第二期再议）。
- Linux 授权/收费体系。
- 自动上传 CDN（由用户手动上传 CI 产物）。
- 自动发布到 AUR（只提供 PKGBUILD 模板）。

**反目标（即使能跑也算失败）**
- 任何 macOS 功能、行为、打包、签名、公证、上架流程发生变化或回归。
- 修改现有 macOS workflow（`test.yml`、`testx86.yml`、`release.yml`、`build-dmg-x86.yml`）、`scripts/ci/generate_release_workflow.py`、`scripts/build_app_*.sh`、`package_*.sh`。
- Linux 用户遇到死路：试用到期无法购买、点击隐藏功能后崩溃、菜单出现不可用的 macOS 专属项。

## 3. 约束
- 现有代码：104 处 `sys.platform == "darwin"` 分支；pyobjc 全部为延迟导入（无顶层导入）；`pyproject.toml` 已按平台区分依赖；继承自 Double Commander 的 Linux 分支（`~/.config/atbcmder` 配置目录、`core/elevation.py` pkexec/sudo -A、`core/external_app_finder.py` xdg-mime、`platform/terminal.py::_open_terminal_linux`）存在但从未在 Linux 上运行或测试。
- 仓库私有；只有 GitHub 托管 x86_64 Linux runner 可用。
- Go `atbsys` 已验证可 `GOOS=linux GOARCH=amd64 CGO_ENABLED=0` 交叉编译通过。
- 所有新 UI 文字必须 `tr()`/`safe_tr()` 并同步全部翻译目录（项目规则）。
- Git 提交使用本地身份，不加 AI 署名。

## 4. 方案（已与用户确定）
### 4.1 打包路线
| 路线 | 说明 | 取舍 |
|---|---|---|
| **1. 一次编译多格式（已选）** | 在 glibc 2.28 容器内用 Nuitka 编出 standalone，再封装 AppImage/deb/rpm/tar.gz/AUR | 复用现有 Nuitka 经验、覆盖面最广；需处理 Qt 平台/输入法插件和 glibc 基线 |
| 2. Flatpak/Flathub 优先 | 上架 Flathub | 曝光最好，但需离线源码构建、沙箱与文件管理器冲突大（host 文件系统、终端、pkexec） |
| 3. 仅 PyPI/pipx | | 普通用户无法使用，宣传效果最弱 |

### 4.2 Linux 授权
| 方案 | 取舍 |
|---|---|
| **A. 全功能免费 + "获取 macOS 版"推广入口（已选）** | 最契合宣传目的，实现最简单 |
| B. 免费但阉割高级功能 | 需维护功能开关，宣传效果打折 |
| C. 90 天试用 + 官网 license key | 需新建一套授权系统 |

### 4.3 deb/rpm 更新方式
| 方案 | 取舍 |
|---|---|
| A. pkexec 一键升级 | 体验最好，需适配 apt/dnf/zypper |
| B. 下载后交给软件中心 | 多一步手动操作 |
| **C. 仅提醒 + CDN 链接（已选）** | 最省事 |

## 5. 已决定的设计

### 5.1 平台能力判断
新增 `src/atbcmder/platform/capabilities.py`：提供 `IS_MACOS`、`IS_LINUX` 以及按功能名查询的 `feature_available(name: str) -> bool`。菜单、工具栏、右键菜单、选项页、命令面板据此隐藏 Linux 不可用的项；若通过快捷键/命令行直接调用了隐藏命令，命令处理器给出友好提示（已 i18n），不得崩溃。所有 Linux 改动都在平台判断之后，macOS 代码路径保持不变。

### 5.2 Linux 功能矩阵
（标注"我的决定"的是规划者的判断，用户可推翻）
| 功能 | Linux 处理 |
|---|---|
| 系统清理（clean）、应用卸载（cm_UninstallApp） | **隐藏**（用户决定） |
| 系统状态（cm_SystemStatus） | 保留；Go 端新增 `cpu_linux.go`、`processes_linux.go` 从 `/proc` 读取（当前 `_other.go` 返回不可用）（我的决定） |
| 磁盘分析 | 保留（Go 通用实现） |
| 最近更改（cm_RecentChanges） | 保留，使用 `candidates_other.go` 回退；Spotlight 路径不用（我的决定；构建者需验证可用，否则隐藏） |
| Finder 颜色标签 / xattr 标签 | 隐藏（我的决定） |
| Quick Look（qlmanage）、iWork 预览 | 隐藏（我的决定） |
| 分享面板（macos_share） | 隐藏（我的决定） |
| 原生拖拽面板 / drag grant | 使用 Qt 标准拖拽 |
| App Sandbox / 完全磁盘访问提示 | Linux 永不出现 |
| StoreKit 购买、试用倒计时 | `license_service` 在 Linux 返回"已授权"状态；隐藏所有购买/试用 UI；在帮助菜单与关于对话框加入"获取 macOS 版 ATBCmder"，链接 https://cmder.aitobox.com |
| Spotlight 搜索（mdfind） | 回退到现有非 darwin 搜索路径 |
| SMB 挂载（mount_smbfs） | 第一期隐藏（我的决定）；FTP/SFTP/WebDAV/Google Drive/Dropbox 保留 |
| 推出卷（diskutil） | 改用 `udisksctl unmount` + `power-off`；可推出卷位于 `/media`、`/run/media`、`/mnt`；无 udisksctl 时隐藏（我的决定） |
| 目录监听（FSEvents） | 使用现有 `QFileSystemWatcher` 回退；inotify 上限耗尽时优雅降级（记录日志，不崩溃） |
| 回收站 | Send2Trash（freedesktop 规范） |
| 提权 | 现有 pkexec / sudo -A |
| 终端 | 现有 `_open_terminal_linux`，需验证探测列表覆盖主流终端 |
| 默认应用 / 打开方式 | xdg-open、xdg-mime（现有） |
| 卷显示名 | 卷标或目录名回退 |
| 内存回收（macos_memory） | Linux 上空操作 |
| 自动更新 | 见 5.4 |

### 5.3 打包（路线 1）
- 新增脚本目录 `scripts/linux/` 与 `packaging/linux/`，不修改任何 macOS 脚本。
- 构建环境：`quay.io/pypa/manylinux_2_28_x86_64`（或 AlmaLinux 8）容器，Python 3.12，glibc 2.28 基线（与 PySide6 6.8 wheel 的 manylinux_2_28 一致；覆盖 RHEL 8+、Debian 10+、Ubuntu 20.04+）。
- Nuitka standalone，打入 Qt 插件：platforms（xcb + wayland）、platforminputcontexts（ibus；fcitx5 见风险）、imageformats、iconengines（svg）、tls。资源与 locale 与 macOS 一样包含。
- Go `atbsys`：`GOOS=linux GOARCH=amd64 CGO_ENABLED=0` 构建并打包。
- 产物与命名（每个附带 `.sha256` 与 `.sig`）：
  - `ATBCmder-<ver>-x86_64.AppImage`
  - `atbcmder_<ver>_amd64.deb`
  - `atbcmder-<ver>-1.x86_64.rpm`
  - `ATBCmder-<ver>-linux-x86_64.tar.gz`
  - `packaging/linux/aur/PKGBUILD` 模板（引用 CDN 上的 tar.gz 与 sha256）
- deb/rpm 用 nfpm：安装到 `/opt/atbcmder`，`/usr/bin/atbcmder` 软链接，`.desktop` 到 `/usr/share/applications`，图标到 hicolor 主题。
- AppImage：appimagetool + AppRun + `.desktop` + 图标。
- 每种封装写入安装来源标记文件 `install_source`（内容为 `appimage` | `deb` | `rpm` | `tarball` | `aur`），放在可执行文件旁，供更新器判断。
- 默认 Qt 平台：`QT_QPA_PLATFORM` 未设置时使用 `wayland;xcb`。

### 5.4 自动更新
- macOS 更新路径完全不变。
- `core/upgrade_manager.py` 新增 Linux 分支：沿用现有 AList `/api/fs/list` 扫描 + HTML 回退，扫描同一 CDN 目录；文件名匹配按平台区分（macOS 仍只认 `.dmg`，因此 Linux 包放同一目录不会干扰）；根据 `install_source` 选择对应格式中版本最高的产物。
- 行为：
  - `appimage`：下载到 `$APPIMAGE` 同目录的 `.part`，校验 sha256 + Ed25519 签名，`chmod +x`，原子 rename 覆盖，提示重启。
  - `tarball`：安装目录可写时下载、校验、解压到同级新目录、替换、提示重启；不可写时降级为仅提醒。
  - `deb` / `rpm` / `aur` / `未知`：**仅提醒**——对话框显示新版本，按钮打开 CDN 分享页（`QDesktopServices.openUrl`）；AUR 额外提示"请通过 AUR 助手更新"。
- 签名：Ed25519。公钥内置于 `src/atbcmder/core/update_signing.py`；私钥存 GitHub Secret `LINUX_UPDATE_SIGNING_KEY`；签名脚本 `scripts/linux/sign_artifacts.py`；使用已随 paramiko 安装的 `cryptography`。签名缺失或无效时拒绝自动安装，降级为仅提醒。

### 5.5 CI
- `.github/workflows/test-linux.yml`（新增）：ubuntu 托管 runner，Python 3.12，apt 安装 Qt 运行时依赖，`pip install -e .[test]`，`QT_QPA_PLATFORM=offscreen`，运行 pytest、`ruff check src`、`(cd src/atbsys-bridge && go test ./...)`。依赖 macOS 的测试用 `pytest.mark.skipif(sys.platform != "darwin", ...)` 跳过；必须全绿。
- `.github/workflows/release-linux.yml`（新增）：workflow_dispatch + 与 `release.yml` 相同的 tag 触发；在 manylinux_2_28 容器中构建全部格式并签名；冒烟测试：deb 安装到 `debian:12`、`ubuntu:22.04`，rpm 安装到 `fedora:latest`、`opensuse/leap`，运行 `atbcmder --version` 与 `smoke_test`（offscreen）；AppImage 用 `--appimage-extract-and-run` 在若干发行版容器中运行。产物上传为 GitHub Actions artifacts，由用户手动上传 CDN。
- 与 `release.yml`、`generate_release_workflow.py` 完全独立。

### 5.6 i18n
新增字符串（"获取 macOS 版"、更新提醒、隐藏命令提示等）全部 `tr()`，运行 `scripts.sync_catalogs`，并为所有目录提供地道翻译。

### 5.7 快捷键
macOS 上 Qt 把 Ctrl 映射为 Cmd；Linux 上 Ctrl 就是 Ctrl。构建者需审查 `resources/default_config.xml` 默认快捷键与终端控件（Ctrl+C 等）及主流桌面环境全局快捷键的冲突，必要时增加 Linux 专属默认值（不改 macOS 默认值）。

## 6. 分期
1. **运行时移植**：capabilities、功能隐藏、授权、Linux 分支修复、Go `/proc` 采集；`test-linux.yml` 全绿，macOS 测试仍全绿。
2. **打包**：`scripts/linux/`、`packaging/linux/`、`release-linux.yml`，多发行版冒烟测试通过。
3. **自动更新**：Linux 更新分支 + Ed25519 签名。
4. **文档**：`BUILD.md` Linux 章节、README 下载说明、用户指南。

## 7. 验收标准
- macOS：现有 `test.yml` 全绿；本机 DMG 构建脚本行为不变；`git diff` 中不出现对现有 macOS workflow / 打包脚本的修改。
- Linux：`test-linux.yml` 全绿；`release-linux.yml` 产出 5 种产物，均在所列发行版容器中启动成功。
- 隐藏的功能在 Linux 菜单/工具栏/右键菜单中均不可见，直接调用不崩溃。
- Linux 下无任何购买/试用 UI，可见"获取 macOS 版"入口。
- 更新：AppImage 能自更新到 CDN 上更高版本；deb 安装只弹提醒并能打开 CDN 页面；签名被篡改时拒绝安装。

## 8. 风险
- **fcitx5 输入法插件**：PySide6 wheel 不自带 fcitx5 Qt6 插件，中文用户必需；需要另行构建或从发行版获取并打包，验证许可证。
- **Wayland**：pynput 全局快捷键在 Wayland 下不可用，需优雅降级；部分窗口定位行为不同。
- **keyring**：Linux 无 Secret Service 时 keyring 失败，VFS 凭据保存需回退并提示。
- **Nuitka + PySide6 on Linux**：插件收集与体积；需要 prune。
- **测试中的 macOS 假设**：未知数量的测试会在 Linux 失败，需逐个标记或修复。
- **许可证**：仓库无 LICENSE 文件，且为 GPL-2 项目 Double Commander 的移植；Linux 分发渠道（尤其 AUR）对此更敏感，需用户另行决定。

## 9. 留给构建者
- apt / deb Depends / rpm Requires 的具体依赖列表（以干净容器安装测试为准）。
- 终端探测列表、Qt 插件具体集合、Nuitka 参数、nfpm 与 AppImage 配置细节。
- 每个失败测试是标记跳过还是修复。
- `capabilities.py` 内部 API 形态与功能名清单。
- 默认快捷键的 Linux 覆盖值。
