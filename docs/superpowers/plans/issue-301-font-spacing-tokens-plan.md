# Plan — Issue #301 font-size and spacing tokens

1. Tests first: `tests/theme/test_theme_metrics.py` incl. a guard that no `font-size:Npx`
   literal remains in `ui/`.
2. Add `core/theme_metrics.py`; expose on ThemeManager.
3. Tokenizer-based rewrite of the literals (f-string conversion with brace escaping).
4. Verify: compileall, `ruff check src`, broad UI suites.
