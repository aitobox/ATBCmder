import sys
import os

# Ensure the src directory is in the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from atbcmder.main import main

if __name__ == "__main__":
    main()
