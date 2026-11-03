# Design Doc: GitHub Actions Runner 迁移至 macos-latest

## 1. 背景与意图 (Intent & Why)
GitHub Actions 逐步下线旧版 macOS 运行器镜像（如 `macos-14`、`macos-13`）。此前项目中部分工作流硬编码了 `macos-14` 或 `macos-15`，容易因镜像生命周期结束而导致 CI/CD 流程中断。
将云端 macOS 运行器统一迁移为 `macos-latest`，使流水线自动跟随 GitHub 官方推荐的最新稳定版运行器，杜绝后续频繁的人工适配与下线风险。

## 2. 目标、非目标与反目标 (Goals, Non-Goals, Anti-Goals)
- **目标 (Goals)**：
  1. 将 `.github/workflows/test.yml` 中的云端 ARM64 测试任务运行器配置更新为 `macos-latest`。
  2. 将 `scripts/ci/generate_release_workflow.py` 中的默认云端 ARM64 运行器及参数说明从 `macos-14` 更新为 `macos-latest`。
  3. 通过生成脚本同步更新 `.github/workflows/release.yml`，使 `dmg-arm64`、`store-arm64`、`build-universal-pkg` 及 `publish-release` 均使用 `macos-latest`。
  4. 同步更新 `tests/test_generate_release_workflow.py` 及相关工作流 lint 测试，确保本地及 CI 测试 100% 通过。
- **非目标 (Non-Goals)**：
  1. 不改动 x86_64 任务：由于 GitHub 官方云端 runner 不再提供免费的现代 macOS x86 镜像，所有 x86 构建与测试任务继续使用 `[self-hosted, macOS, X64]` 自建运行器。
  2. 不改动现有 Nuitka 打包逻辑、签名证书流程、分卷/架构合并脚本等构建核心逻辑。
- **反目标 (Anti-Goals)**：
  1. 杜绝直接手动修改 `release.yml` 而不改动 `generate_release_workflow.py` 导致的“配置漂移”——必须保证脚本重新生成的结果与实际工作流完全一致。

## 3. 约束条件 (Constraints)
- GitHub Actions 的 `macos-latest` 始终为 Apple Silicon (ARM64) 镜像。
- 工作流中保留了 `inputs.arm_runner == 'self-hosted'` 的动态切换能力，逻辑为：当选择 self-hosted 时使用 `["self-hosted", "macOS", "ARM64"]`，否则回退到云端 `macos-latest`。

## 4. 方案对比与选择 (Approaches)
- **方案 A（已选定）**：脚本驱动与工作流端到端同步更新。更新生成器源头代码、重新生成 release 工作流、更新测试工作流、更新单元测试断言。彻底消除配置漂移风险。
- **方案 B（已放弃）**：仅就地替换 YAML 文件中的运行器文本。虽然改动量最小，但破坏了仓库原有的代码生成契约，后续调用脚本会导致意外回退。

## 5. 详细实现细节 (Decisions & Specifications)
1. **`scripts/ci/generate_release_workflow.py`**：
   - 将 `arm_os_spec` 默认解析值从 `macos-14` 改为 `macos-latest`。
   - 将 `runs-on` 动态表达式中的 `'macos-14'` 占位替换为 `'macos-latest'`。
   - 将 `build-universal-pkg` 与 `publish-release` 默认运行器更新为 `macos-latest`。
   - 更新 CLI 参数帮助信息中的描述文本。
2. **`.github/workflows/release.yml`**：
   - 运行生成脚本重新输出，确保与 `generate_release_workflow.py` 一致。
3. **`.github/workflows/test.yml`**：
   - 将 line 28 的 `'macos-15'` 替换为 `'macos-latest'`。
4. **`tests/test_generate_release_workflow.py`**：
   - 调整单测中对 ARM 云端 runner 生成内容的断言期望，验证生成出的 YAML 包含 `macos-latest`。

## 6. 构建者执行项 (Left to the Builder)
- 执行代码修改与文件同步生成。
- 运行 pytest 验证生成器测试与 lint 测试均通过。
- 检查 `git diff` 确保只改动预期的 runner 字符串，无意外格式变更。
