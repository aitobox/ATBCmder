"""
Tests for demo script Act 5: multi-view modes and Tree View layout showcase.
"""

import os
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication

from atbcmder.ui.main_window import MainWindow

# Import demo components
import importlib.util
import sys
spec = importlib.util.spec_from_file_location("record_demo", "scripts/record_demo.py")
record_demo = importlib.util.module_from_spec(spec)
sys.modules["record_demo"] = record_demo
spec.loader.exec_module(record_demo)



class TestDemoViewModes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_act_5_curriculum_contains_tree_and_multi_views(self):
        """Ensure Act 5 builds comprehensive view mode and Tree View showcase actions."""
        win = MainWindow()
        director = record_demo.DemoDirector(win, speed=100.0)

        left_dir = os.path.dirname(os.path.abspath(__file__))
        right_dir = os.path.dirname(os.path.abspath(__file__))

        record_demo.build_curriculum(director, win, left_dir, right_dir, act_filter=5)

        action_names = [a.name for a in director._queue]

        # Verify key view modes are represented
        self.assertTrue(any("Thumbnails" in name for name in action_names), f"Missing Thumbnails in {action_names}")
        self.assertTrue(any("Brief" in name for name in action_names), f"Missing Brief in {action_names}")
        self.assertTrue(any("Flat" in name for name in action_names), f"Missing Flat in {action_names}")
        self.assertTrue(any("Columns" in name for name in action_names), f"Missing Columns in {action_names}")

        # Verify tree modes and asymmetric layout are represented
        self.assertTrue(any("Tree" in name and "Single" in name for name in action_names), f"Missing Single Tree in {action_names}")
        self.assertTrue(any("Both" in name or "Dual" in name for name in action_names), f"Missing Dual Tree in {action_names}")
        self.assertTrue(any("Asymmetric" in name or "Combo" in name for name in action_names), f"Missing Asymmetric Combo in {action_names}")
        self.assertTrue(any("Restore" in name for name in action_names), f"Missing Restore in {action_names}")

        win.close()

    def test_act_5_execution_and_restoration(self):
        """Execute Act 5 actions and ensure both panels cleanly restore to standard columns view."""
        win = MainWindow()
        director = record_demo.DemoDirector(win, speed=1000.0)

        left_dir = os.path.dirname(os.path.abspath(__file__))
        right_dir = os.path.dirname(os.path.abspath(__file__))

        record_demo.build_curriculum(director, win, left_dir, right_dir, act_filter=5)

        # Execute each action directly
        for action in director._queue:
            action.action_fn()

        left_tab = win.left_panel.current_tab()
        right_tab = win.right_panel.current_tab()

        self.assertIsNotNone(left_tab)
        self.assertIsNotNone(right_tab)

        # Verify restoration of standard columns and no tree mode
        self.assertEqual(left_tab.get_tree_mode(), "none", f"Left tab tree mode should be 'none', got {left_tab.get_tree_mode()}")
        self.assertEqual(right_tab.get_tree_mode(), "none", f"Right tab tree mode should be 'none', got {right_tab.get_tree_mode()}")
        self.assertTrue(left_tab.is_columns_view(), "Left tab should be in columns view")
        self.assertTrue(right_tab.is_columns_view(), "Right tab should be in columns view")
        self.assertFalse(left_tab.is_flat_view(), "Left tab should not be in flat view")
        self.assertFalse(right_tab.is_flat_view(), "Right tab should not be in flat view")

        win.close()
