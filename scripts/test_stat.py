import time
import os
import pwd

path = os.path.expanduser("~/Downloads")

for entry in os.scandir(path):
    print(f"Testing stat on {entry.path}...")
    start = time.time()
    st = entry.stat()
    try:
        owner = pwd.getpwuid(st.st_uid).pw_name
    except:
        owner = "unknown"
    end = time.time()
    print(f"  Done in {end - start:.3f}s, Owner: {owner}")
