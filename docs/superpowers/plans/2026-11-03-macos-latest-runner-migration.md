# GitHub Actions Runner 迁移至 macos-latest 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 GitHub Actions 中的测试与多架构发布工作流中云端 macOS 运行器由硬编码的 `macos-14`/`macos-15` 统一切换为 `macos-latest`，规避镜像淘汰风险，同时保留 x86_64 专用 self-hosted 运行器。

**Architecture:** 采用“生成脚本优先”的端到端同步方案：先修改工作流生成器 `scripts/ci/generate_release_workflow.py` 的云端 ARM64 runner 映射为 `macos-latest`，更新配套单元测试并断言新运行器；再通过脚本重新生成 `.github/workflows/release.yml`，并同步更新 `.github/workflows/test.yml`；最后由工作流 Lint 测试进行全局防回归校验。

**Tech Stack:** Python 3.12, PyYAML, Pytest, GitHub Actions Workflow Syntax

**Spec:** [docs/superpowers/specs/2026-11-03-macos-latest-runner-migration-design.md](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-11-03-macos-latest-runner-migration-design.md)

## Global Constraints

- 所有云端 ARM64 相关的任务运行器声明必须为 `macos-latest`，禁止残留 `macos-14` 或 `macos-15`。
- 所有 x86_64 架构的任务（`testx86.yml`、`build-dmg-x86.yml` 以及 `release.yml` 中的 x86 矩阵项）必须保持 `[self-hosted, macOS, X64]`，严禁篡改。
- 动态 runner 选择逻辑 `inputs.arm_runner == 'self-hosted' && ... || 'macos-latest'` 语法在 YAML 中必须合规且能被 GitHub Actions 正常解析。
- `release.yml` 必须与 `generate_release_workflow.py` 的生成结果 100% 保持一致，无人工手写差异。

## Review Focus

1. `generate_release_workflow.py` 仍生成残留旧 runner：任何参数组合生成的 YAML 中不得出现作为 runner 的 `'macos-14'` 或 `'macos-15'`。
2. 动态表达式分支解析错误：当 `arm_runner == 'cloud'` 时能够正确解析为 `'macos-latest'`，当为 `'self-hosted'` 时仍保留 `["self-hosted", "macOS", "ARM64"]`。
3. `test.yml` 漏改或误改：云端回退分支必须且仅将 `'macos-15'` 变更为 `'macos-latest'`，不影响 self-hosted 分支。
4. `release.yml` 重新生成后丢弃历史重要步骤：重新生成后需比对 diff，确保仅 `runs-on` 与 `os` 字段发生变更，AppKit 链接参数、重试机制等未丢失。
5. CLI 帮助文本与实装不符：`--help` 提示中的默认值及选项说明必须准确反映为 `macos-latest`。

---

### Task 1: 更新工作流生成器及配套单元测试 (TDD)

**Files:**
- Modify: `tests/test_generate_release_workflow.py`
- Modify: `scripts/ci/generate_release_workflow.py`

**Interfaces:**
- Consumes: `generate_workflow_yaml(arch="both", package_type="both", create_release=True, arm_runner="cloud") -> str`
- Produces: 生成的 YAML 文本中云端 ARM64 默认使用 `macos-latest`

- [ ] **Step 1: 在 `tests/test_generate_release_workflow.py` 中编写/更新针对 `macos-latest` 的断言**

更新 `test_generate_workflow_both_both_yes` 和 `test_generate_workflow_arm64_dmg_only_no_release`：
```python
def test_generate_workflow_both_both_yes():
    yaml_str = generate_workflow_yaml(arch="both", package_type="both", create_release=True)
    assert 'LDFLAGS: "-Wl,-needed_framework,AppKit"' in yaml_str
    assert "PySide6>=6.8.0" not in yaml_str
    assert "nuitka==4.2.2" in yaml_str
    assert "macos-latest" in yaml_str
    assert "macos-14" not in yaml_str
    assert "macos-15" not in yaml_str
    ...

def test_generate_workflow_arm64_dmg_only_no_release():
    yaml_str = generate_workflow_yaml(arch="arm64", package_type="dmg", create_release=False)
    data = yaml.safe_load(yaml_str)
    ...
    assert matrix[0]["os"] == "macos-latest"
```

- [ ] **Step 2: 运行测试以确认测试失败 (Fail as expected)**

