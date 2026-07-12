#!/bin/bash
# Startup script for Double Commander Python Edition

# Resolve script path (parent dir = project root)
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )/.." && pwd )"

# Activate environment
source /opt/homebrew/anaconda3/etc/profile.d/conda.sh
conda activate ATBDoubleCMD

# Run app
PYTHONPATH=src python -m atbcmder.main "$@"
