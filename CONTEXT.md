# ATBCmder Domain Context

Core domain terminology and boundary definitions for ATBCmder.

## Directory Synchronization

**Directory Synchronizer (`cm_SyncDirs`)**:
A dual-panel tool that compares two directory hierarchies, detects differences by metadata or content, previews directional actions in a grid, and executes batch synchronization.
_Avoid_: Folder sync wizard, backup tool

**Symmetric Synchronization**:
Two-way synchronization where newer files overwrite older ones on the opposing side, and files existing on only one side are copied to the other without deleting files.
_Avoid_: Bi-directional copy, two-way mirror

**Asymmetric Mirroring**:
One-way synchronization where the destination (right directory) is updated to become an exact replica of the source (left directory), copying new/modified files and removing destination-only files.
_Avoid_: Master-slave sync, unilateral backup

**Directional Operation**:
The planned operational action for a given diff entry: `->` (Copy Right), `<-` (Copy Left), `X-` (Delete Right), `-X` (Delete Left), `=` (Equal), `!=` (Conflict), or `--` (Do Nothing / Skip).
_Avoid_: Action mode, status code

**Sync Execution Confirmation (`SyncPerformDialog`)**:
A secondary pre-flight configuration modal opened before execution, allowing the user to selectively enable/disable specific operational directions (Copy Left->Right, Copy Right->Left, Delete Right, Delete Left) and toggle overwrite confirmations.
_Avoid_: Sync alert, execution prompt

**Heterogeneous Conflict (Dir/File Conflict)**:
A filesystem collision where an entry is a regular file on one side and a directory on the opposing side at the exact same relative path.
_Avoid_: Incompatible node, type mismatch
