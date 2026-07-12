import sys

with open("src/atbcmder/ui/file_panel.py", "r") as f:
    content = f.read()

# Fix Up/Down
old_up_down = "if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and not event.modifiers():"
new_up_down = "if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier):"
content = content.replace(old_up_down, new_up_down)

# Fix Left/Right (though Alt is checked explicitly, we should be careful)
# AltModifier is checked by event.modifiers() & Qt.KeyboardModifier.AltModifier, so it's fine.

with open("src/atbcmder/ui/file_panel.py", "w") as f:
    f.write(content)
