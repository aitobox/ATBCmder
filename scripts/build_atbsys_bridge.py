#!/usr/bin/env python3
"""Build and verify fresh macOS bridge binaries with one release compiler policy."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/atbsys-bridge"
ARCHES = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x86_64", "amd64": "x86_64", "universal": "universal"}
TOOL_TIMEOUT = 60
LIPO_CREATE_TIMEOUT = 120


def _reap_process_group(process: subprocess.Popen[str]) -> None:
    """Terminate an orphaned process group if still alive without masking errors."""
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def run(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
    timeout: int = 600,
    retries: int = 0,
) -> str:
    """Reap compiler descendants on cancellation instead of leaving orphan builds."""
    for attempt in range(retries + 1):
        with subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        ) as process:
            try:
                output, error = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                _reap_process_group(process)
                if attempt < retries:
                    print(
                        f"Retrying timed-out command ({attempt + 1}/{retries}): {Path(command[0]).name}",
                        file=sys.stderr,
                    )
                    continue
                raise
            except BaseException:
                _reap_process_group(process)
                raise
            if process.returncode:
                detail = re.sub(r"https?://[^\s/@]+(?::[^\s/@]*)?@", "https://[redacted]@", error.strip())
                raise ValueError(f"{Path(command[0]).name} failed: {detail or output.strip()}")
            if error.strip():
                print(re.sub(r"https?://[^\s/@]+(?::[^\s/@]*)?@", "https://[redacted]@", error.strip()), file=sys.stderr)
            return output.strip()
    raise AssertionError("unreachable")


def normalize_arch(value: str) -> str:
    try:
        return ARCHES[value]
    except KeyError as error:
        raise ValueError(f"unsupported architecture: {value}") from error


def version_tuple(value: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(?:\.\d+){1,2}", value):
        raise ValueError(f"invalid macOS deployment target: {value}")
    parts = tuple(int(part) for part in value.split("."))
    return (parts + (0, 0, 0))[:3]


def build_plan(arch: str, deployment: str) -> dict[str, str]:
    """Bind C compilation and linking to the same architecture and minimum OS."""
    if sys.platform != "darwin":
        raise ValueError("macOS release builds require Apple command line tools")
    if version_tuple(deployment) < (12, 0, 0):
        raise ValueError("the bridge requires macOS 12.0 or later")
    compiler_version = (SOURCE / ".go-version").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"1\.26\.\d+", compiler_version):
        raise ValueError("release compiler must be a pinned Go 1.26 patch to preserve macOS 12 support")
    clang = run(["/usr/bin/xcrun", "--sdk", "macosx", "--find", "clang"], timeout=TOOL_TIMEOUT, retries=1)
    sdk = run(["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"], timeout=TOOL_TIMEOUT, retries=1)
    flags = ["-isysroot", sdk, "-arch", arch, f"-mmacosx-version-min={deployment}"]
    return {
        "GOOS": "darwin", "GOARCH": "amd64" if arch == "x86_64" else "arm64",
        "GOTOOLCHAIN": "go" + compiler_version, "GOWORK": "off", "GOFLAGS": "",
        "CGO_ENABLED": "1", "CC": shlex.quote(clang), "SDKROOT": sdk,
        "MACOSX_DEPLOYMENT_TARGET": deployment,
        # Explicit flags are part of Go's build cache key. The deployment
        # environment alone can reuse runtime/cgo objects built for a newer OS.
        "CGO_CFLAGS": shlex.join(shlex.split(os.environ.get("CGO_CFLAGS", "")) + flags),
        "CGO_LDFLAGS": shlex.join(shlex.split(os.environ.get("CGO_LDFLAGS", "")) + flags),
    }


def go_command() -> str:
    executable = shutil.which("go")
    if executable:
        return executable
    for candidate in ("/opt/homebrew/bin/go", "/usr/local/go/bin/go", "/usr/local/bin/go"):
        if os.access(candidate, os.X_OK):
            return candidate
    raise ValueError("Go is required; cached user binaries cannot replace the current bridge source")


def check_compiler(plan: dict[str, str]) -> str:
    executable = go_command()
    output = run([executable, "env", "GOVERSION"], cwd=SOURCE, env={**os.environ, **plan})
    if output != plan["GOTOOLCHAIN"]:
        raise ValueError(f"unexpected compiler {output}; expected {plan['GOTOOLCHAIN']}")
    return executable


def verify_binary(binary: Path, arch: str, deployment: str) -> None:
    """Inspect every Mach-O slice without executing cross-architecture code."""
    expected = {"arm64", "x86_64"} if arch == "universal" else {arch}
    try:
        actual = set(run(["/usr/bin/lipo", "-archs", str(binary)], timeout=TOOL_TIMEOUT, retries=1).split())
        if actual != expected:
            raise ValueError(f"architecture mismatch: expected {sorted(expected)}, got {sorted(actual)}")
        commands = run(["/usr/bin/otool", "-arch", "all", "-l", str(binary)], timeout=TOOL_TIMEOUT, retries=1)
    except ValueError as error:
        raise ValueError(f"invalid Mach-O bridge {binary}: {error}") from error
    minimums: list[str] = []
    minimum_command = ""
    for line in commands.splitlines():
        fields = line.split()
        if fields[:1] == ["cmd"]:
            minimum_command = fields[1] if len(fields) > 1 else ""
        elif ((minimum_command == "LC_BUILD_VERSION" and fields[:1] == ["minos"])
              or (minimum_command == "LC_VERSION_MIN_MACOSX" and fields[:1] == ["version"])):
            minimums.append(fields[1])
            minimum_command = ""
    if len(minimums) != len(expected) or any(version_tuple(value) > version_tuple(deployment) for value in minimums):
        raise ValueError(f"Mach-O minimum OS {minimums} does not satisfy declared macOS {deployment}")


def build_binary(output: Path, arch: str, deployment: str) -> None:
    """Install only a completed, inspected binary; preserve old output on failure."""
    output = output.absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".atbsys-build-", dir=output.parent) as staging:
        stage = Path(staging)
        slices = ("arm64", "x86_64") if arch == "universal" else (arch,)
        binaries: list[Path] = []
        for target in slices:
            plan = build_plan(target, deployment)
            executable = check_compiler(plan)
            binary = stage / target
            print(f"Building atbsys: {target}, {plan['GOTOOLCHAIN']}, CGO=1, macOS {deployment}", file=sys.stderr)
            env = {**os.environ, **plan}
            run([executable, "build", "-trimpath", "-ldflags=-s -w", "-o", str(binary), "."], cwd=SOURCE, env=env)
            info = run([executable, "version", "-m", str(binary)], env=env, timeout=TOOL_TIMEOUT, retries=1)
            if "CGO_ENABLED=1" not in info or plan["GOTOOLCHAIN"] not in info.splitlines()[0]:
                raise ValueError("bridge build metadata does not match compiler/CGO policy")
            verify_binary(binary, target, deployment)
            binaries.append(binary)
        result = binaries[0]
        if arch == "universal":
            result = stage / "universal"
            run(["/usr/bin/lipo", "-create", *map(str, binaries), "-output", str(result)], timeout=LIPO_CREATE_TIMEOUT)
            verify_binary(result, arch, deployment)
        result.chmod(0o755)
        os.replace(result, output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", default=platform.machine())
    parser.add_argument("--deployment-target", default=os.environ.get("MACOSX_DEPLOYMENT_TARGET", "12.0"))
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--verify", type=Path)
    action.add_argument("--print-plan", action="store_true")
    action.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        arch = normalize_arch(args.arch)
        if args.verify:
            verify_binary(args.verify, arch, args.deployment_target)
        elif args.output:
            build_binary(args.output, arch, args.deployment_target)
        else:
            targets = ("arm64", "x86_64") if arch == "universal" else (arch,)
            plans = [build_plan(target, args.deployment_target) for target in targets]
            if args.check:
                for plan in plans:
                    check_compiler(plan)
            else:
                print(json.dumps(plans if arch == "universal" else plans[0]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Bridge build error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    def interrupted(_signal: int, _frame: object) -> None:
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    raise SystemExit(main())
