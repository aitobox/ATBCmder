#!/bin/bash
# Startup script for ATBCmder Python Edition

# Resolve script path (parent dir = project root)
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )/.." && pwd )"
cd "$DIR"

# Activate environment
#source /opt/homebrew/anaconda3/etc/profile.d/conda.sh
#conda activate ATBCmder

# Run app
#PYTHONPATH=src python -m atbcmder.main --epub-reader webengine "$@"
PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main --epub-reader simple "$@"
