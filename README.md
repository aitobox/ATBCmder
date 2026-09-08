# ATBCmder 🚀

[![CI](https://github.com/aitobox/ATBCmder/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/aitobox/ATBCmder/actions/workflows/test.yml)

> **Two panels. Zero clicks.**
>
> **平台支持**：macOS 12.0+（仅支持 Apple Silicon / ARM64 芯片，暂不支持 Intel x86_64 架构）

A modern, keyboard-native dual-panel file manager engineered for macOS power users on Apple Silicon. Fusing classic hotkey workflows with lightning-fast semantic filtering. 


ATBCmder is a hardcore dual-panel file manager built for macOS developers and system administrators. By shedding the bloat of traditional UI and embracing a 100% keyboard-driven paradigm, it grants you absolute control over your environment. Featuring seamless terminal synchronization, cross-platform RPC plugin architecture, and an ultra-fast natural language filtering engine (powered by macOS native mdfind), ATBCmder transforms your file system into a high-speed command center. Never reach for your mouse again.

---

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

## Build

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

# 构建 ARM64 (Apple Silicon) 架构 DMG 包（当前正式支持）
./scripts/build_app_dmg.sh arm64

# 注意：目前正式发布仅支持 Apple Silicon (ARM64) 芯片，x86_64 暂不开放正式支持
# ./scripts/build_app_dmg.sh x86_64
```

**效果**：
脚本在完成打包和代码签名后，会自动将 DMG 镜像发送给苹果公证服务器，等待公证通过后，自动将公证票据钉入（staple）DMG 文件中。这样用户下载并双击该 DMG 时，macOS Gatekeeper 就会显示安全的绿色允许安装提示！
