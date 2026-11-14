# Plan: Harden Lua scripting (issue #207)

Spec: docs/superpowers/specs/issue-207-harden-lua-sandbox-timeout-spec.md

TDD order: Task 1 tests first (fail), then Tasks 2-6, each verified with
`QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/codereview/20261113_issue207 tests/test_scripting.py -q`.

## Task list
- [x] Task 1: Tests (lupa-gated) for infinite loop, pcall-swallow, coroutine loop, cancel,
      `python`/`os.execute`/`load`/`debug`/attribute escape unreachable
- [x] Task 2: Runtime flags, attribute filter, extended sandbox
- [x] Task 3: Instruction-hook timeout + cancel + protected-call wrappers
- [x] Task 4: Command confirmation in DCApi (+ tests, no lupa needed)
- [x] Task 5: `ScriptRunner` QThread + GUI-thread confirmer (+ tests)
- [x] Task 6: Scripts dir from `config_directory()` (+ test)
- [x] Task 7: i18n strings + sync_catalogs + translations
- [x] Task 8: Full suite + ruff, grill audit

## Known limits (follow-up candidates)
- A single long C call (e.g. `string.rep("x", 2^40)`) cannot be interrupted by a count hook;
  lupa's `max_memory` could cap allocation.
- LuaJIT does not run hooks in JIT-compiled code; the default lupa module is PUC Lua.
