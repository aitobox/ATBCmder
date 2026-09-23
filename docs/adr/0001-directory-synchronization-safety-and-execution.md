# Directory Synchronization Safety and Execution Protocol

In `cm_SyncDirs`, directory synchronization performs destructive filesystem write and delete operations. We decided to enforce a two-stage pre-flight execution protocol via `SyncPerformDialog`, combined with bottom-up directory pruning for asymmetric mirroring and explicit confirmation guards on heterogeneous file-versus-directory collisions.

## Considered Options

- **Single-step execution with default QMessageBox**: Low barrier to entry, but lacks granular control to disable specific direction categories (e.g. executing copies while inhibiting deletions) and cannot reliably prompt for overwrite confirmation on a per-collision basis.
- **Two-stage execution with `SyncPerformDialog` (Chosen)**: Matches Double Commander's `TfrmSyncDirsPerformDlg` design, allowing pre-flight inspection of affected item counts, individual toggles for Copy Left->Right, Copy Right->Left, Delete Right, Delete Left, and interactive overwrite confirmation.

## Consequences

- Prevents accidental bulk data deletion by requiring separate direction check toggles in the confirmation dialog.
- Asymmetric mirror mode guarantees that removing orphan files also cleans up empty parent directories, leaving no ghost folder hierarchies.
- Heterogeneous conflicts (file colliding with directory) cannot silently fail or corrupt filesystem state, requiring explicit destructive approval or safe skipping.
