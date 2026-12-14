# ATBCmder 🚀

[![CI](https://github.com/aitobox/ATBCmder/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/aitobox/ATBCmder/actions/workflows/test.yml)

> **Two panels. Zero clicks.**
>
> **平台支持**：macOS 12.0+（支持 Apple Silicon / ARM64 芯片/ Intel x86_64 架构）；Linux x86_64（glibc 2.28+，Wayland / X11，免费版）

A modern, keyboard-native dual-panel file manager engineered for macOS power users on Apple Silicon. Fusing classic hotkey workflows with lightning-fast semantic filtering. 


ATBCmder is a hardcore dual-panel file manager built for macOS developers and system administrators. By shedding the bloat of traditional UI and embracing a 100% keyboard-driven paradigm, it grants you absolute control over your environment. Featuring seamless terminal synchronization, cross-platform RPC plugin architecture, and an ultra-fast natural language filtering engine (powered by macOS native mdfind), ATBCmder transforms your file system into a high-speed command center. Never reach for your mouse again.

---

## 设计入门：Python 界面 + Go 系统工具

ATBCmder 用 **Python / PySide6** 实现文件管理界面，用 **Go 辅助程序 `atbsys`** 承担系统状态采集、磁盘分析、垃圾清理和应用卸载。Go 模块参考并移植了 [Mole](https://github.com/tw93/Mole) 的部分能力，规则与安全保护由本项目维护，使用时无需另行安装 Mole。

两部分通过独立进程通信：Python 的 `AtbSysBridge` 使用 Qt `QProcess` 启动 `atbsys` 子命令，异步接收 JSON 结果或进度，再通过数据模型和 Qt 信号更新界面。耗时扫描在子进程中执行，界面可以继续响应和取消任务。

```text
PySide6 页面 → AtbSysBridge / QProcess → atbsys（Go）
PySide6 页面 ← 数据模型 / Qt 信号     ← JSON 结果与进度
```

新人可以按下面的顺序阅读代码：

| 位置 | 负责什么 |
| --- | --- |
| [ui/system_tools/](src/atbcmder/ui/system_tools/) | 系统工具页面、用户选择与确认 |
| [bridge.py](src/atbcmder/core/atbsys/bridge.py) | 启动子进程、接收输出、处理错误和取消 |
| [schemas.py](src/atbcmder/core/atbsys/schemas.py) / [bridge_installer.py](src/atbcmder/core/atbsys/bridge_installer.py) | JSON 数据模型 / 查找与构建 helper（辅助程序） |
| [src/atbsys-bridge/](src/atbsys-bridge/) | `main.go` 分发命令，`cmd/` 实现功能，`internal/` 提供路径保护和磁盘统计等公共能力 |

界面中的清理、卸载遵循“先扫描或预览 → 用户选择并确认 → 按审核计划执行”。Go 在执行前复核路径、白名单和应用状态，保留受保护或无法确认安全的项目。

### 本地开发

准备好 Python 3.12+ / PySide6 的 `ATBCmder` 环境，以及 Go、Xcode Command Line Tools 后，从仓库根目录执行：

```bash
# 构建当前机器架构的 Go helper
./scripts/build_atbsys.sh

# 启动 Python 界面
PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main

# 独立运行 Go 模块测试
(cd src/atbsys-bridge && go test ./...)
```

构建脚本会更新 `src/atbsys-bridge/bin/atbsys` 和 `~/.local/share/atbcmder/bin/atbsys`；开发时优先查找仓库内的副本。修改 Go 代码后需重新构建；修改 JSON 协议时，也要同步 Python 的数据模型与解析逻辑。

## 版本号管理 (Version Management)

可以使用 `scripts/manage_version.py` 自动化对项目各配置文件及 Release Notes 中的版本号进行统一查询、设置或递增。

### 常用 CLI 命令

- **查看当前各文件版本号状态**
  ```bash
  python scripts/manage_version.py
  # 或
  python scripts/manage_version.py --show
  ```

- **直接设置指定版本号**
  ```bash
  python scripts/manage_version.py 1.0.2
  ```

- **按 SemVer 自动递增版本号 (patch / minor / major)**
  ```bash
  python scripts/manage_version.py --bump patch
  python scripts/manage_version.py --bump minor
  python scripts/manage_version.py --bump major
  ```

- **预览变更 (Dry-run)**
  ```bash
  python scripts/manage_version.py --bump patch --dry-run
  ```

## Linux

Linux 版免费提供，下载地址与 macOS 版相同：<https://storage.aitobox.com/@s/atbcenter/ATBCmder>。

| 格式 | 适用 | 更新方式 |
|---|---|---|
| `ATBCmder-<ver>-x86_64.AppImage` | 任意发行版，下载后 `chmod +x` 即可运行 | 应用内更新（签名校验） |
| `ATBCmder-<ver>-linux-x86_64.tar.gz` | 任意发行版，解压后运行 `ATBCmder` | 应用内更新（签名校验） |
| `atbcmder_<ver>_amd64.deb` | Debian / Ubuntu | 系统包管理器 |
| `atbcmder-<ver>-1.x86_64.rpm` | Fedora / openSUSE | 系统包管理器 |
| AUR `atbcmder-bin` | Arch Linux | AUR 助手（如 `yay`、`paru`） |

macOS 版的 Pro 功能可在 [cmder.aitobox.com](https://cmder.aitobox.com) 或 Mac App Store 获取。Linux 的构建、打包与签名流程见 [BUILD.md](BUILD.md#linux-构建打包与签名)。

## Build

### Python 和 Go 如何一起打包

Python 界面与 Go helper 分别构建，再放入同一个 `.app`；最终用户无需安装 Python 或 Go：

1. **打包界面**：Nuitka 将 Python 主程序、Qt 和资源组装成 `.app`。
2. **加入系统工具**：发布脚本调用 [build_atbsys_bridge.py](scripts/build_atbsys_bridge.py)，从当前 Go 源码构建 `atbsys`，放入 `.app/Contents/MacOS/atbsys`，并保留兼容名称 `mole-bridge`。编译失败会停止打包。
3. **签名与分发**：主程序和 helper 一起完成签名，再按渠道制作 DMG 或 App Store 安装包。App Store 版的 helper 预先编译并配置沙盒继承权限，文件访问仍受系统授权限制。

主程序和 helper 的目标架构需匹配（ARM64 / Intel x86_64）；Universal helper 由两个架构的二进制通过 `lipo` 合并。macOS 构建统一读取 [`.go-version`](src/atbsys-bridge/.go-version) 固定 Go 工具链，并开启 CGO 调用原生系统接口；脚本会检查架构及最低系统版本。面向 macOS 12 打包时，Python / Qt 环境也应遵循 [pyproject.toml](pyproject.toml) 的依赖约束。

### EPUB 阅读器支持与打包体积优化

ATBCmder 默认内置了高级 EPUB 电子书阅读器（基于 `PySide6-WebEngine`）。由于 WebEngine 引擎底层包含完整的 Chromium 浏览器内核，这会导致生成的 DMG 安装包体积显著增加（约增加 300MB）。

如果你更看重极致的轻量化，可以关闭 WebEngine 支持来大幅缩小打包体积（缩小至约 100MB）。此时应用将自动降级使用基于 `QTextBrowser` 的简易版 EPUB 阅读器。你只需要在执行编译脚本前加上环境变量 `BUILD_WEBENGINE=0` 即可：

```bash
# 编译轻量版（体积 ~100MB，使用简易版 EPUB 阅读器）
BUILD_WEBENGINE=0 ./scripts/build_app_dmg.sh

# 默认编译完整版（包含高级 EPUB 阅读器，体积 ~400MB）
./scripts/build_app_dmg.sh
```

#### Build For App store

```
./scripts/build_app_nuitka_for_store.sh
```


#### Build For Local DMG

`Keychain 预存的公证 Profile` 并不是从“钥匙串访问”图形界面直接导出的文件，而是通过 Apple 官方工具 **`xcrun notarytool`** 命令行一次性生成并安全存入 Mac 钥匙串的一个**凭据别名（Profile Name）**。

下面是创建和使用 Keychain 公证 Profile 的标准 3 步教程：

---

### 第一步：生成 Apple ID 的 App 专用密码（App-Specific Password）

苹果出于安全考虑，提交公证时**不能**直接使用您的 Apple ID 登录密码，必须使用“App 专用密码”：

1. 登录 Apple ID 账号管理页面：[appleid.apple.com](https://appleid.apple.com)
2. 找到 **“登录和安全性” (Sign-in and Security)** 模块 -> 点击 **“App 专用密码” (App-Specific Passwords)**。
3. 点击“生成 App 专用密码”，输入名称（例如 `NotaryTool`），生成后系统会给出一串如 `abcd-efgh-ijkl-mnop` 的 16 位密码，复制保存好。

---

### 第二步：使用 `xcrun notarytool` 将凭据存入 Mac 钥匙串

打开终端，运行以下命令（请替换您的 Apple ID 邮箱和第一步获得的 16 位密码）：

```bash
xcrun notarytool store-credentials "ATBCmder-Build-IMG-profile" \
    --apple-id "你的开发者账号邮箱@example.com" \
    --team-id "WC7C59Q92T" \
    --password "abcd-efgh-ijkl-mnop"
```

* **`"ATBCmder-Build-IMG-profile"`**：这是您自己起的凭据别名（名字可以自定义，比如叫 `atbcmder-notary`）。
* **`--team-id`**：您的 Team ID，固定为 `WC7C59Q92T`。

终端执行后会提示 `Validating credentials to Apple notary service...`，验证成功后系统提示 `Credentials saved to Keychain.`，该凭据就会被加密保存在您的 Mac 钥匙串中了。

---

### 第三步：在打包脚本中使用该 Profile

凭据保存好后，以后每次需要编译 + 签名 + 自动公证打包时，只需要在运行脚本前附带 `NOTARY_PROFILE` 变量：

```bash
NOTARY_PROFILE="ATBCmder-Build-IMG-profile" ./scripts/build_app_dmg.sh

# 脚本已经设置好了直接执行就可以

# 构建 ARM64 (Apple Silicon) 架构 DMG 包
./scripts/build_app_dmg.sh arm64

# 构建 Intel x86_64 架构 DMG 包（使用对应架构的 Python / Qt 环境）
./scripts/build_app_dmg.sh x86_64
```

**效果**：
脚本在完成打包和代码签名后，会自动将 DMG 镜像发送给苹果公证服务器，等待公证通过后，自动将公证票据钉入（staple）DMG 文件中。这样用户下载并双击该 DMG 时，macOS Gatekeeper 就会显示安全的绿色允许安装提示！
