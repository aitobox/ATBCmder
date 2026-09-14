# Task 30: App Store IAP 付费授权系统

## Overview

为 ATBCmder 引入 Mac App Store 内购（IAP）付费系统。默认策略：用户可免费使用 90 天；到期后应用功能完全可用，但在每次启动时弹出付费提示，并在状态栏显示标记。用户可随时选择一次性买断（Lifetime License）解锁永久授权，消除所有提示。

## Status

| 属性 | 值 |
|------|----|
| 优先级 | 🔴 High |
| 状态 | 🔲 Not Started |
| 渠道 | Mac App Store（MAS）|
| IAP 类型 | Non-Consumable（非消耗型，一次性买断）|

## Requirements

### 功能需求

| # | 需求 | 详细说明 |
|---|------|---------|
| R1 | 90 天免费试用 | 从 App Store Receipt 首次验证时间起算（服务器时间，防本地篡改） |
| R2 | 到期后功能不锁定 | 试用期结束后应用所有功能仍完全可用 |
| R3 | 启动时弹出提示 | 试用到期后，每次启动自动显示 PaywallDialog（非阻塞） |
| R4 | 状态栏标记 | 试用期内显示剩余天数；到期后显示"已到期·点击购买"；已购买则无标记 |
| R5 | 一次性买断 | Non-Consumable IAP，同一 Apple ID 所有 Mac 设备共享授权 |
| R6 | 恢复购买 | 支持 `restorePurchases`，换设备或重装后可恢复 |
| R7 | Family Sharing | 遵从 Apple 默认 Family Sharing 策略（由 MAS 自动处理） |
| R8 | 价格动态获取 | 从 StoreKit 拉取本地化价格显示，不硬编码 |
| R9 | 防篡改 | 安装日期存入 Keychain（写一次不可覆盖），优先使用 StoreKit Transaction 服务器时间 |
| R10 | i18n | 所有用户可见字符串使用 `tr()` 包裹 |
| R11 | 开发降级 | dylib 不存在时（CI/开发环境）返回 `TRIAL_ACTIVE`，不阻断开发流程 |

### 非功能需求

- 启动时许可检查 ≤ 10ms（同步路径，读 Keychain 缓存）
- Swift dylib 仅依赖 Apple 系统框架（StoreKit、Security），不引入第三方库
- 购买失败错误信息内联显示，不弹新窗口

## Architecture

### 分层设计

```
┌─────────────────────────────────────────────────────────────┐
│                     Python / PySide6 层                      │
│                                                              │
│  main.py ──► LicenseService ──► PaywallDialog               │
│                    │                  │                      │
│              state_changed        StatusBarBadge             │
│              Signal(Qt)           (main_window.py)           │
└──────────────────────────┬──────────────────────────────────┘
                           │  ctypes FFI (C ABI)
┌──────────────────────────▼──────────────────────────────────┐
│              ATBLicenseKit.dylib (Swift)                     │
│                                                              │
│  LicenseBridge.swift   ← C ABI 导出（5 个函数）              │
│  LicenseChecker.swift  ← StoreKit 2 + Keychain 逻辑         │
│  KeychainStore.swift   ← Keychain 读写封装                   │
└─────────────────────────────────────────────────────────────┘
```

### 许可状态机

```
              ┌──────────┐
   首次启动    │  UNKNOWN │ ← dylib 找不到 / Receipt 未就绪
              └────┬─────┘
                   │ atb_refresh() 完成
                   ▼
              ┌─────────────┐
              │ TRIAL_ACTIVE│ ← 已安装 < 90 天
              └──────┬──────┘
                     │ 90 天后
                     ▼
              ┌──────────────┐
              │TRIAL_EXPIRED │ ← 已安装 ≥ 90 天，未购买
              └──────┬───────┘
                     │ purchase() / restore() 成功
                     ▼
              ┌──────────┐
              │ LICENSED  │ ← 已购买，永久有效
              └──────────┘
```

### C ABI 接口（ATBLicenseKit.dylib）

```c
// 同步查询状态（≤ 10ms，读 Keychain 缓存）
// 返回: 0=UNKNOWN 1=TRIAL_ACTIVE 2=TRIAL_EXPIRED 3=LICENSED
int  atb_check_license(void);

// 异步发起购买，在后台线程完成后调用 callback
// result: 0=失败 1=成功; error: NULL 或错误描述（需 atb_free_string 释放）
void atb_purchase(void (*callback)(int result, const char* error));

// 异步恢复购买
void atb_restore(void (*callback)(int result, const char* error));

// 异步刷新 Receipt（UNKNOWN 状态时触发）
void atb_refresh(void (*callback)(int result));

// 释放 Swift 分配的 C 字符串
void atb_free_string(char* ptr);
```

### Keychain 存储

| Key | Value | 访问控制 |
|-----|-------|---------|
| `com.aitobox.atbcmder.install_date` | ISO-8601 UTC 字符串 | `kSecAttrAccessibleAfterFirstUnlock`，不同步 iCloud，写一次不可覆盖 |
| `com.aitobox.atbcmder.licensed` | `"1"` | 同上，购买成功后写入，冗余缓存加速启动 |

### dylib 查找顺序（LicenseService）

