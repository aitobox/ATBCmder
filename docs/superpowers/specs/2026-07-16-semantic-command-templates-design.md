# Semantic Command Templates Design

## Understanding Summary

- Build a standalone multilingual command-template system for the bottom command line.
- Limit the first release to non-destructive operations on the active file panel.
- Support filtering, selection, sorting, grouping, and statistics.
- Accept English and every locale currently shipped by ATBCmder.
- Match and autocomplete locally with a P95 latency target below 20 ms.
- Show ambiguous matches as candidates and require user selection.
- Keep built-in defaults separate from user overrides stored beside `atbcmder.xml`.

## Non-Goals

- Copy, move, delete, rename, archive, or script execution.
- Directory navigation, tab management, or panel switching.
- Viewer, preferences, help, or general `cm_*` command dispatch.
- AI calls during autocomplete.
- Disk-global search in the first release.

## Assumptions

- The catalog remains below 200 base intents and 10,000 multilingual aliases.
- Template files contain declarations only and cannot execute code.
- The current directory's direct entries are the default scope.
- Recursive search requires an explicit recursive-scope phrase.
- English is the fallback language when a locale entry is missing.

## Selected Architecture

Use compositional intent templates:

```text
action + target + conditions + scope + presentation
```

Each component has a stable, language-independent ID. Locales provide aliases,
word ordering, completion labels, and parameter syntax. The parser composes these
components instead of maintaining every possible full sentence.

## Template Files

Built-in templates ship as an application resource. User customizations are stored
beside `atbcmder.xml` in:

```text
semantic-command-templates.xml
```

The user file contains additions, overrides, disabled IDs, and locale overrides.
Application upgrades merge new built-in IDs without replacing user changes.

## Action Catalog

| ID | Behavior |
|---|---|
| `filter.show` | Show matching items only |
| `filter.exclude` | Hide matching items |
| `filter.clear` | Restore the unfiltered panel |
| `selection.replace` | Replace the selection with matching items |
| `selection.add` | Add matching items to the selection |
| `selection.remove` | Remove matching items from the selection |
| `selection.invert` | Invert selection state for matching items |
| `selection.all_visible` | Select every visible item |
| `selection.clear` | Clear the current selection |
| `sort.apply` | Sort by a field and direction |
| `sort.reset` | Restore default sorting |
| `group.apply` | Group by a supported field |
| `group.clear` | Remove grouping |
| `stats.calculate` | Calculate statistics for the resolved scope |

## Target Catalog

| ID | Target |
|---|---|
| `target.any` | Files and directories |
| `target.files` | Regular files |
| `target.directories` | Directories |
| `target.images` | Images and photos |
| `target.videos` | Video files |
| `target.audio` | Audio files |
| `target.pdf` | PDF documents |
| `target.documents` | General documents |
| `target.spreadsheets` | Spreadsheets |
| `target.presentations` | Presentations |
| `target.text` | Plain-text files |
| `target.source_code` | Source-code files |
| `target.logs` | Log files |
| `target.archives` | Archives |
| `target.applications` | Applications and bundles |
| `target.executables` | Executable files |
| `target.disk_images` | Disk images |
| `target.fonts` | Font files |
| `target.links` | Symbolic links |
| `target.hidden` | Hidden items |
| `target.extension` | A supplied extension or extension list |
| `target.uti` | A supplied macOS UTI |

Targets may be combined with AND, OR, and NOT expressions.

## Condition Catalog

### Name And Extension

- `name.contains`
- `name.equals`
- `name.starts_with`
- `name.ends_with`
- `name.glob`
- `extension.is`
- `extension.in`
- `extension.not`

### Size

- `size.gt`
- `size.gte`
- `size.lt`
- `size.lte`
- `size.between`
- `size.empty`

### Dates

- `date.modified`
- `date.created`
- `date.accessed`
- `date.before`
- `date.after`
- `date.between`

Date values support relative periods, named periods, and absolute local dates.

### Content And Metadata

- `content.contains`
- `content.phrase`
- `tag.is`
- `tag.in`
- `tag.not`
- `attribute.hidden`
- `attribute.readonly`
- `attribute.executable`
- `attribute.symlink`
- `owner.is`
- `owner.not`
- `limit.first`
- `limit.last`

## Parameter Slots

| Slot | Values |
|---|---|
| `size` | Decimal and binary byte units |
| `date` | Relative, named, or absolute local date |
| `duration` | A number and localized time unit |
| `count` | Positive integer |
| `text` | Quoted or unquoted search text |
| `extensions` | One or more normalized extensions |
| `tags` | One or more Finder tags |
| `user` | Current or named owner |
| `sort_field` | Name, extension, size, modified, created, type, path |
| `direction` | Ascending or descending |
| `group_field` | Type, extension, date, size, directory, tag |
| `scope` | Current, recursive, visible, selected, results |
| `logic` | AND, OR, NOT, and grouping |

`KB`, `MB`, `GB`, and `TB` are decimal. `KiB`, `MiB`, `GiB`, and `TiB`
are binary. Dates use the system time zone. Ambiguous localized dates produce
multiple candidates rather than an automatic guess.

## Scope Catalog

