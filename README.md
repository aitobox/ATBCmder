# ATBCmder 🚀

> **Two panels. Zero clicks.**

A modern, keyboard-native dual-panel file manager engineered for macOS power users. Fusing classic hotkey workflows with lightning-fast semantic filtering. 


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
