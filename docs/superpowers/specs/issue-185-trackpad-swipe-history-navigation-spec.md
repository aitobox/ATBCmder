# Spec: Issue #185 — Trackpad horizontal swipe for directory history

## Goal
Two-finger horizontal trackpad swipes on the file list navigate directory history
(`cm_ViewHistoryPrev` / `cm_ViewHistoryNext`). Opt-in via Options → File Views
(`view.trackpad_swipe_navigation`, default `False`).

## Design
- `ui/trackpad_navigation.py`: `TrackpadNavigationFilter(QObject)` — event filter on the
  `FileTableView` viewport. Takes `on_navigate(direction)` and `is_enabled()` callables
  (enabled is read per event, so toggling the option applies live without reinstalling).
- Only phased wheel events (trackpad) are considered; `NoScrollPhase` (mouse wheels) pass through.
- Gesture cycle `ScrollBegin` → `ScrollUpdate`* → `ScrollEnd`: accumulate finger-direction
  deltas (`pixelDelta`, sign normalised with `inverted()` so natural scrolling does not flip it).
- Trigger when horizontal dominance holds (`|dx| > 1.5·|dy|` over the accumulated gesture) and
  either distance `|dx| >= 120 px` or velocity `>= 1.5 px/ms` (with `|dx| >= 40 px` minimum).
- At most one trigger per cycle. After triggering, remaining updates and the following
  `ScrollMomentum` events of that gesture are swallowed (no horizontal jitter); momentum never
  triggers navigation. Untriggered events pass through, so vertical scrolling is untouched.
- Direction: fingers moving left (←) = back (`cm_ViewHistoryPrev`), right (→) = forward
  (`cm_ViewHistoryNext`), matching the issue's ⌥← / ⌥→ mapping.
- Dispatch: `FileTableView` calls `window().execute_command(cmd)`.

## Edge cases
- Disabled mid-gesture: state reset, event passes through.
- History empty at either end: handled by existing history commands (no-op).
- Vertical scroll with small horizontal drift: dominance check rejects.
- Missing `window().execute_command` (e.g. view used standalone): no-op.

## Task list
- [x] Task 1: Config default `view.trackpad_swipe_navigation = False`
- [x] Task 2: Unit tests (`tests/test_trackpad_navigation.py`) — thresholds, dominance, single trigger, momentum, disabled, options page
- [x] Task 3: `TrackpadNavigationFilter` implementation
- [x] Task 4: Install filter on `FileTableView` viewport + command dispatch
- [x] Task 5: Options → File Views checkbox (load/save, `retranslate_ui`)
- [x] Task 6: i18n for all locales (pot/po/mo)
- [x] Task 7: Full test suite pass + grill audit
