CurrentVersion: 1.3.1

Release Note:
===========

## 1.3.1 (2026-08-01)

- 修复 macOS 沙盒下因 `os.access` 校验导致误判“完全磁盘访问权限已授予”的问题
- 修复并发后台任务状态交错干扰问题
- 补充无回收站删除确认对话框中批量操作复选框的中文翻译
- 增加与更新代码审查优化审计 Agent Skill

## 1.3.0 (2026-08-01)

- 核心传输引擎：实现跨进程隔离的文件传输引擎 (ProcessTransferWorker & ProcessIOEngine)，彻底解决大文件/Samba 传输阻塞 UI 主线程问题
- 传输性能优化：加入 10Hz IPC 频率限速控制与 macOS `F_NOCACHE` 文件缓存优化，显著降低 GUI 卡顿与 CPU/内存占用
- 架构与并发重构：完成 4 阶段代码审查修复、安全硬化、并发互斥锁与底层引擎重构
- 界面与细节修复：修复 Shiboken C++ 对象销毁异常、水平双面板布局切换与后台进度指示器信号断开问题

## 1.2.0 (2026-07-30)

- 实现全局 I/O 进程池 (IoWorkerPool)，隔离阻塞式文件系统 I/O 防止 GUI 卡顿
- 配置文件版本控制：支持 XML 根节点读写 app_version，增加配置自动迁移 Runner 机制
- 拖拽与剪贴板：集成 macOS Finder 原生桥接，支持文件拖放及剪贴板状态机
- 路径展开：新增 `expand_path` 工具，支持 `~`、`$VAR`、`%VAR%` 及 `%COMMANDER_PATH%`
- 常用列表：实现独立 HotlistConfig 单例配置管理及内置默认常用列表

## 1.1.0 (2026-07-29)

- 修正发布日志添加顺序，确保按最新时间倒序排列在 Release Note 标题下方
- 修正版本管理脚本，增加对 default_config.xml 中 System/LastVersion 节点的同步更新
- 快捷键：为标签切换添加 Meta+Tab 与 Meta+Shift+Tab 默认快捷键
- 收藏标签：增加自动迁移与清理主配置中的旧收藏标签数据
- 文件查看器：优化大文件加载性能与内存占用

## 1.0.1 (2026-07-22)

> 修正了沙盒环境下，无法正常预览文本文件的问题

## 1.0.0 (2026-07-18)

> TotalCommander MacOS移植版的初始实现。
