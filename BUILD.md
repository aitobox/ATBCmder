# ATBCmder 自动构建与发布指南 (CI/CD)

本文档面向所有开发者，详细介绍了如何从零开始配置 GitHub Actions，实现 ATBCmder 的全自动多架构编译、代码签名、Apple 公证以及 App Store 专用包（PKG）的生成。哪怕你是完全的小白，只要跟着这篇教程一步一步做，也能顺利搭建起一条极其自动化的发布流水线。

## 概览
当你在 GitHub 推送了形如 `v1.x.x` 的标签（Tag）时，GitHub Actions 会全自动执行以下流程：
1. **多架构并发编译**：同时启动 `macos-13` (x86_64) 和 `macos-14` (arm64) 的环境，利用 Nuitka 和构建缓存进行极速 C 级编译。
2. **生成 DMG**：分别为两套架构生成供用户直接下载安装的 `.dmg` 包，并自动向苹果服务器提交公证（Notarization）。
3. **App Store 打大包**：将 x86_64 和 arm64 的核心 `.app` 合并为 Universal 2 胖二进制，注入沙盒描述文件进行深度签名，最终生成用于上架 Mac App Store 的 `.pkg` 包。
4. **自动发布**：自动创建 GitHub Release，并将最终产物挂载供用户下载。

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

## 第三步：触发自动构建流程

环境配置好后，整个构建系统就可以顺畅运转了。以后每次你需要发布新版本时，完全不需要在本地跑脚本，只需要通过 Git 打一个以 `v` 开头的标签（例如 `v1.0.0`）即可：

```bash
# 提交你的代码更改
git add .
git commit -m "Release v1.0.0"
git push origin main

# 打上版本 Tag 并推送
git tag v1.0.0
git push origin v1.0.0
```

## 第四步：收获成果

推送完成后，点击 GitHub 仓库页面顶部的 **Actions** 标签卡。
- 流程大概会花费 5 ~ 30 分钟。
  *(由于我们配置了 CI 缓存，修改代码后的第二次构建时长通常会在 5 分钟以内。)*
- 等待所有打钩变为绿色的 `✅ Success`，系统会自动在仓库的 **Releases** 页面发布一个新版本。
- 你可以从 Releases 直接下载打包好的产物：
  - 📦 `ATBCmder-1.0.0-arm64.dmg`（直接给 M系列 / Apple Silicon 芯片用户安装）
  - 📦 `ATBCmder-1.0.0-x86_64.dmg`（直接给 Intel 芯片用户安装）
  - 📦 `ATBCmder-1.0.0-universal.pkg`（提交版包体：使用官方的 [Transporter](https://apps.apple.com/cn/app/transporter/id1450874784?mt=12) 拖入上传至 App Store Connect 即可上架）。
