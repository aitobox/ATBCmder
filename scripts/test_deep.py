import sys
import os

from atbcmder.core.file_ops import calc_dir_size

# create deep dir
os.makedirs("deep/a/b/c/d/e/f/g/h/i/j", exist_ok=True)
try:
    s = calc_dir_size("deep")
    print(f"Size: {s}")
except Exception as e:
    print(f"Error: {e}")
