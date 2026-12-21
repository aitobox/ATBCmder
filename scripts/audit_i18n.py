#!/usr/bin/env python3
import ast
import os
import sys
from pathlib import Path
from typing import Any

# Directories to scan
TARGET_DIRS: list[str] = ["src/atbcmder/ui", "src/atbcmder/core"]

# Methods to check
TARGET_METHODS: set[str] = {
    'setText', 'setWindowTitle', 'setToolTip', 'setStatusTip',
    'setPlaceholderText', 'setHeaderLabel', 'showMessage',
    'addAction', 'addMenu', 'addItem', 'addItems', 'setTitle'
}

# Classes to check
TARGET_CLASSES: set[str] = {
    'QAction', 'QMenu', 'QLabel', 'QPushButton', 'QCheckBox', 'QRadioButton',
    'QGroupBox', 'QComboBox', 'QTabWidget', 'QListWidgetItem', 'QTableWidgetItem',
    'QTreeWidgetItem', 'QToolButton'
}

# Complex static methods where args[1] or args[2] might be text
COMPLEX_METHODS: dict[str, list[int]] = {
    'QMessageBox.information': [1, 2],
    'QMessageBox.warning': [1, 2],
    'QMessageBox.critical': [1, 2],
    'QMessageBox.question': [1, 2],
    'QMessageBox.about': [1, 2],
    'QInputDialog.getText': [1, 2],
    'QInputDialog.getItem': [1, 2],
}

def is_valid_string(s: Any) -> bool:
    if not isinstance(s, str):
        return False
    if not any(c.isalpha() for c in s):
        return False
    return True

def check_arg(arg: ast.expr) -> bool:
    if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) and arg.func.id in ('tr', 'ptr'):
        return False # Safe, wrapped in tr()/ptr()
    if isinstance(arg, ast.Constant) and is_valid_string(arg.value):
        return True # Violation!
    if isinstance(arg, (ast.List, ast.Tuple)):
        for el in arg.elts:
            if isinstance(el, ast.Constant) and is_valid_string(el.value):
                return True
    return False # Safe, wrapped in tr()
    if isinstance(arg, ast.Constant) and is_valid_string(arg.value):
        return True # Violation!
    return False

def analyze_file(filepath: str | Path) -> None:
    filepath_str = str(filepath)
    with open(filepath_str, 'r', encoding='utf-8') as f:
        source = f.read()
    
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        print(f"Warning: SyntaxError in {filepath_str}: {e}", file=sys.stderr)
        return
    
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = None
            if isinstance(node.func, ast.Attribute):
                name = node.func.attr
                if isinstance(node.func.value, ast.Name):
                    full_name = f"{node.func.value.id}.{name}"
                    if full_name in COMPLEX_METHODS:
                        for idx in COMPLEX_METHODS[full_name]:
                            if len(node.args) > idx and check_arg(node.args[idx]):
                                val = ast.unparse(node.args[idx])
                                print(f"{filepath_str}:{node.lineno} - {full_name} - {val}")
            elif isinstance(node.func, ast.Name):
                name = node.func.id

            if name in TARGET_METHODS or name in TARGET_CLASSES:
                if len(node.args) > 0 and check_arg(node.args[0]):
                    val = ast.unparse(node.args[0])
                    print(f"{filepath_str}:{node.lineno} - {name} - {val}")

def main() -> None:
    root_dir: Path = Path(__file__).resolve().parent.parent
    for d in TARGET_DIRS:
        target_path: Path = root_dir / d
        if not target_path.exists():
            continue
        for root, _, files in os.walk(target_path):
            for file in files:
                if file.endswith('.py'):
                    analyze_file(os.path.join(root, file))

if __name__ == '__main__':
    main()
