#!/usr/bin/env python3
"""scripts/ci/merge_universal_app.py

Merges two macOS .app bundles (arm64 and x86_64) into a single Universal 2 bundle
by identifying all Mach-O binaries and executing `lipo -create` on them.
Preserves symlinks, directory structure, and non-binary resources.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Set

MACHO_MAGICS = {
    b"\xfe\xed\xfa\xce",  # MH_MAGIC (32-bit big endian)
    b"\xce\xfa\xed\xfe",  # MH_CIGAM (32-bit little endian)
    b"\xfe\xed\xfa\xcf",  # MH_MAGIC_64 (64-bit big endian)
    b"\xcf\xfa\xed\xfe",  # MH_CIGAM_64 (64-bit little endian)
    b"\xca\xfe\xba\xbe",  # FAT_MAGIC (Universal fat binary big endian)
    b"\xbe\xba\xfe\xca",  # FAT_CIGAM (Universal fat binary little endian)
}

def is_macho_binary(filepath: str) -> bool:
    """Check if the given file starts with a Mach-O magic signature."""
    if not os.path.isfile(filepath) or os.path.islink(filepath):
        return False
    try:
        with open(filepath, "rb") as f:
            magic = f.read(4)
            return magic in MACHO_MAGICS
    except (OSError, IOError):
        return False

def get_macho_archs(filepath: str) -> List[str]:
    """Retrieve architecture list from a Mach-O binary using `lipo -info`."""
    try:
        res = subprocess.run(["lipo", "-info", filepath], capture_output=True, text=True, check=True)
        output = res.stdout.strip()
        # Example output formats:
        # "Architectures in the fat file: ... are: x86_64 arm64"
        # "Non-fat file: ... is architecture: arm64"
        if "are:" in output:
            return output.split("are:")[-1].strip().split()
        elif "is architecture:" in output:
            return [output.split("is architecture:")[-1].strip()]
    except Exception as e:
        print(f"⚠️  Warning: Failed to inspect arch for {filepath}: {e}", file=sys.stderr)
    return []

def run_lipo(arm_path: str, x86_path: str, out_path: str) -> None:
    """Run `lipo -create` to merge arm64 and x86_64 binaries into out_path."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cmd = ["lipo", "-create", arm_path, x86_path, "-output", out_path]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        # If one or both are already fat binaries or share architectures,
        # fallback to copying the one that already covers the required architectures.
        arm_archs = set(get_macho_archs(arm_path))
        x86_archs = set(get_macho_archs(x86_path))
        if arm_archs >= {"arm64", "x86_64"}:
            shutil.copy2(arm_path, out_path)
            return
        elif x86_archs >= {"arm64", "x86_64"}:
            shutil.copy2(x86_path, out_path)
            return
        elif arm_archs and arm_archs == x86_archs:
            shutil.copy2(arm_path, out_path)
            return
        print(f"❌ lipo failed for {out_path}: {e.stderr}", file=sys.stderr)
        raise

def merge_bundles(arm_app: str, x86_app: str, out_app: str) -> None:
    """Deep merge arm64 and x86_64 bundles into out_app."""
    arm_path = Path(arm_app).resolve()
    x86_path = Path(x86_app).resolve()
    out_path = Path(out_app).resolve()

    if not arm_path.exists() or not arm_path.is_dir():
        raise FileNotFoundError(f"ARM app bundle not found at {arm_path}")
    if not x86_path.exists() or not x86_path.is_dir():
        raise FileNotFoundError(f"x86 app bundle not found at {x86_path}")

    if out_path.exists():
        shutil.rmtree(out_path)
    out_path.mkdir(parents=True, exist_ok=True)

    processed_relative_paths: Set[str] = set()

    # 1. Walk through ARM bundle and match with x86
    print(f"🚀 Merging {arm_path.name} (arm64) and {x86_path.name} (x86_64) -> {out_path.name}...")
    lipo_count = 0
    copy_count = 0
    symlink_count = 0

    for root, dirs, files in os.walk(arm_path):
        rel_dir = os.path.relpath(root, arm_path)
        dest_dir = out_path if rel_dir == "." else out_path / rel_dir
        dest_dir.mkdir(parents=True, exist_ok=True)

        for d in dirs:
            dir_full = Path(root) / d
            if dir_full.is_symlink():
                target = os.readlink(dir_full)
                link_dest = dest_dir / d
                if link_dest.exists() or link_dest.is_symlink():
                    link_dest.unlink()
                os.symlink(target, link_dest)
                symlink_count += 1

        for f in files:
            arm_file = Path(root) / f
            rel_file = os.path.relpath(arm_file, arm_path)
            processed_relative_paths.add(rel_file)
            out_file = out_path / rel_file
            x86_file = x86_path / rel_file

            if arm_file.is_symlink():
                target = os.readlink(arm_file)
                if out_file.exists() or out_file.is_symlink():
                    out_file.unlink()
                os.symlink(target, out_file)
                symlink_count += 1
                continue

            if is_macho_binary(str(arm_file)):
                if x86_file.exists() and is_macho_binary(str(x86_file)):
                    # Merge both into universal Mach-O
                    run_lipo(str(arm_file), str(x86_file), str(out_file))
                    if out_file.exists():
                        os.chmod(out_file, 0o755)
                    lipo_count += 1
                else:
                    # x86 counterpart missing or not Mach-O, copy arm binary directly
                    shutil.copy2(arm_file, out_file)
                    if out_file.exists():
                        os.chmod(out_file, 0o755)
                    copy_count += 1
            else:
                # Non-binary resource, copy directly
                shutil.copy2(arm_file, out_file)
                copy_count += 1

    # 2. Check for any x86 files not in ARM bundle
    for root, dirs, files in os.walk(x86_path):
        for f in files:
            x86_file = Path(root) / f
            rel_file = os.path.relpath(x86_file, x86_path)
            if rel_file not in processed_relative_paths:
                out_file = out_path / rel_file
                out_file.parent.mkdir(parents=True, exist_ok=True)
                if x86_file.is_symlink():
                    os.symlink(os.readlink(x86_file), out_file)
                    symlink_count += 1
                else:
                    shutil.copy2(x86_file, out_file)
                    if is_macho_binary(str(out_file)):
                        os.chmod(out_file, 0o755)
                    copy_count += 1

    print(f"✅ Merge complete: {lipo_count} Mach-O binaries lipo'd, {copy_count} resources copied, {symlink_count} symlinks preserved.")

def main():
    parser = argparse.ArgumentParser(description="Merge arm64 and x86_64 .app bundles into a Universal 2 bundle.")
    parser.add_argument("--arm-app", required=True, help="Path to arm64 .app bundle")
    parser.add_argument("--x86-app", required=True, help="Path to x86_64 .app bundle")
    parser.add_argument("--output-app", required=True, help="Path to output Universal .app bundle")

    args = parser.parse_args()
    merge_bundles(args.arm_app, args.x86_app, args.output_app)

if __name__ == "__main__":
    main()