Run:
```bash
conda run -n ATBCmder pytest tests/test_generate_release_workflow.py -k "test_generate_workflow_both_both_yes or test_generate_workflow_arm64_dmg_only_no_release" -v
```
Expected: FAIL，断言提示 `assert "macos-latest" in yaml_str` 失败或 `matrix[0]["os"] == 'macos-14'`。

- [ ] **Step 3: 修改 `scripts/ci/generate_release_workflow.py` 中的云端 ARM64 runner 映射**

在 `scripts/ci/generate_release_workflow.py` 中：
1. Line 155: `arm_os_spec = "[self-hosted, macOS, ARM64]" if arm_runner == "self-hosted" else "macos-latest"`
2. Line 229: 将表达式中的 `'macos-14'` 替换为 `'macos-latest'`
3. Line 339: 将表达式中的 `'macos-14'` 替换为 `'macos-latest'`
4. Line 445: `runs-on: macos-latest`
5. Line 550: `help="Default runner for arm64 builds: cloud (macos-latest) or self-hosted"`

- [ ] **Step 4: 运行单测确认全部通过 (PASS)**

Run:
```bash
conda run -n ATBCmder pytest tests/test_generate_release_workflow.py -v
```
Expected: 全部 6 个测试 PASSED。

- [ ] **Step 5: 提交更改**

```bash
git add scripts/ci/generate_release_workflow.py tests/test_generate_release_workflow.py
git commit -m "ci: update release workflow generator cloud arm64 runner to macos-latest"
```

---

### Task 2: 重新生成 release.yml，更新 test.yml 并增加 Lint 校验

**Files:**
- Modify: `.github/workflows/release.yml`
- Modify: `.github/workflows/test.yml`
- Modify: `tests/test_ci_workflow_lint.py`

**Interfaces:**
- Consumes: `scripts/ci/generate_release_workflow.py` CLI
- Produces: 规范统一的 `.github/workflows/release.yml` 和 `.github/workflows/test.yml`

- [ ] **Step 1: 在 `tests/test_ci_workflow_lint.py` 中添加工作流 runner 校验测试**

在 `tests/test_ci_workflow_lint.py` 中新增 `test_workflows_use_macos_latest_for_cloud()`：
```python
def test_workflows_use_macos_latest_for_cloud():
    """Verify that test.yml and release.yml use macos-latest and avoid deprecated macos-14/macos-15."""
    with open(".github/workflows/test.yml", "r", encoding="utf-8") as f:
        test_content = f.read()
    assert "macos-latest" in test_content
    assert "macos-15" not in test_content
    assert "macos-14" not in test_content

    with open(".github/workflows/release.yml", "r", encoding="utf-8") as f:
        release_content = f.read()
    assert "macos-latest" in release_content
    assert "macos-15" not in release_content
    assert "macos-14" not in release_content
    # Confirm self-hosted x86 runner is strictly preserved
    assert "[self-hosted, macOS, X64]" in release_content
```

- [ ] **Step 2: 运行 Lint 测试确认失败 (Fail as expected)**

Run:
```bash
conda run -n ATBCmder pytest tests/test_ci_workflow_lint.py -k "test_workflows_use_macos_latest_for_cloud" -v
```
Expected: FAIL，因为工作流尚未更新，存在 `macos-15`。

- [ ] **Step 3: 执行生成脚本重新输出 `release.yml`，并修改 `test.yml`**

1. 执行重新生成命令：
```bash
python scripts/ci/generate_release_workflow.py --arch both --package-type both --create-release yes --output .github/workflows/release.yml
```
2. 编辑 `.github/workflows/test.yml`：
将 Line 28 的 `'macos-15'` 替换为 `'macos-latest'`。

- [ ] **Step 4: 运行 Lint 和回归测试套件确认通过 (PASS)**

Run:
```bash
conda run -n ATBCmder pytest tests/test_ci_workflow_lint.py tests/test_generate_release_workflow.py -v
```
Expected: 所有用例 PASSED。

- [ ] **Step 5: 比对 git diff 确认无非预期改动并提交**

Run:
```bash
git diff .github/workflows/release.yml
```
确认仅 `os` 与 `runs-on` 字段由 `macos-15` 变更为了 `macos-latest`，其余 AppKit / 重试 / 缓存逻辑均完好保留。

Run:
```bash
git add .github/workflows/release.yml .github/workflows/test.yml tests/test_ci_workflow_lint.py
git commit -m "ci: migrate cloud macos test and release workflows to macos-latest"
```
