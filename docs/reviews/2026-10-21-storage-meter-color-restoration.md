# 磁盘空间胶囊颜色恢复

- 原因：`MacStorageMeter._update_colors` 在主题更新后以 `tokens.secondary` 灰色绘制正常使用率。
- 参照 `2.3.8` 恢复正常绿色，保留使用率达到 90% 时的红色警示；用现有对比度函数校正填充色，使其与轨道至少达到 3:1。
- 保留胶囊尺寸、数字、翻译、容量未知时的隐藏逻辑和紧凑模式。
- 原 Pascal 参考：`.doublecmd/src/fmain.pas` 的 `PaintDriveFreeBar` 使用普通颜色及 90% 容量阈值警示颜色。
- 完成 macOS 原生浅色/深色预览、Python 语法解析、差异检查及只读代码审查。未新增或运行测试。
- 同步上一轮工具栏恢复中遗漏的现有高度断言：44 → 52 px。

预览见 [storage-color-restored](default-theme-refinement/storage-color-restored/)。
