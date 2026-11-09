# Mac App Store (MAS) 沙盒环境下 OneDrive 及云存储驱动器显示与权限闭环设计

## 1. 意图与背景 (Intent & Why)

在非沙盒（DMG/开源构建）环境下，ATBCmder 的驱动器列表栏（`DriveComboBox`）能够通过 `get_cloud_drives()` 正确识别并列出 OneDrive、Google Drive、Dropbox 及 iCloud Drive 等云存储；
然而在 Mac App Store（MAS）沙盒版本中，用户无法在驱动器栏看到 OneDrive。

经分析，原因在于：
1. **沙盒路径展开失效**：`get_cloud_drives()` 使用了 `os.path.expanduser("~/Library/CloudStorage")`，在沙盒环境下展开为虚拟容器 `$HOME`（即 `~/Library/Containers/<bundle_id>/Data/Library/CloudStorage`），而真实的 OneDrive 位于真实用户主目录下的 `~/Library/CloudStorage`。
2. **沙盒与 TCC 权限边界**：现代云盘接入 macOS `FileProvider` 框架，并不挂载在 `/Volumes`（系统 `psutil.disk_partitions` 看不到）。若沙盒应用尚未被授予真实家目录的安全书签（Security-Scoped Bookmark）或完全磁盘访问权限（Full Disk Access, FDA），直接访问真实路径会被 macOS 内核拦截并抛出 `PermissionError [Errno 1]`。

本方案旨在修复路径穿透问题，并完善驱动器栏在沙盒环境下的权限感知与引导闭环，让 App Store 用户无论是已授权还是未授权状态，都能顺畅使用 OneDrive 等云存储。

---

## 2. 目标、非目标与反向目标 (Goals, Non-Goals, Anti-Goals)

### 目标 (Goals)
1. **真实路径穿透**：将云盘检测逻辑由 `os.path.expanduser` 切换为 `expand_user` / `real_home`，确保在沙盒环境下能正确定位真实系统的 `~/Library/CloudStorage`、`~/Library/Mobile Documents` 及标准家目录同步路径。
2. **沙盒权限容错与感知**：当应用运行于沙盒环境且真实 `~/Library/CloudStorage` 当前未授权时，通过检测已安装的常见云存储客户端（如 `/Applications/OneDrive.app`、`/Applications/Dropbox.app`、`/Applications/Google Drive.app`），提供可感知的云盘引导项。
3. **点击无缝授权闭环**：在驱动器下拉列表选择未授权的云盘驱动器时，主动触发沙盒安全书签授予面板（`PermissionOnboardingDialog`），授权成功后自动刷新驱动器列表并无缝跳转进入。
4. **完全向后兼容**：不破坏非沙盒模式（DMG 构建）以及 Windows/Linux 平台下的既有检测逻辑。

### 非目标 (Non-Goals)
- 不接管云盘客户端本身的同步逻辑或冲突处理（仍由 OneDrive 等官方客户端负责）。
- 不绕过 macOS 系统沙盒机制（完全遵循 Apple App Store Review Guidelines 与 App Sandbox 规范）。

### 反向目标 (Anti-Goals)
- 严禁在驱动器栏刷新时因权限错误弹出打扰用户的阻塞式弹窗。
- 严禁硬编码特定用户个人路径。

---

## 3. 约束条件 (Constraints)
- 必须严格遵循 `src/atbcmder/platform/macos_sandbox.py` 的安全书签与 FDA 探测机制。
- 必须符合 `AGENTS.md` 规范：全部新增/修改 UI 文本均需支持 `tr()` / `safe_tr()` 国际化，测试覆盖率不下降。

---

## 4. 备选方案对比与决策 (Approaches Considered)

- **方案 A：纯路径修复**
  - *做法*：仅将 `drive_utils.py` 中的 `os.path.expanduser` 改为 `expand_user`。
  - *优点*：改动极小。
  - *缺点*：如果用户初次启动时跳过了家目录授权向导，驱动器栏依然没有任何 OneDrive 入口，用户感知不到原因。
- **方案 B：路径修复 + 沙盒权限闭环（已选定）**
  - *做法*：修复路径穿透；沙盒下若检测到已安装云盘或存在云存储但暂未授权时，在驱动器栏展示带引导状态的云盘入口；用户选择时拉起标准授权窗口，授权后立即刷新并进入。
  - *优点*：彻底解决用户疑惑，体验无缝流畅，符合 Mac 原生人机交互指南（HIG）。
- **方案 C：深度集成 FileProvider 扩展协议**
  - *做法*：调用私有或低层 FileProvider API。
  - *缺点*：MAS 审核风险高，复杂度过大。

---

## 5. 详细实现设计 (Detailed Design)

### 5.1 `src/atbcmder/utils/drive_utils.py`
1. 导入 `atbcmder.utils.path_utils.expand_user` 与 `real_home`。
2. 在 `get_cloud_drives()` 中：
   - 将 `icloud_path`、`cs_dir`、`home_sync_names` 中的 `os.path.expanduser(...)` 替换为 `expand_user(...)`。
   - 在 macOS 沙盒下，使用 `is_dir_readable(cs_dir)` 判断是否可枚举。
   - 若 `cs_dir` 可读，照常枚举各个 `OneDrive-*`、`Google Drive` 等云盘子目录。
   - 若不可读（沙盒未授权），检查是否存在已安装的常见云盘（如 `/Applications/OneDrive.app`）或历史已存在路径，注入未就绪状态（`needs_auth=True`）的 `VolumeInfo`。

### 5.2 `src/atbcmder/ui/file_panel.py`
1. 在 `_refresh_drive_list()` 中：
   - 如果云盘项属于待授权状态，格式化显示为例如 `☁️ OneDrive (需要授权)`。
2. 在 `_on_drive_combo_changed()` 中：
   - 检测目标路径；如果沙盒下目标路径不可读（`not is_dir_readable(path)`）：
   - 触发 `PermissionOnboardingDialog(self, target_path=path)`。
   - 授权成功后，触发 `self._refresh_drive_list()` 并让当前 panel 导航至该云盘路径。

---

## 6. 测试策略与交付物 (Verification & Tests)
- 新增/补充单元测试：
  - 测试沙盒环境（模拟 `APP_SANDBOX_CONTAINER_ID`）下 `get_cloud_drives()` 正确返回真实主目录下的 OneDrive 路径。
  - 测试未授权与已授权场景下 `get_cloud_drives()` 的返回结果与标记。
  - 测试 `DriveComboBox` 选中未授权云盘时的授权引导逻辑与刷新。
- 确保既有 33+ 测试集完全通过。
