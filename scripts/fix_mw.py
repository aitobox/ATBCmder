with open("src/atbcmder/ui/main_window.py", "r") as f:
    lines = f.readlines()

for i, line in enumerate(lines):
    if "def cmd_FocusCmdLine" in line:
        # The next line is the comment, we need to add a pass
        lines[i+1] = "        self.cmd_edit.setFocus()\n"
        break

with open("src/atbcmder/ui/main_window.py", "w") as f:
    f.writelines(lines)
