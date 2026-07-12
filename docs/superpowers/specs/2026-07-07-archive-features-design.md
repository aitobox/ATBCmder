# Archive Features Enhancement Design

## Overview
Replicate and enhance the Double Commander archive/pack functionalities. The goal is to extend format support, add compression level options, introduce archive content preview before extraction, and implement robust file conflict handling during extraction.

## Architecture & Formats
We will use an Archive Driver Interface to decouple the format implementations from the threading logic.
- **Supported Formats**: 
  - Standard Library: ZIP, TAR, TAR.GZ, TAR.BZ2, TAR.XZ
  - Optional Dependency: 7Z (via `py7zr`)
- **Dynamic Loading**: `py7zr` will be imported dynamically. If it is not installed, the 7z options will be gracefully disabled in the UI without causing application crashes.
- **Workers**: `PackWorker` and `ExtractWorker` (inheriting from `QThread`) will utilize these drivers to process archives, emitting progress percentages and filenames back to the main thread.

## UI Components & Interactions
- **Pack Dialog Extension**:
  - Format dropdown will include the new formats.
  - A new "Compression Level" combo box (Store, Fast, Normal, Maximum) will map to format-specific compression configurations (e.g., ZIP compression levels).
- **Extract Dialog with Preview**:
  - The Extract Dialog will feature a tree or list view showing the contents of the archive by reading the archive headers.
  - Users can choose to extract specific files or the entire archive.
- **Conflict Resolution Dialog**:
  - During extraction, if a file already exists at the destination, the UI will present a conflict dialog with options: `Overwrite`, `Overwrite All`, `Skip`, `Skip All`, and `Cancel`.

## Data Flow & Error Handling
- **Cross-Thread Conflict Handling**:
  - `QMutex` and `QWaitCondition` will be used within the `ExtractWorker`. When a conflict is detected, the worker emits a `conflict_detected` signal and waits. The main thread displays the dialog, gets the user's choice, updates the shared state, and wakes the worker thread to resume.
- **Error Handling**:
  - Memory-safe extraction will process files one by one.
  - Unsupported features (e.g., password-protected archives) and corrupted files will be caught, logged, and surfaced to the user without crashing the application.

## Testing Strategy
- Unit tests will be created in the `tests/` directory to cover the archive worker logic.
- Automated tests will verify packing and extracting correctly match the original files in content and size.
- Conflict logic (Overwrite vs. Skip) will be tested using mocked conflict states.
