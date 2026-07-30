CurrentVersion: 1.2.0

Release Note:
===========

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
