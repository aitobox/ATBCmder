"""
Tests for demo script Act 6: Universal File Viewer multi-format showcase (F3).
"""

import os
import sys
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication

from atbcmder.ui.main_window import MainWindow

# Import demo components safely
import importlib.util
spec = importlib.util.spec_from_file_location("record_demo", "scripts/record_demo.py")
record_demo = importlib.util.module_from_spec(spec)
sys.modules["record_demo"] = record_demo
spec.loader.exec_module(record_demo)


class TestDemoViewerFormats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_act_6_curriculum_contains_multiformat_viewer_actions(self):
        """Ensure Act 6 builds multi-format preview and F3 showcase actions across 8 formats."""
        win = MainWindow()
        director = record_demo.DemoDirector(win, speed=100.0)

        left_dir = os.path.dirname(os.path.abspath(__file__))
        right_dir = os.path.dirname(os.path.abspath(__file__))

        record_demo.build_curriculum(director, win, left_dir, right_dir, act_filter=6)

        action_names = [a.name for a in director._queue]

        # Verify minimum action count (8 formats * 2 actions + steps + F4 editor)
        self.assertGreaterEqual(len(action_names), 20, f"Expected >= 20 actions in Act 6, got {len(action_names)}")

        # Verify all 8 formats are represented
        self.assertTrue(any("Image" in name for name in action_names), f"Missing Image in {action_names}")
        self.assertTrue(any("Code" in name or "Script" in name for name in action_names), f"Missing Code/Script in {action_names}")
        self.assertTrue(any("PDF" in name for name in action_names), f"Missing PDF in {action_names}")
        self.assertTrue(any("EPUB" in name for name in action_names), f"Missing EPUB in {action_names}")
        self.assertTrue(any("Spreadsheet" in name or "Excel" in name for name in action_names), f"Missing Spreadsheet in {action_names}")
        self.assertTrue(any("Audio" in name for name in action_names), f"Missing Audio in {action_names}")
        self.assertTrue(any("Video" in name for name in action_names), f"Missing Video in {action_names}")
        self.assertTrue(any("XML" in name for name in action_names), f"Missing XML in {action_names}")

        # Verify F3 shortcut hint is set on all format open actions
        f3_actions = [a for a in director._queue if "Open Format" in a.name]
        self.assertEqual(len(f3_actions), 8, f"Expected 8 Open Format actions, got {len(f3_actions)}")
        for a in f3_actions:
            self.assertEqual(a.banner_shortcut, "F3", f"Action {a.name} missing F3 shortcut hint")
            self.assertTrue(bool(a.banner_title), f"Action {a.name} missing banner title")

        # Verify F4 editor is represented
        self.assertTrue(any("Editor" in name for name in action_names), f"Missing Editor in {action_names}")

        win.close()

    def test_act_6_execution_and_dialog_cleanup(self):
        """Execute Act 6 actions and verify all viewer windows open and close cleanly."""
        win = MainWindow()
        director = record_demo.DemoDirector(win, speed=1000.0)

        left_dir = os.path.dirname(os.path.abspath(__file__))
        right_dir = os.path.dirname(os.path.abspath(__file__))

        record_demo.build_curriculum(director, win, left_dir, right_dir, act_filter=6)

        # Execute each action directly
        for action in director._queue:
            action.action_fn()

        # Verify no dialogs or viewers remained unclosed
        open_viewers = getattr(win, "_open_viewers", [])
        visible_viewers = [v for v in open_viewers if hasattr(v, "isVisible") and v.isVisible()]
        self.assertEqual(len(visible_viewers), 0, f"Viewers remained open: {visible_viewers}")

        open_editors = getattr(win, "_open_editors", [])
        visible_editors = [e for e in open_editors if hasattr(e, "isVisible") and e.isVisible()]
        self.assertEqual(len(visible_editors), 0, f"Editors remained open: {visible_editors}")

        win.close()
