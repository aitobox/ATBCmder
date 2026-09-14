# ATBCmder 自动构建与发布指南 (CI/CD)

本文档面向所有开发者，详细介绍了如何从零开始配置 GitHub Actions，实现 ATBCmder 的全自动多架构编译、代码签名、Apple 公证以及 App Store 专用包（PKG）的生成。哪怕你是完全的小白，只要跟着这篇教程一步一步做，也能顺利搭建起一条极其自动化的发布流水线。

## 概览（云端 + 本地混合构建架构）
当你在 GitHub 推送了形如 `v1.x.x` 的标签（Tag）时，GitHub Actions 会全自动执行以下混合流水线：
1. **ARM64 编译（GitHub 云端）**：由云端 `macos-14` (Apple Silicon) 自动并发编译 `arm64` 的 DMG 和 App Store 中间包。
2. **x86_64 编译（本地 Intel Mac）**：由你本地闲置的 Intel Mac 挂载的 Self-Hosted Runner 极速编译 `x86_64` 的 DMG 和 App Store 中间包（免排队、完全零花费）。
3. **App Store 打大包（GitHub 云端）**：云端自动下载两端的产物，执行 `lipo` 合并为 Universal 2 胖二进制，注入沙盒描述文件进行深度签名，最终生成用于上架 Mac App Store 的 `.pkg` 包。
4. **自动发布（GitHub 云端）**：自动创建 GitHub Release，并将 3 个最终产物挂载供下载。

---

## 第一步：准备必须的 Apple 开发者凭证
要完成 macOS 平台的自动签名和公证，你需要一个付费的 **Apple Developer** 账号，并在本地 Mac 的“钥匙串访问 (Keychain Access)”中安装以下 3 个证书：
1. `Developer ID Application` (用于 DMG 的外发签名和公证)
2. `3rd Party Mac Developer Application` (用于 Mac App Store 包体的内部深度签名)
3. `3rd Party Mac Developer Installer` (用于 Mac App Store PKG 安装包的外层签名)

---

## 第二步：配置 GitHub Repository Secrets（核心！）

在 GitHub 仓库中，进入 **Settings** -> **Secrets and variables** -> **Actions**，你需要逐一点击绿色的 `New repository secret`，添加以下 6 个非常关键的环境变量：

### 1. APPLE_ID
- **说明**：你用于登录 Apple Developer 的苹果账号邮箱（如 `your.name@example.com`）。
- **用途**：用于 `notarytool` 向苹果服务器提交 DMG 的自动化公证。

