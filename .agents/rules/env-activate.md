---
trigger: always_on
---

* Please exec commands list to activate dev env before do work
  - 'conda create -n ATBCmder python=3.12 -y'
  - `conda init && conda activate ATBCmder && pip install . && source /Users/brainzhang/work/aitobox/ATBCmder/.atb_env/token`
