# Spec: Enhanced Chinese Pinyin matching in Quick Search/Filter (Issue #182)

## Problem
Quick Search / Quick Filter compare the typed mask against the name and against
the whole-name pinyin strings (`gzzj`, `gongzuozongjie`). With "match beginning"
enabled (default) a name such as `2024工作总结.docx` (`2024gzzj.docx`) or
`部门工资条` (`bmgzt`) never matches `gz`. There is also no way to turn pinyin
matching off.

## Design
- New module-level helper `pinyin_candidates(name)` in `core/quick_search.py`,
  `functools.lru_cache`-backed (keyed by name, so entries are tokenised once and
  directory loads are not slowed down: nothing runs until a search happens).
  - Tokenise with `pypinyin.lazy_pinyin` (NORMAL + FIRST_LETTER) — whole-name
    call keeps polyphone context (`重庆` -> `chong`).
  - Each token is aligned against the original name; a token that differs from
    the source text is a CJK character.
  - Candidates = full initials string + full syllable string, plus suffixes of
    both starting at every CJK character (syllable boundaries).
    `部门工资条` -> `bmgzt, mgzt, gzt, zt, t, bumengongzitiao, mengongzitiao, ...`
  - ASCII names / missing pypinyin -> no extra candidates.
- Literal-name matching keeps the existing Double Commander prefix/suffix rules;
  pinyin candidates are matched with the same prepared glob patterns, so
  `gz` (-> `gz*`) matches any name containing a CJK run whose pinyin starts with
  `gz`, and `gongzuo`, `gongzi` keep working. Extensions (`gz.docx`) still work
  because non-CJK text is carried through the pinyin strings.
- `QuickSearchOptions.pinyin_search` (config `quick_search.pinyin_search`,
  default `True`). When `False`, only the literal name is matched.
- Quick Search (`FilePanel._execute_quick_match`) and Quick Filter
  (`FileSystemModel._apply_filter`) both go through `matches_prepared_patterns`,
  so they share the rules. The call sites stop eagerly computing
  `entry.pinyin_initials/pinyin_full` (used only as a fallback now).
- Options UI: checkbox in Quick Search/Filter page "Options" group, i18n for all
  31 locales.

## Edge cases
- Non-CJK punctuation (`【】`) and digits split boundaries naturally.
- Unknown CJK chars (no pinyin) are passed through unchanged.
- Case-sensitive mode: pinyin candidates are lowercase; uppercase masks will
  not match them (same as before).
- `pypinyin` missing: falls back to the caller-supplied strings (old behaviour).

## Task list
- [x] Task 1: Spec, plan, issue task-list comment
- [x] Task 2: Failing unit tests for boundary/full-pinyin/toggle matching
- [x] Task 3: Cached pinyin candidate engine + `pinyin_search` option
- [x] Task 4: Wire Quick Search and Quick Filter call sites
- [x] Task 5: Config default + XML defaults + Options checkbox + 31-locale i18n
- [x] Task 6: Full test suite + grill audit