| ID | Scope |
|---|---|
| `scope.current` | Direct entries in the current directory |
| `scope.recursive` | Current directory and descendants |
| `scope.visible` | Items visible after filtering |
| `scope.selected` | Currently selected items |
| `scope.results` | Current semantic-search results |

## Sorting, Grouping, And Statistics

Sort fields are `name`, `extension`, `size`, `modified`, `created`, `type`, and
`path`. Directions are ascending and descending.

Grouping supports:

- `group.type`
- `group.extension`
- `group.date`
- `group.size`
- `group.directory`
- `group.tag`

Statistics support:

- `stats.count`
- `stats.total_size`
- `stats.average_size`
- `stats.min_max_size`
- `stats.by_type`
- `stats.by_extension`
- `stats.by_date`
- `stats.selected`

## XML Structure

```xml
<?xml version="1.0" encoding="UTF-8"?>
<SemanticCommandTemplates SchemaVersion="1" BaseVersion="1.0">
  <DisabledCommands>
    <Command Id="stats.average_size"/>
  </DisabledCommands>

  <CommandOverrides>
    <Command Id="selection.replace" Enabled="true" Priority="100">
      <Label Locale="zh_CN">选择匹配项目</Label>
      <Label Locale="en">Select matching items</Label>
    </Command>
  </CommandOverrides>

  <LocaleOverrides>
    <Locale Code="zh_CN">
      <Aliases>
        <AliasSet Id="action.selection.replace">
          <Alias>选择</Alias>
          <Alias>选中</Alias>
          <Alias>标记</Alias>
          <Alias>请选择</Alias>
        </AliasSet>
        <AliasSet Id="operator.size.gt">
          <Alias>大于</Alias>
          <Alias>超过</Alias>
        </AliasSet>
      </Aliases>
      <Patterns>
        <Pattern Id="selection-with-condition">
          <Token Ref="action"/>
          <Token Ref="quantifier" Optional="true"/>
          <Token Ref="condition" Repeat="one-or-more"/>
          <Token Ref="target" Optional="true"/>
          <Token Ref="scope" Optional="true"/>
        </Pattern>
      </Patterns>
    </Locale>
  </LocaleOverrides>

  <CustomCommands/>
</SemanticCommandTemplates>
```

## Matching Pipeline

```text
Unicode normalization
-> language candidates
-> alias Trie lookup
-> typed slot parsing
-> locale grammar composition
-> candidate scoring
-> completion popup
```

Normalization uses Unicode NFKC, appropriate case folding, localized punctuation,
and localized unit normalization. Input language is independent from UI language,
and mixed-language commands are supported.

Candidate scoring starts with these weights:

| Signal | Score |
|---|---:|
| Complete alias match | +100 |
| Valid parameter slot | +40 |
| Complete grammar structure | +30 |
| Current UI locale | +10 |
| Missing optional component | -5 |
| Missing required component | Not executable |
| Semantic conflict | Rejected |

At most eight candidates are shown. Ties use template priority and stable ID.

## Completion Interaction

- Display an unframed popup below the bottom command input.
- Use Up and Down to change the active candidate.
- Use Tab to complete the active candidate.
- Use Enter to execute an explicitly selected or unique high-confidence candidate.
- Display the localized canonical command on the first line.
- Display a localized structured summary on the second line.
- Show placeholders for required missing slots.
- Keep the raw `mdfind` query out of the primary UI.

## Reliability And Security

- Limit the user XML file to 5 MB.
- Reject DOCTYPE declarations and external entities.
- Reject executable content and unknown destructive actions.
- Limit alias, pattern, and custom-command lengths and counts.
- Keep the previous valid index when a reload fails.
- Watch the XML with `QFileSystemWatcher` and debounce reloads by 300 ms.
- Build replacement indexes fully before atomically swapping them.
- Preserve malformed user content and write a sibling `.error.log`.
- Fall back from the active locale to English, then to the stable ID.

## Test Strategy

- Unit-test every action, target, condition, and slot type.
- Provide at least one complete parsing test for every shipped locale.
- Cover mixed languages, full-width characters, decimal separators, and dates.
- Test XML merging, disabling, overriding, hot reload, and invalid-file fallback.
- Use Qt tests for popup navigation, Tab completion, Enter execution, and dismissal.
- Benchmark 10,000 aliases with a P95 target below 20 ms.
- Verify that templates cannot dispatch destructive `cm_*` commands.
- Maintain golden tests for canonical user inputs and parsed intents.

## Decision Log

| Decision | Alternatives | Reason |
|---|---|---|
| Non-destructive current-panel scope | File operations or all `cm_*` commands | Keep execution predictable and safe |
| All shipped locales | Core locales only | Match the application's existing language surface |
| Local autocomplete below 20 ms | AI-assisted completion | Preserve responsiveness and privacy |
| Candidate list for ambiguity | Highest score or AI choice | Avoid unintended execution |
| Popup list with Tab and Enter | Inline ghost text | Better visibility for multilingual ambiguity |
| Built-in defaults plus user overrides | Overwrite or fully user-owned file | Support upgrades without losing customization |
| Compositional intent grammar | Flat sentences or embeddings | Avoid combinatorial template growth |
| XML user template | JSON | Match the existing ATBCmder configuration system |

## Open Questions

None for the first-release design scope.
