# Semantic Command 使用指南

Semantic Command 是 ATBCmder 面板底部的自然语言命令入口。它将文件筛选、选择、排序、分组和统计操作统一为可输入、可补全、可回放的命令，并在 macOS 上使用 Spotlight 的 `mdfind` 作为搜索索引。

本文描述当前已实现的功能与限制。

## 快速开始

1. 将焦点放在要操作的文件面板。
2. 按 `/`，或在 macOS 按 `Cmd+F`，打开底部 Semantic Command 输入框。
3. 输入自然语言命令，按 `Enter` 执行。
4. 按 `Esc` 取消输入、关闭结果或退出当前语义筛选。

输入框前会显示当前面板路径。路径宽度随内容变化，最长为 800px；过长时左侧以省略号显示，完整路径可在鼠标悬停提示中查看。

可在 **Show -> Show/Hide Semantic Command** 显示或隐藏整行 Semantic Command。该状态会保存到配置，重新启动后保持不变。隐藏后按 `/` 或 `Cmd+F` 激活 Semantic Command，会自动恢复显示该行。

常见示例：

```text
请选择所有大于1MB的文件，包括子文件夹
请找出所有的图片文件
请选中所有的音频文件
今天 大于10M 的 pdf
包含 "TODO" 的代码
```

## 命令作用域

默认搜索范围是当前活动面板的目录，等价于使用：

```text
mdfind -onlyin <当前面板路径> <查询条件>
```

在命令开头使用 `//` 可进行全局 Spotlight 搜索：

```text
//今天修改的 pdf
```

全局搜索可能返回其他目录、外接磁盘或系统位置的内容，通常应优先使用默认的当前目录范围。

## `/help`：查看命令模板

输入：

```text
/help
```

会打开独立的 **Semantic Command Help** 对话框，不会改变文件面板、路径或当前文件列表。

对话框按当前界面语言显示典型命令和说明。顶部搜索框可按命令或说明过滤；点击“命令”或“说明”列标题可排序。对话框还支持：

- `Up` / `Down`：选择命令。
- `Enter`：确认选择。
- 鼠标单击后按确认按钮，或双击：确认选择。
- `Esc`：关闭，不改变输入内容。

确认后，所选命令会回填到底部输入框。此时可以继续修改文本，再按 `Enter` 执行。

## `/history`：重放最近命令

输入：

```text
/history
```

会打开 **Semantic Command History** 对话框，显示最近实际执行的语义命令及其执行时间。顶部搜索框可按命令文本或执行时间过滤；点击“命令”或“执行时间”列标题可排序，默认按最近执行时间倒序。选择一项后按 `Enter`、双击或点击确认，ATBCmder 会自动重新执行该命令。

`/help` 与 `/history` 是导航命令，不会写入历史。其他已提交的语义命令会按执行顺序保存，允许重复记录同一条命令。

历史文件为：

```text
<配置目录>/semantic-command-history.xml
```

默认最多保留 1000 条记录。可在 **Preferences -> Semantic Filter -> Command history entries** 修改为 1 到 100000；列表显示和后续写入均遵从该上限。

## 支持的自然语言命令

命令模板支持英文、简体中文、繁体中文以及应用已安装的其他界面语言。输入过程中会显示可补全项；按 `Tab` 接受当前补全项。

### 选择

| 目标 | 示例 |
| --- | --- |
| 选择匹配项 | `选择所有文件`、`select all files` |
| 选择大文件 | `请选择所有大于1MB的文件`、`select files larger than 1MB` |
| 追加选择 | `追加选择匹配文件`、`add to selection` |
| 取消选择匹配项 | `取消选择匹配文件`、`deselect` |
| 反选 | `反选匹配文件`、`invert selection` |
| 全选当前结果 | `全选当前结果`、`select all visible` |
| 清除选择 | `清除选择`、`clear selection` |

选择命令会保留当前文件面板的可见内容，并在其中选中真实文件路径对应的条目。之后仍可使用复制、移动、删除、查看等常规双面板操作。

### 显示、筛选与隐藏

| 目标 | 示例 |
| --- | --- |
| 只显示匹配项 | `只显示今天修改的文件`、`show files modified today` |
| 隐藏匹配项 | `隐藏所有隐藏文件`、`hide hidden files` |
| 清除筛选 | `清除过滤`、`clear filter` |
| 内容匹配 | `包含 "TODO" 的代码`、`content contains "TODO"` |

“显示”类搜索结果以语义结果视图呈现，但每一项仍保存真实文件路径，可继续执行文件管理操作。按 `Esc` 可返回原目录视图。

### 时间、大小和文件类型

可组合多个条件。例如：

```text
今天 大于10M 的 pdf
昨天修改的图片
近7天 大于500MB 的视频
请选择所有小于100KB的日志文件
```

常用时间表达：

- `今天` / `today`
- `昨天` / `yesterday`
- `近24小时`
- `近7天` / `last 7 days`

常用大小表达：

- `>50M`、`大于100MB`、`超过1G`
- `小于100KB`、`至少2GB`、`larger than 1MB`
- `大文件`，默认指大于 100MB 的文件。

常用类型：

