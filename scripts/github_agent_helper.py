#!/usr/bin/env python3
"""
GitHub Agent Helper CLI for ATB GitHub automation series.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import yaml

STATE_FILE = Path(".github-agent-state.yml")
CONFIG_FILE = Path(".github-agent.yml")
TOKEN_FILE = Path("/Users/brainzhang/work/aitobox/ATBCmder/.atb_env/token")


def get_token() -> str:
    if CONFIG_FILE.exists():
        try:
            cfg = yaml.safe_load(CONFIG_FILE.read_text()) or {}
            tok = (cfg.get("github") or {}).get("token")
            if tok:
                return tok
        except Exception:
            pass
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    if TOKEN_FILE.exists():
        content = TOKEN_FILE.read_text().strip()
        for line in content.splitlines():
            line = line.strip()
            if line.startswith("GH_TOKEN="):
                return line.split("=", 1)[1].strip()
            elif line.startswith("GITHUB_TOKEN="):
                return line.split("=", 1)[1].strip()
            elif line:
                return line
    return ""


def run_gh_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    tok = get_token()
    if tok:
        env["GH_TOKEN"] = tok
    return subprocess.run(cmd, env=env, capture_output=True, text=True)


def init_config() -> None:
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text("""# GitHub Agent Configuration
github:
  owner: "aitobox"
  repo: "ATBCmder"
  token: ""
  base_branch: "main"

labels:
  priority_high: "priority:high"
  priority_medium: "priority:medium"
  priority_low: "priority:low"
  bug: "bug"
  feature: "feature"
  enhancement: "enhancement"

issue_picker:
  execution_mode: "single" # single | continuous

issue_creator:
  granularity: "task" # task | epic | story

pr:
  reviewers: []
  draft: false
""")
        print("Initialized .github-agent.yml")
    else:
        print(".github-agent.yml already exists")


def get_state() -> dict:
    if not STATE_FILE.exists():
        return {"state": "idle", "last_updated": None}
    try:
        data = yaml.safe_load(STATE_FILE.read_text())
        return data or {"state": "idle"}
    except Exception as e:
        return {"state": "idle", "error": str(e)}


def set_state(
    state: str | None = None,
    key: str | None = None,
    value: str | None = None,
    json_data: str | None = None,
) -> None:
    current = get_state()
    if state:
        current["state"] = state
    if key and value is not None:
        try:
            current[key] = json.loads(value)
        except Exception:
            current[key] = value
    if json_data:
        try:
            extra = json.loads(json_data)
            current.update(extra)
        except Exception as e:
            print(f"Error parsing json_data: {e}", file=sys.stderr)

    current["last_updated"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    tmp_fd, tmp_path = tempfile.mkstemp(dir=".", suffix=".tmp")
    with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
        yaml.safe_dump(current, f, sort_keys=False)
    os.replace(tmp_path, STATE_FILE)
    print(f"Updated state to {current.get('state')}")


def rank_issues() -> None:
    # Read issues from stdin if available, otherwise fetch from gh
    issues = None
    if not sys.stdin.isatty():
        try:
            input_text = sys.stdin.read().strip()
            if input_text:
                issues = json.loads(input_text)
        except Exception:
            issues = None

    if issues is None:
        proc = run_gh_cmd([
            "gh", "issue", "list", "--state", "open",
            "--json", "number,title,labels,body,url"
        ])
        if proc.returncode != 0:
            print(f"Error querying gh: {proc.stderr}", file=sys.stderr)
            sys.exit(1)
        issues = json.loads(proc.stdout)

    labels_cfg = {}
    if CONFIG_FILE.exists():
        try:
            cfg = yaml.safe_load(CONFIG_FILE.read_text()) or {}
            labels_cfg = cfg.get("labels", {})
        except Exception:
            pass

    p_high = labels_cfg.get("priority_high", "priority:high").lower().replace(" ", "")
    bug_label = labels_cfg.get("bug", "bug").lower()

    # 1. Serial Gate: Check in-progress
    in_progress_issues = []
    for issue in issues:
        lbls = [
            l.get("name", "").lower() if isinstance(l, dict) else str(l).lower()
            for l in (issue.get("labels") or [])
        ]
        if "in-progress" in lbls:
            in_progress_issues.append(issue)

    if in_progress_issues:
        active = in_progress_issues[0]
        act_num = active.get("number")
        act_title = active.get("title")
        print(
            f"SERIAL_GUARD_BLOCKED: Issue #{act_num} (\"{act_title}\") is already in-progress. "
            "Exiting to maintain serial execution.",
            file=sys.stderr
        )
        print(json.dumps([]))
        sys.exit(0)

    # 2. Filter out in-pr
    filtered = []
    for issue in issues:
        lbls = [
            l.get("name", "").lower() if isinstance(l, dict) else str(l).lower()
            for l in (issue.get("labels") or [])
        ]
        if "in-pr" in lbls:
            continue
        filtered.append(issue)

    def sort_key(item: dict) -> tuple:
        lbls = [
            l.get("name", "").lower().replace(" ", "") if isinstance(l, dict) else str(l).lower().replace(" ", "")
            for l in (item.get("labels") or [])
        ]
        is_high = 0 if p_high in lbls else 1
        is_bug = 0 if bug_label in lbls else 1
        num = item.get("number") if item.get("number") is not None else sys.maxsize
        return (is_high, is_bug, num)

    ranked = sorted(filtered, key=sort_key)
    print(json.dumps(ranked, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="GitHub Agent Helper CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init-config", help="Initialize .github-agent.yml template")

    state_p = subparsers.add_parser("get-state", help="Print current agent state")

    set_p = subparsers.add_parser("set-state", help="Set agent state")
    set_p.add_argument("--state", type=str, help="State machine value")
    set_p.add_argument("--key", type=str, help="Specific key to update")
    set_p.add_argument("--value", type=str, help="Value for key")
    set_p.add_argument("--json-data", type=str, help="JSON dictionary to merge")

    subparsers.add_parser("rank-issues", help="Rank open issues following serial & priority gates")

    args = parser.parse_args()
    if args.command == "init-config":
        init_config()
    elif args.command == "get-state":
        print(json.dumps(get_state(), indent=2))
    elif args.command == "set-state":
        set_state(state=args.state, key=args.key, value=args.value, json_data=args.json_data)
    elif args.command == "rank-issues":
        rank_issues()


if __name__ == "__main__":
    main()
