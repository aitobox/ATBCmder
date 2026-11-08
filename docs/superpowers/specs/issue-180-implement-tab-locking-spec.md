# Spec: Issue #180 — Enforce tab locking ("Lock this tab" / "Locked, but directory changes allowed")

## Reference (Double Commander)
- `fmain.pas` `FileViewBeforeChangePath`: a hook consulted before every path change; `tlsDirsInNewTab`
  rejects the change and opens the target in a new tab (reusing an existing tab when
  `tb_reusing_tab_when_possible`), `tlsPathLocked` rejects it.
- `fmain.pas` `nbPageChanged` and `umaincommands.pas` `cm_ChangeDirToRoot`: `tlsPathResets` jumps back to `LockPath`.
- `ufileviewnotebook.pas` `SetLockState`: `LockPath := CurrentPath` when a lock is applied, cleared on unlock;
  `LockPath` is persisted with the tab and restored on load (`ufileview.pas`).

## Mode mapping
| ATBCmder `lock_mode` | DC state | Behaviour |
|---|---|---|
| `normal` | `tlsNormal` | unrestricted |
| `locked` | `tlsDirsInNewTab` | path never changes; target opens in an adjacent new tab |
| `locked_with_subdirs` | `tlsPathResets` | in-place browsing; reverts to `base_path` on re-click / re-activation / root jump / restart |
| `locked_no_nav` | `tlsPathLocked` | navigation refused, status message shown |

## Design
1. `FileSystemModel.navigation_guard: Callable[[str], bool] | None` consulted in `navigate_to` after path
   normalisation and the "already there" short-circuit. Rejection restores a history snapshot (back/forward)
   and aborts. `navigate_to(..., bypass_guard=True)` is used by error fallbacks (deleted/unreadable dirs).
2. `FilePanelTab.lock_mode` becomes a property; applying any lock captures `base_path` (current path or
   `initial_path` while the first load is pending); `normal` clears it. Guard always permits the initial
   load (empty current path) and navigation to `base_path`.
3. `FilePanelTab.locked_navigation_requested(str)` → `FilePanel` opens the target in a tab inserted right
   after the locked tab (or reuses an existing unlocked tab per `reuse_tab_when_possible`).
4. `FilePanel.revert_tab_to_base(tab)` used by `_on_tab_changed`, `ATBTabBar.mousePressEvent` (left click on the
   already-current tab), root button and `cm_ChangeDirToRoot`.
5. `TabState` gains `lock_mode` / `base_path`; session XML stores them; on load a locked tab starts at its
   (existing) `base_path`.
6. Tab context menu: exclusive checkable "Unlock tab" / "Lock this tab" / "Locked, but directory changes allowed".
7. Close protection already exists in `FilePanel.close_tab` (middle-click, Close Other/All route through it).

## Edge cases
- Flat-view toggles on the same path are allowed (same path short-circuit / target == current).
- `search://` targets already return early.
- Base path deleted: session load falls back to the stored path/home; error fallbacks bypass the guard.
- Back/forward in a strict-locked tab: history index is restored, target opens in new tab.

## Task list
- [x] Task 1: Model navigation guard + bypass + history restore (tests)
- [x] Task 2: FilePanelTab lock_mode property, base_path, guard, reset_to_base (tests)
- [x] Task 3: FilePanel strict-lock redirection to adjacent tab, revert triggers (tab change, re-click, root) (tests)
- [x] Task 4: Context menu lock actions with i18n + translations; commands use shared helper
- [x] Task 5: Session persistence of lock_mode/base_path (tests)
- [x] Task 6: Full test suite + grill audit
