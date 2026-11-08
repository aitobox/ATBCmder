# Plan: Issue #183

## Chunk 1 — platform/terminal.py (TDD)
1. Add tests in `tests/test_terminal_launcher.py`: `resolve_terminal_auto_execute`, launcher contents
   (zsh/bash/generic branches, command file verbatim, cwd quoting), macOS sandbox route uses `open -a`
   and never `osascript`, Linux route, Windows route.
2. Implement `resolve_terminal_auto_execute`, `build_prefill_launcher`, `auto_execute` param.
3. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_terminal_launcher.py -q`

## Chunk 2 — UI integration
1. Tests in `tests/test_cmdline_commands.py`: sandboxed → `auto_execute=False` + hint; config override.
2. Update `_execute_cmd`; add `"terminal_auto_execute": "auto"` default in config.
3. `pytest tests/test_cmdline_commands.py -q`

## Chunk 3 — i18n + verification
1. `scripts/update_issue183_i18n.py`, run it.
2. pty-driven real zsh check; full `pytest tests/ -q`.