- `pdf`
- `图片` / `images` / `photos`
- `视频` / `videos`
- `音频` / `audio` / `music`
- `代码` / `source code`
- `文档`、`表格`、`演示文稿`
- `日志`、`压缩文件`、`应用程序`、`字体`、`隐藏文件`

类型和时间、大小、内容条件可以组合。若 Spotlight 元数据未包含某种内容或类型，结果可能为空。

### 包括子文件夹

在选择或筛选命令中明确加入下列表达之一：

```text
包括子文件夹
包括子目录
递归
including subfolders
including subdirectories
recursive
```

ATBCmder 会先将当前面板切换到 **Flat View**，加载当前目录树中的文件，再对全部已加载条目执行选择或筛选。例如：

```text
请选择所有大于1MB的文件，包括子文件夹
```

Flat View 构建期间请等待状态栏提示完成；切换面板或导航到其他路径会取消待执行的递归命令。

### 排序、分组和统计

| 操作 | 示例 |
| --- | --- |
| 排序 | `按大小降序排列`、`sort by size descending` |
| 恢复默认排序 | `恢复默认排序`、`reset sort` |
| 分组 | `按扩展名分组`、`group by extension` |
| 清除分组 | `清除分组`、`clear grouping` |
| 统计 | `统计已选文件的总大小`、`calculate total size of selected items` |

排序支持名称、扩展名、大小、修改时间、创建时间、路径和类型等字段。分组支持类型、扩展名、日期、大小、目录和标签等字段。

## AI 与规则解析

Semantic Command 使用双轨解析：

1. **本地规则解析**：处理常用的时间、大小、文件类型、内容、选择、排序和分组表达，不需要网络请求。
2. **AI 回退解析**：用于本地规则未覆盖的复杂语句。以 `?` 开头可明确要求使用 AI，例如：

```text
?找出上周那些包含数据库连接报错的非标准日志
```

首次通过 `/` 或 `Cmd+F` 激活 Semantic Command 时，如没有可用 AI Provider，应用会提示先在设置中配置。配置页位于：

```text
Preferences -> Semantic Filter
```

可配置 Gemini、OpenAI、DeepSeek、GitHub Models、Groq、OpenRouter，以及任意 OpenAI 兼容的自定义 Provider。配置页提供 **Test Model API** 按钮用于验证 API Key、模型名和 Base URL。

AI 回退会把输入发送给当前配置的 Provider；包含敏感文件名、路径或内容的命令应根据组织安全策略决定是否使用云端模型。

## 命令模板与自定义

内置模板定义位于：

```text
src/atbcmder/resources/semantic-command-templates.xml
```

用户模板覆盖文件位于配置目录：

```text
<配置目录>/semantic-command-templates.xml
```

首次使用模板功能时，用户覆盖文件会自动创建。该文件可用于：

- 禁用内置命令。
- 调整命令优先级。
- 为某种语言添加别名。
- 添加映射到既有安全操作的自定义命令。

示例：为“选择”增加中文别名：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<SemanticCommandTemplates SchemaVersion="1" BaseVersion="1.0">
  <LocaleOverrides>
    <Locale Code="zh_CN">
      <Aliases>
        <AliasSet Id="action.selection.replace">
          <Alias>圈选</Alias>
        </AliasSet>
      </Aliases>
    </Locale>
  </LocaleOverrides>
</SemanticCommandTemplates>
```

模板文件变更会自动重新加载。XML 不支持 `DOCTYPE` 或实体声明；文件过大或结构无效时会保留上一次有效模板并记录错误。

## 配置目录

配置目录由环境变量 `ATBCMDER_CONFIG_PATH` 控制。未设置时，默认位置为：

| 平台 | 默认目录 |
| --- | --- |
| macOS | `~/Library/Preferences/atbcmder` |
| 其他平台 | `~/.config/atbcmder` |

为兼容旧版本，`ATMCMDER_CONFIG_PATH` 也仍可识别。配置目录包含主配置 `atbcmder.xml`、用户模板 XML 和 Semantic Command 历史 XML。

## 故障排查

### 没有搜索结果

- 确认当前目录、文件类型和大小条件是否正确。
- Spotlight 只会搜索已建立索引的位置；新挂载磁盘、网络位置或被隐私设置排除的目录可能没有结果。
- 内容搜索依赖 Spotlight 的文本索引，二进制文件、未索引文件或权限受限文件可能无法按内容命中。
- 使用 `//` 检查是否是当前目录范围限制了结果。

### 递归命令没有立即执行

带“包括子文件夹”的命令必须先完成 Flat View 加载。等待状态栏的构建提示结束，不要在加载过程中切换目录或面板。

### AI 命令提示未配置 Provider

在 **Preferences -> Semantic Filter** 填写 API Key、模型名称和 Base URL，然后点击 **Test Model API**。简单的规则命令通常不需要等待 AI，但通过快捷键激活输入框时仍会检查是否存在可用 Provider。

### `/history` 没有内容

历史只记录已提交的 Semantic Command。`/help`、`/history` 和未提交或取消的输入不会写入历史；确认配置目录是否可写，并检查 `semantic-command-history.xml` 是否存在。
