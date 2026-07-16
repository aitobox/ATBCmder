#!/usr/bin/env python3
import ast
import os
import sys
from pathlib import Path

# Directories to scan
TARGET_DIRS = ["src/atbcmder/ui", "src/atbcmder/core"]

# Methods to check
TARGET_METHODS = {
    'setText', 'setWindowTitle', 'setToolTip', 'setStatusTip',
    'setPlaceholderText', 'setHeaderLabel', 'showMessage',
    'addAction', 'addMenu'
}

# Classes to check
TARGET_CLASSES = {'QAction', 'QMenu'}

# Complex static methods where args[1] or args[2] might be text
COMPLEX_METHODS = {
    'QMessageBox.information': [1, 2],
    'QMessageBox.warning': [1, 2],
    'QMessageBox.critical': [1, 2],
    'QMessageBox.question': [1, 2],
    'QMessageBox.about': [1, 2],
    'QInputDialog.getText': [1, 2],
    'QInputDialog.getItem': [1, 2],
}

def is_valid_string(s):
    if not isinstance(s, str):
        return False
    if not any(c.isalpha() for c in s):
        return False
    return True

def analyze_file(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        source = f.read()
    
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return
    
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            # Check for tr() wrap
            def check_arg(arg):
                if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) and arg.func.id == 'tr':
                    return False # Safe, wrapped in tr()
                if isinstance(arg, ast.Constant) and is_valid_string(arg.value):
                    return True # Violation!
                return False

            name = None
            if isinstance(node.func, ast.Attribute):
                name = node.func.attr
                if isinstance(node.func.value, ast.Name):
                    full_name = f"{node.func.value.id}.{name}"
                    if full_name in COMPLEX_METHODS:
                        for idx in COMPLEX_METHODS[full_name]:
                            if len(node.args) > idx and check_arg(node.args[idx]):
                                print(f"{filepath}:{node.lineno} - {full_name} - {node.args[idx].value!r}")
            elif isinstance(node.func, ast.Name):
                name = node.func.id

            if name in TARGET_METHODS or name in TARGET_CLASSES:
                if len(node.args) > 0 and check_arg(node.args[0]):
                    print(f"{filepath}:{node.lineno} - {name} - {node.args[0].value!r}")

def main():
    root_dir = Path(__file__).resolve().parent.parent
    for d in TARGET_DIRS:
        target_path = root_dir / d
        if not target_path.exists():
            continue
        for root, _, files in os.walk(target_path):
            for file in files:
                if file.endswith('.py'):
                    analyze_file(os.path.join(root, file))

if __name__ == '__main__':
    main()
