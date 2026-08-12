# APP 升级机制设计文档

**日期**: 2026-08-11
**功能**: Help → Check for Updates（联网检查并自动安装 macOS DMG 升级包）
**状态**: 已审批，待实现

---

## 背景

ATBCmder 目前的 Help 菜单中有一个 "Check for New Version" 菜单项，但它仅显示本地 Release Notes，并不联网检查更新。本设计新增一套完整的自动升级机制，支持从指定下载页面检测最新版本、下载 DMG、自动安装并重启 APP。

---

## 需求汇总

| # | 需求 |
|---|------|
| 1 | 在 Help 菜单新增 "Check for &Updates" 菜单命令 |
| 2 | 将现有 "Check for New Version" 重命名为 "Release &Notes"（行为不变） |
| 3 | 点击后联网请求配置的 check_url，解析页面中所有 .dmg 文件链接 |
| 4 | 从 DMG 文件名中提取版本号（格式 ATBCmder-x.y.z.dmg），取最新版本 |
| 5 | 与当前运行版本做 semver 比较，若远端版本更新则提示用户升级 |
| 6 | 用户同意后，显示带进度条的下载对话框（含速度、大小、可取消） |
| 7 | 下载完成后自动执行 macOS 安装流程，重启 APP |
| 8 | check_url 在配置文件 atbcmder.xml 中可自由修改 |

---

## 架构概览

```
用户点击 Help → Check for Updates
         │
         ▼
  CheckUpdateDialog          ← ui/upgrade_dialog.py
  (显示"检查中..." spinner)
         │
         ▼
  FetchWorker (QThread)      ← core/upgrade_manager.py
  HTTP GET check_url → 正则解析 .dmg 链接 → 提取版本号 → 返回 VersionInfo
         │
    ┌────┴────────┐
  已是最新      发现新版本
    │                │
  提示消息      提示版本号 + "下载并安装" 按钮
                     │
                     ▼
           DownloadProgressDialog
           (进度条、速度 KB/s、已下载/总大小、可取消)
                     │
                     ▼
           InstallWorker (QThread)
           hdiutil attach → rsync .app /Applications/ → hdiutil detach → 重启
```

---

## 模块设计

### 1. core/config.py — 新增 upgrade 配置节

在 _DEFAULTS 字典中新增：

```python
"upgrade": {
    "check_url": "https://storage.aitobox.com/@s/bNAshV6G/ATBCmder",
    "download_dir": "",        # 空字符串 = 使用系统临时目录
    "auto_check_on_startup": True,   # 启动时自动检查更新
}
```

访问方式：cfg.get("upgrade/check_url")

---

### 2. core/upgrade_manager.py — 新建文件

#### 数据模型

```python
@dataclass
class VersionInfo:
    version: str        # e.g. "1.2.3"
    download_url: str   # 完整下载 URL
    filename: str       # e.g. "ATBCmder-1.2.3.dmg"
```

#### 核心函数/类

| 函数/类 | 职责 |
|---|---|
| parse_version_from_filename(filename) | 正则提取版本号，pattern: ATBCmder[-_]?(\d+\.\d+\.\d+).*\.dmg |
| compare_versions(v1, v2) -> int | semver 三段整数比较，返回 -1/0/1 |
| fetch_latest_version(url, timeout) | HTTP GET 页面，正则解析 href 中的 .dmg 链接，返回最新 VersionInfo |
| FetchWorker(QThread) | 后台执行 fetch，emit result_ready / error 信号 |
| DownloadWorker(QThread) | 分块下载（8KB chunk），emit progress / finished / error，支持 cancel() |
| install_dmg(dmg_path) | macOS 安装流程 |

#### macOS 安装流程

1. hdiutil attach -nobrowse -quiet <dmg_path> → 解析挂载点
2. 找到挂载卷中的 ATBCmder.app
3. cp -R "/Volumes/.../ATBCmder.app" "/Applications/"（直接覆盖）
4. hdiutil detach <mount_point> -quiet
5. 删除临时 dmg 文件
6. 重启 APP via os.execv(sys.executable, sys.argv)

异常处理：
- CalledProcessError → 回退 open <dmg_path>
- 权限错误 → 尝试 osascript 提权；失败则提示用户手动操作
- 非 macOS → QDesktopServices.openUrl(check_url)

---

### 3. ui/upgrade_dialog.py — 新建文件

#### CheckUpdateDialog(QDialog)

| 状态 | UI 表现 |
|---|---|
| checking | spinner + "正在检查更新..." + Cancel 按钮 |
| up_to_date | "当前已是最新版本 x.y.z" + Close 按钮 |
| update_available | 版本对比信息 + "下载并安装" 按钮 + "取消" 按钮 |
| error | 错误信息 + Close 按钮 |

#### DownloadProgressDialog(QDialog)

- QProgressBar：百分比
- Label：已下载 X.X MB / Y.Y MB
- Label：速度 X.X MB/s
- 取消按钮：DownloadWorker.cancel() + 清理临时文件
- 下载完成：确认框 → 确认则安装，取消则保留 dmg

---

### 4. ui/main_window.py — 菜单变更

Help 菜单（约第 1780 行）：
- "Check for New Version" → 重命名为 "Release &Notes"，注册为 cm_ReleaseNotes
- 新增："Check for &Updates"，注册为 cm_CheckForUpdates

新增方法：
```python
def cmd_CheckForUpdates(self) -> None:
    from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
    dlg = CheckUpdateDialog(self)
    dlg.exec()
```

---

## 边缘情况处理

| 情况 | 处理方式 |
|---|---|
| 网络不通 / 超时 (>10s) | 显示"无法连接到更新服务器" |
| 页面无 .dmg 链接 | 显示"暂无可用版本信息" |
| 文件名版本格式不符 | 跳过，继续解析其他链接 |
| 下载中断 / 取消 | 删除临时 dmg，正常关闭 |
| 写 /Applications/ 权限不足 | 尝试 osascript 提权；失败则 open dmg + 提示手动 |
| APP 未在标准路径 | 检测 sys.executable 路径，fallback 到 open dmg |
| 非 macOS 平台 | 提示 + openUrl(check_url) |
| 多次点击 | 单例保护，不重复打开对话框 |
| 磁盘空间不足 | 下载前检查，不足时提前提示 |

---

## 文件清单

| 操作 | 文件 |
|---|---|
| MODIFY | src/atbcmder/core/config.py |
| NEW | src/atbcmder/core/upgrade_manager.py |
| NEW | src/atbcmder/ui/upgrade_dialog.py |
| MODIFY | src/atbcmder/ui/main_window.py |
| NEW | tests/test_upgrade_manager.py |

---

## 验证计划

### 自动化测试

```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_upgrade_manager.py -v
```

测试用例：
- test_parse_version_from_filename
- test_compare_versions
- test_fetch_latest_mocked（mock HTTP）
- test_fetch_empty_page
- test_fetch_network_error

### 手动验证

1. Help → Check for Updates → 确认检查流程和 UI 状态切换正常
2. 验证进度对话框显示速度/大小
3. 验证取消后临时文件被清理
4. 验证 Help → Release Notes 仍正常

---

## 依赖

无新增第三方依赖，全部使用 Python 标准库（urllib.request、re、subprocess）。