### 2. APPLE_PASSWORD
- **说明**：App 专用密码 (App-Specific Password)，**注意，绝对不是你的 Apple ID 登录密码**！
- **获取方式**：
  1. 登录 [appleid.apple.com](https://appleid.apple.com/)。
  2. 在“登录和安全”板块，找到“App 专用密码 (App-Specific Passwords)”。
  3. 点击生成一个，例如命名为 `GitHub Actions CI`，会得到一串类似 `abcd-efgh-ijkl-mnop` 的字符，复制并填入 Secret。

### 3. APPLE_TEAM_ID
- **说明**：你开发者账号所属团队的 10 位字母数字组合（如 `WC7C59Q92T`）。
- **获取方式**：登录 [Apple Developer 控制台](https://developer.apple.com/account)，在页面右上角你的名字下方可以找到。

### 4. MAC_CERTS_P12_BASE64
- **说明**：包含了签名证书及私钥的 P12 文件的 Base64 纯文本格式。
- **获取方式**：
  1. 打开 Mac 上的“钥匙串访问 (Keychain Access)”应用。
  2. 选中左侧的“登录”钥匙串和顶部的“我的证书”。
  3. 同时按住 `Command` 键，选中前面提到的那 **3个证书**。
  4. 右键点击它们 -> “导出 3 个项目...”。格式选择 `.p12`，命名为 `certs.p12` 并保存在下载文件夹（Downloads）中。
  5. 系统会要求你设置一个保护密码（这就是下一个 Secret `MAC_CERTS_PASSWORD` 的值）。
  6. 打开终端 (Terminal)，执行以下命令将其转为 Base64 并自动复制到剪贴板：
     ```bash
     base64 -i ~/Downloads/certs.p12 | pbcopy
     ```
  7. 回到 GitHub，将剪贴板内的一大堆字符粘贴到 Secret 内容框中。

### 5. MAC_CERTS_PASSWORD
- **说明**：你在刚才导出 `.p12` 文件时，自己手动输入的那个保护密码。
- **获取方式**：直接填入刚才设置的密码纯文本即可。

### 6. MAC_PROVISION_PROFILE_BASE64
- **说明**：用于 Mac App Store 沙盒机制授权的描述文件 (Provisioning Profile) 的 Base64 纯文本。
- **获取方式**：
  1. 登录 [Apple Developer 控制台](https://developer.apple.com/account/resources)。
  2. 在 **Identifiers** 中确认存在 Bundle ID 为 `com.aitobox.atbcmder` 的 App ID，并且点击进入它的详情页，在 `Capabilities` 列表里勾选了 **App Sandbox** (应用沙盒)。
  3. 在左侧 **Profiles** 菜单点击 `+` 号新建一个描述文件。
  4. 类型选择 `Mac App Store` (位于 Distribution 分类下) -> 点击 Continue。
  5. 选择刚刚的 App ID (`com.aitobox.atbcmder`) -> 选择你的 `3rd Party` 证书。
  6. 命名为 `ATBCmder_MAC_Profile` 并点击 Download，会下载一个 `.provisionprofile` 文件到电脑。
  7. 打开终端，执行命令将下载的文件转为 Base64 并自动复制：
     ```bash
     base64 -i ~/Downloads/ATBCmder_MAC_Profile.provisionprofile | pbcopy
     ```
  8. 粘贴进 GitHub Secret。

---

## 第三步：将本地 Intel Mac 挂载为 Self-Hosted Runner（3分钟搞定）

> **为什么需要这一步？**
> GitHub 官方已经全网废弃/关停了免费的 Intel x86_64 macOS 虚拟机。如果你在云端排队，会永久卡在 `Waiting for a runner`。
> 将本地的 Intel Mac 作为编译节点，不仅永远不用排队，而且本地 CPU 编译速度快数倍，完全不扣 GitHub Actions 额度！

在你的本地 **Intel Mac** 电脑上操作：

1. **环境准备**：
   确保你的 Intel Mac 安装了 Xcode Command Line Tools 和 Python 3.12：
   ```bash
   xcode-select --install
   # 确认 python3 或 brew 存在
   ```

2. **获取 Runner 安装脚本**：
   - 打开 GitHub 仓库页面，点击 **Settings** -> **Actions** -> **Runners**。
   - 点击右上角绿色的 **"New self-hosted runner"**。
   - **Runner image** 选择 `macOS`，**Architecture** 选择 `x64`。

3. **在 Intel Mac 终端运行配置命令**：
   直接复制 GitHub 网页上为你生成的命令逐行执行（类似如下）：
   ```bash
   # 1. 创建目录并下载 runner
   mkdir actions-runner && cd actions-runner
   curl -o actions-runner-osx-x64-2.322.0.tar.gz -L https://github.com/actions/runner/releases/download/v2.322.0/actions-runner-osx-x64-2.322.0.tar.gz
   tar xzf ./actions-runner-osx-x64-2.322.0.tar.gz

   # 2. 配置并连接仓库（token 在 GitHub 网页上自动生成）
   ./config.sh --url https://github.com/aitobox/ATBCmder --token YOUR_REGISTRATION_TOKEN

   # 3. 启动监听（直接回车接受所有默认设置即可）
   ./run.sh
   ```
   *控制台输出 `Listening for Jobs` 时，表示你的 Intel Mac 已经就绪，时刻准备接收打包任务！*

   > 💡 **长期后台运行小贴士**：如果希望关闭终端窗口依然在后台运行，可以执行：
   > ```bash
   > ./svc.sh install
   > ./svc.sh start
   > ```

---

## 第四步：触发自动构建流程

环境配置好后，整个构建系统就可以顺畅运转了。以后每次你需要发布新版本时，完全不需要在本地跑脚本，只需要通过 Git 打一个标签（支持 `1.8.0` 或 `v1.8.0`）即可：

```bash
# 提交你的代码更改
git add .
git commit -m "Release 1.8.0"
git push origin main

# 打上版本 Tag 并推送（支持 1.8.0 或 v1.8.0）
git tag 1.8.0
git push origin 1.8.0
```

## 第五步：收获成果

推送完成后，点击 GitHub 仓库页面顶部的 **Actions** 标签卡。
- 流程大概会花费 5 ~ 30 分钟。
  *(由于我们配置了 CI 缓存，修改代码后的第二次构建时长通常会在 5 分钟以内。)*
- 等待所有打钩变为绿色的 `✅ Success`，系统会自动在仓库的 **Releases** 页面发布一个新版本。
- 你可以从 Releases 直接下载打包好的产物：
  - 📦 `ATBCmder-1.0.0-arm64.dmg`（直装版：直接给 M系列 / Apple Silicon 芯片用户安装）
  - 📦 `ATBCmder-1.0.0-x86_64.dmg`（直装版：直接给 Intel 芯片用户安装）
  - 📦 `ATBCmder-1.0.0-arm64.pkg`（App Store 版：ARM64 独立架构安装/提交包）
  - 📦 `ATBCmder-1.0.0-universal.pkg`（App Store 版：Universal 双架构提交包，使用官方 [Transporter](https://apps.apple.com/cn/app/transporter/id1450874784?mt=12) 拖入上传即可）。

---

## 第六步：定制发布配置（使用 macos-release-builder Skill）

如果需要根据团队或项目需求调整发布流水线（例如：仅针对 ARM 架构打包、只生成 DMG 安装包而不生成 App Store PKG 包、或者修改 Self-Hosted Runner 标签），你可以使用项目专用的 Skill 或生成脚本快速定制：

### 方式一：在 AI 对话中调用 Skill
直接在对话中输入：
> 请调用 `macos-release-builder` 帮我定制打包配置

AI 将主动向你询问 3 个配置问题：
1. **适配架构**：`arm`（仅 Apple Silicon）、`x86`（仅 Intel）还是 `both`（两者都支持，App Store 版自动打为 Universal 胖二进制）
2. **打包格式**：`dmg`（本地直装包）、`pkg`（App Store 专用包）还是 `both`
3. **自动 Release**：推送 Tag 时是否自动创建 GitHub Release（`yes` / `no`）

确认后将自动更新 `.github/workflows/release.yml`。

### 方式二：通过命令行快速生成
在项目根目录下直接运行生成脚本：
```bash
# 示例 1: 仅打包 ARM64 DMG 安装包，推送 Tag 时自动发布 Release
python scripts/ci/generate_release_workflow.py --arch arm64 --package-type dmg --create-release yes

# 示例 2: 全量打包（ARM64 + x86_64，DMG + PKG，自动 Release）
python scripts/ci/generate_release_workflow.py --arch both --package-type both --create-release yes

# 示例 3: 自定义 x86_64 运行器标签（例如使用专用的 runner label）
python scripts/ci/generate_release_workflow.py --arch both --package-type both --x86-runner "my-intel-mac"
```

---

## 附录：使用 GitHub Enterprise 纯云端构建 (`release-enterprise.yml`)

如果你拥有 **GitHub Enterprise** 套餐，可以使用我们专为你准备的纯云端工作流：
- **文件路径**：`.github/workflows/release-enterprise.yml`
- **特点**：x86_64 任务直接调度官方云端的 `macos-13` 镜像，arm64 调度 `macos-14`，全流程 100% 运行在 GitHub 云端。
- **手工触发方法**：
  1. 进入 GitHub 仓库 -> **Actions** 页面。
  2. 在左侧列表中点击 **"Release Multi-Architecture Build (Enterprise Cloud macos-13)"**。
  3. 点击右侧 **"Run workflow"** 下拉按钮。
  4. 可选填写版本 Tag（如 `v1.8.0-enterprise`；若留空则只编译并生成 Artifacts 供下载验证，不向 Releases 发布），然后点击绿色的 **"Run workflow"** 即可开始纯云端构建！

---

## 原生授权模块编译与打包 (Swift ATBLicenseKit)

ATBCmder 使用原生 Swift 模块（`swift/ATBLicenseKit`）结合 Apple **StoreKit 2** 与 **Keychain Services** 实现应用内购买 (IAP) 终身授权验证与防篡改 90 天试用期管理。

### 1. 本地编译与单元测试

确保系统安装了 Xcode 15+ 或 Command Line Tools（包含 Swift 5.9+）：

```bash
# 1. 编译 Release 动态链接库 (libATBLicenseKit.dylib)
./swift/build.sh
```

该脚本会进入 `swift/ATBLicenseKit` 目录执行 `swift build -c release`，并将生成的动态库输出至 `swift/build/libATBLicenseKit.dylib`。

运行 Swift 原生单元测试：
```bash
cd swift/ATBLicenseKit
swift test
```

### 2. 本地沙盒测试配置 (StoreKit Configuration)

本地开发和调试 StoreKit 2 购买流程时，无需连接真实 App Store：
- 配置文件位于 `swift/ATBLicenseKit/ATBLicenseKit.storekit`
- 配置了非消耗型（Non-Consumable）终身买断商品：`com.aitobox.atbcmder.lifetime`
- 在 Xcode 中打开该文件可自由模拟购买成功、购买失败、恢复购买等各种沙盒交易场景。

### 3. Python 层动态库查找机制

Python 层的 `LicenseService`（`src/atbcmder/core/license_service.py`）通过 `ctypes` 桥接，按以下优先级自动加载动态库：
1. **打包后 App Bundle**：`{app_bundle}/Contents/Frameworks/libATBLicenseKit.dylib`
2. **本地开发仓库**：`{project_root}/swift/build/libATBLicenseKit.dylib`
3. **降级策略**：若两者均不存在（例如在未编译原生库的开发环境或非 macOS 平台），安全降级为激活试用状态，保证应用完全可用且不阻断任何基础功能。

### 4. 打包与签名集成

在应用打包流程中：
1. 先调用 `./swift/build.sh` 编译生成目标架构的 `libATBLicenseKit.dylib`。
2. 将动态库拷贝到应用包体中：
   ```bash
   mkdir -p "$APP_BUNDLE/Contents/Frameworks"
   cp swift/build/libATBLicenseKit.dylib "$APP_BUNDLE/Contents/Frameworks/"
   ```
3. 在代码签名脚本（`package_store_pkg.sh` / `build_target.sh`）中，对 `Contents/Frameworks/` 下的动态库进行代码签名，随后完成外层 App 沙盒签名与 PKG 封装。

