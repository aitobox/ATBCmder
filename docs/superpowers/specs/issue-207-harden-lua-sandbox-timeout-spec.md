# Spec: Harden Lua scripting (issue #207)

## Context
`scripting/` has no UI entry point yet; `lupa` is an optional extra (`.[lua]`) and CI does not
install it, so lupa-dependent tests skip there. The Pascal original (`uluapas.pas`) calls
`luaL_openlibs` with no sandbox at all; this port deliberately exceeds it.

## Design
1. **Runtime**: `LuaRuntime(register_eval=False, register_builtins=False,
   attribute_filter=<deny all>)`, so Lua cannot reach Python attributes
   (e.g. `DC.GetCurrentPath.__self__`). The `python` global is deleted.
2. **Sandbox**: remove `os`, `io`, `load`, `loadstring`, `loadfile`, `dofile`, `require`,
   `package`, `debug`, `python`, `collectgarbage` (as before, `os` is removed entirely;
   re-adding a safe subset was considered and left out as out of scope).
3. **Timeout / cancel**: before `debug` is removed, a private Lua guard closure captures
   `debug.sethook`. Every 1000 VM instructions the hook calls a Python `check()` that returns
   true once the monotonic deadline passes or `cancel()` was called; the hook then raises a
   marker error. `pcall`/`xpcall`/`coroutine.resume`/`coroutine.close` are wrapped so a script
   cannot swallow that error. `debug.sethook` keeps one hook per coroutine, so
   `coroutine.create`/`coroutine.wrap` are wrapped to hook every new coroutine. Python raises `ScriptTimeoutError` (subclass of `TimeoutError`) or
   `ScriptCancelledError`. `call_function` honours the timeout too.
4. **Off GUI thread**: new `scripting/script_runner.py` -> `ScriptRunner(QThread)` with
   `finished_ok(object)`, `failed(str)` signals and `cancel()`.
5. **Command confirmation**: `DCApi(confirm_command=callable)`. `RunCommand` /
   `ExecuteOnTerminal` call it first and return -1 when it is missing or denies (secure by
   default). `ScriptRunner` installs a confirmer that asks on the GUI thread
   (`QMessageBox`) while the worker waits on an Event (also released by cancel).
6. **Scripts dir**: `config_directory() / "scripts"`; mkdir failure is logged, not raised.
7. **Lists to Lua**: DC functions returning Python lists are converted to Lua tables, since the
   attribute filter blocks indexing raw Python objects.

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
