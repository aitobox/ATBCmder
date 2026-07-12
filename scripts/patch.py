import sys

with open("src/atbcmder/ui/file_panel.py", "r") as f:
    content = f.read()

content = content.replace(
    'cmd = HotkeyManager().resolve_key("FilePanel", event)',
    'cmd = HotkeyManager().resolve_key("FilePanel", event)\n        print("FileTableView keyPressEvent received!", event.key(), "Resolved cmd:", cmd)'
)

with open("src/atbcmder/ui/file_panel.py", "w") as f:
    f.write(content)
