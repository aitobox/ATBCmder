"""
Automated Demo Recording and Showcase Script for ATBCmder.

Drives the interactive onboarding tutorial alongside real file operations
(copy, thumbnails, F3 viewer, F4 editor, dual panels) inside a 1080p sandboxed
environment for screen recording and promotional video editing.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import Callable, Optional

DEMO_ARTIFACT_NAMES = {
    "demo_project",
    "ATBCmderScreenshot.zip",
}


def clean_demo_artifacts(target_dir: str) -> list[str]:
    """
    Safely removes only demo-generated files/directories from target_dir.

    Never deletes preexisting user files. Returns the list of paths removed.
    """
    removed: list[str] = []
    if not os.path.exists(target_dir):
        return removed

    for entry in os.listdir(target_dir):
        if entry in DEMO_ARTIFACT_NAMES or entry.startswith("demo_"):
            full_path = os.path.join(target_dir, entry)
            try:
                if os.path.isdir(full_path) and not os.path.islink(full_path):
                    shutil.rmtree(full_path)
                else:
                    os.remove(full_path)
                removed.append(full_path)
            except Exception as e:
                print(f"[Demo] Warning: could not remove artifact {full_path}: {e}")

    return removed


def create_demo_config(
    config_dir: str,
    left_path: str,
    right_path: str,
    width: int = 1920,
    height: int = 1080,
) -> str:
    """
    Generate an isolated, pristine atbcmder.xml configuration in config_dir.

    Pre-sets panel directories, window geometry, and tutorial status flags.
    """
    os.makedirs(config_dir, exist_ok=True)
    config_file = os.path.join(config_dir, "atbcmder.xml")

    xml_content = f"""<?xml version="1.0" encoding="utf-8"?>
<doublecmd>
  <panels>
    <left_path Value="{left_path}"/>
    <right_path Value="{right_path}"/>
  </panels>
  <window>
    <width Value="{width}"/>
    <height Value="{height}"/>
    <maximized Value="False"/>
  </window>
  <tutorial>
    <completed Value="False"/>
    <welcome_shown Value="True"/>
  </tutorial>
  <middle_toolbar>
    <show_toolbar Value="True"/>
  </middle_toolbar>
  <ui>
    <theme Value="stylish"/>
    <font_size Value="14"/>
  </ui>
</doublecmd>
"""
    with open(config_file, "w", encoding="utf-8") as f:
        f.write(xml_content)

    return config_file