```
1. {app_bundle}/Contents/Frameworks/ATBLicenseKit.dylib  ← 打包后
2. {repo_root}/swift/build/ATBLicenseKit.dylib           ← 开发调试
3. 均不存在 → 降级返回 TRIAL_ACTIVE（不阻断）
```

### UI 组件

**PaywallDialog：**
```
┌──────────────────────────────────────────────────┐
│  🎉  感谢使用 ATBCmder                            │
│                                                  │
│  您的 90 天免费试用已结束。                         │
│  ATBCmder 功能仍然完全可用。                        │
│                                                  │
│  支持开发者，解锁永久授权：                          │
│  ┌────────────────────────────────┐              │
│  │  ¥XX  一次买断，终身使用         │             │
│  └────────────────────────────────┘              │
│                                                  │
│  [  稍后再说  ]        [ 立即购买 ]  [恢复购买]    │
└──────────────────────────────────────────────────┘
```

**状态栏标记（StatusBarBadge）：**

| 状态 | 标记 |
|------|------|
| `TRIAL_ACTIVE` | 🟡 `试用期 · 剩余 N 天`（点击打开 PaywallDialog） |
| `TRIAL_EXPIRED` | 🔴 `已到期 · 点击购买`（点击打开 PaywallDialog） |
| `LICENSED` | 无标记 |
| `UNKNOWN` | 无标记（静默等待 refresh） |

## Implementation Plan

### Phase 1：Swift ATBLicenseKit 模块

1. 创建 `swift/ATBLicenseKit/Package.swift`（Swift Package，targets: dylib）
2. 实现 `KeychainStore.swift`：
   - `readInstallDate() -> Date?`
   - `writeInstallDate(_ date: Date) -> Bool`（写一次不可覆盖）
   - `readLicensed() -> Bool` / `writeLicensed()`
3. 实现 `LicenseChecker.swift`：
   - `checkStatus() -> Int32`（同步，读 Keychain）
   - `purchase(callback:)` / `restore(callback:)` / `refresh(callback:)`（StoreKit 2 async）
   - 首次安装日期从 `Transaction.currentEntitlements` 取最早 `purchaseDate`，写入 Keychain
4. 实现 `LicenseBridge.swift`：导出 C ABI 函数
5. 编写 XCTest：Keychain 边界、90 天边界、StoreKit Configuration File 沙盒购买
6. 配置 `swift/build.sh`：`swift build -c release`，输出 dylib 到 `swift/build/`

### Phase 2：Python LicenseService

1. 创建 `src/atbcmder/core/license_service.py`
2. `LicenseState` 枚举（UNKNOWN / TRIAL_ACTIVE / TRIAL_EXPIRED / LICENSED）
3. `LicenseService(QObject)` 单例：ctypes 桥、状态缓存、Qt 信号、异步回调跳主线程
4. 环境变量 `ATB_LICENSE_MOCK` 支持（CI/测试用）
5. `get_license_service() -> LicenseService` 全局单例访问器
6. 编写 `tests/test_license_service.py`

### Phase 3：UI 组件

1. 创建 `src/atbcmder/ui/paywall_dialog.py`：PaywallDialog + 动态价格 + 购买中 spinner + 内联错误
2. 修改 `src/atbcmder/ui/main_window.py`：`_setup_license_badge()` + `_update_license_badge()`
3. 修改 `src/atbcmder/main.py`：启动拦截 + TRIAL_EXPIRED 时延迟 500ms 弹窗 + UNKNOWN 时触发 refresh
4. 编写 `tests/test_paywall_dialog.py`

### Phase 4：构建集成 & MAS 审核准备

1. 更新 `BUILD.md`：Swift 构建步骤，dylib 打包位置
2. App Store Connect：创建 Non-Consumable IAP，Product ID: `com.aitobox.atbcmder.lifetime`
3. Xcode Project 开启 In-App Purchase entitlement
4. 创建 `.storekit` 配置文件用于本地沙盒测试
5. MAS 沙盒账号走完整购买流程验收

## Dependencies

| 依赖 | 类型 | 说明 |
|------|------|------|
| Swift 5.9+ | 构建时 | macOS 14 SDK 已包含 StoreKit 2 |
| Xcode 15+ | 构建时 | 构建 dylib |
| StoreKit.framework | 运行时 | Apple 系统框架，无需额外安装 |
| Security.framework | 运行时 | Keychain API |
| ctypes | 运行时 | Python 标准库 |

## Files Affected

### 新建
- `swift/ATBLicenseKit/Package.swift`
- `swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseBridge.swift`
- `swift/ATBLicenseKit/Sources/ATBLicenseKit/LicenseChecker.swift`
- `swift/ATBLicenseKit/Sources/ATBLicenseKit/KeychainStore.swift`
- `swift/ATBLicenseKit/Tests/ATBLicenseKitTests/LicenseCheckerTests.swift`
- `swift/ATBLicenseKit/ATBLicenseKit.storekit`
- `swift/build.sh`
- `src/atbcmder/core/license_service.py`
- `src/atbcmder/ui/paywall_dialog.py`
- `tests/test_license_service.py`
- `tests/test_paywall_dialog.py`

### 修改
- `src/atbcmder/main.py` — 启动拦截、LicenseService 初始化
- `src/atbcmder/ui/main_window.py` — 状态栏标记
- `BUILD.md` — Swift 构建步骤说明
