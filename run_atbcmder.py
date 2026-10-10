import sys
import os

# Ensure the src directory is in the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

# Fast-path for dedicated background worker processes.
# Avoids importing PySide6 GUI stack, initializing Qt applications,
# or loading themes/icons into headless worker processes.
if "--worker" in sys.argv:
    from atbcmder.worker.process_main import main as worker_main
    worker_main()
    sys.exit(0)

# Fast-path for post-packaging bundle integrity verification.
if "--smoke-test" in sys.argv:
    from atbcmder.smoke_test import run_smoke_test
    sys.exit(run_smoke_test())

from atbcmder.main import main

if __name__ == "__main__":
    main()
