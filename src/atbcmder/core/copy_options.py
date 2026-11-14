"""
Copy/move operation options data model.

Bundles all advanced CopyDialog settings (conflict modes, attribute flags,
filtering, verification) into a single dataclass that flows from the dialog
through to CopyMoveWorker. Persisted to/from the Config XML operations block.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, asdict


class ConflictMode:
    """Conflict resolution strategy constants."""
    ASK = "ask"
    OVERWRITE = "overwrite"
    SKIP = "skip"
    OVERWRITE_OLDER = "overwrite_older"
    RENAME_COPIED = "rename_copied"
    AUTO_RENAME_TARGET = "auto_rename"

    # Directory-specific (subset)
    MERGE = "merge"

    # Attribute-specific (subset)
    SKIP_ATTR = "skip"


@dataclass
class CopyOptions:
    """All advanced copy/move options from the CopyDialog advanced panel.

    `follow_links` is tri-state: True=copy link target, False=preserve link,
    None=system default (do not follow). Matches the TC three-state checkbox.
    """
    conflict_file: str = ConflictMode.ASK
    conflict_dir: str = ConflictMode.ASK
    conflict_attr: str = ConflictMode.ASK
    check_free_space: bool = True
    reserve_space: bool = True
    follow_links: bool | None = True
    correct_links: bool = False
    copy_attributes: bool = True
    drop_readonly: bool = False
    copy_date_time: bool = True
    copy_ownership: bool = False
    exclude_empty_dirs: bool = True
    verify: bool = False
    verify_algorithm: str = "sha256"

    def to_dict(self) -> dict:
        d = asdict(self)
        # follow_links None -> store as "default" sentinel for XML round-trip
        if d["follow_links"] is None:
            d["follow_links"] = "default"
        return d

    @classmethod
    def from_dict(cls, d: dict) -> CopyOptions:
        fl = d.get("follow_links")
        if fl == "default":
            fl = None
        elif fl is not None:
            fl = bool(fl)
        return cls(
            conflict_file=d.get("conflict_file", ConflictMode.ASK),
            conflict_dir=d.get("conflict_dir", ConflictMode.ASK),
            conflict_attr=d.get("conflict_attr", ConflictMode.ASK),
            check_free_space=bool(d.get("check_free_space", True)),
            reserve_space=bool(d.get("reserve_space", True)),
            follow_links=fl,
            correct_links=bool(d.get("correct_links", False)),
            copy_attributes=bool(d.get("copy_attributes", True)),
            drop_readonly=bool(d.get("drop_readonly", False)),
            copy_date_time=bool(d.get("copy_date_time", True)),
            copy_ownership=bool(d.get("copy_ownership", False)),
            exclude_empty_dirs=bool(d.get("exclude_empty_dirs", True)),
            verify=bool(d.get("verify", False)),
            verify_algorithm=d.get("verify_algorithm", "sha256"),
        )


def from_config() -> CopyOptions:
    """Build a CopyOptions instance from the persisted Config operations block."""
    from atbcmder.core.config import Config
    cfg = Config()

    def _get(key: str, default):
        return cfg.get("operations", key, default=default)

    fl_raw = _get("follow_links", True)
    if fl_raw == "default" or fl_raw is None:
        fl: bool | None = None
    else:
        fl = bool(fl_raw)

    return CopyOptions(
        conflict_file=_get("conflict_file", ConflictMode.ASK),
        conflict_dir=_get("conflict_dir", ConflictMode.ASK),
        conflict_attr=_get("conflict_attr", ConflictMode.ASK),
        check_free_space=bool(_get("check_free_space", True)),
        reserve_space=bool(_get("reserve_space", True)),
        follow_links=fl,
        correct_links=bool(_get("correct_links", False)),
        copy_attributes=bool(_get("copy_attributes", True)),
        drop_readonly=bool(_get("drop_readonly", False)),
        copy_date_time=bool(_get("copy_date_time", True)),
        copy_ownership=bool(_get("copy_ownership", False)),
        exclude_empty_dirs=bool(_get("exclude_empty_dirs", True)),
        verify=bool(_get("verify", False)),
        verify_algorithm=_get("verify_algorithm", "sha256"),
    )


def to_config(opts: CopyOptions) -> None:
    """Persist a CopyOptions instance to the Config operations block and save."""
    from atbcmder.core.config import Config
    cfg = Config()
    fl_val = "default" if opts.follow_links is None else opts.follow_links
    cfg.set("operations", "conflict_file", opts.conflict_file)
    cfg.set("operations", "conflict_dir", opts.conflict_dir)
    cfg.set("operations", "conflict_attr", opts.conflict_attr)
    cfg.set("operations", "check_free_space", opts.check_free_space)
    cfg.set("operations", "reserve_space", opts.reserve_space)
    cfg.set("operations", "follow_links", fl_val)
    cfg.set("operations", "correct_links", opts.correct_links)
    cfg.set("operations", "copy_attributes", opts.copy_attributes)
    cfg.set("operations", "drop_readonly", opts.drop_readonly)
    cfg.set("operations", "copy_date_time", opts.copy_date_time)
    cfg.set("operations", "copy_ownership", opts.copy_ownership)
    cfg.set("operations", "exclude_empty_dirs", opts.exclude_empty_dirs)
    cfg.set("operations", "verify", opts.verify)
    cfg.set("operations", "verify_algorithm", opts.verify_algorithm)
    cfg.save()


def auto_rename_target(dest_path: str) -> str:
    """Generate a non-colliding target path using TC's `name (N).ext` pattern.

    Given `/dir/file.txt`, returns `/dir/file (1).txt`, then `/dir/file (2).txt`,
    etc. — the first index N for which the path does not exist.
    """
    d = os.path.dirname(dest_path)
    base, ext = os.path.splitext(os.path.basename(dest_path))
    idx = 1
    while True:
        candidate = os.path.join(d, f"{base} ({idx}){ext}")
        if not os.path.exists(candidate) and not os.path.islink(candidate):
            return candidate
        idx += 1
        if idx > 99999:
            # Safety valve — should never hit in practice.
            return os.path.join(d, f"{base} ({idx}){ext}")


RENAME_ANSWER_PREFIX = "rename:"


def rename_answer_name(answer: str) -> str | None:
    """Return the new file name carried by a ``rename:<name>`` conflict answer.

    The overwrite dialog sends a bare file name (Double Commander's
    ``fsourRenameSource``), which every engine joins onto the target's folder.
    Path components are stripped so the answer can never point outside that
    folder. Returns ``None`` when the answer is not a usable rename.
    """
    if not isinstance(answer, str) or not answer.startswith(RENAME_ANSWER_PREFIX):
        return None
    name = answer[len(RENAME_ANSWER_PREFIX):].replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].strip()
    if name in ("", ".", ".."):
        return None
    return name


def rename_answer_target(dest_path: str, answer: str) -> str:
    """Local target for a ``rename:<name>`` answer that never replaces an existing file."""
    name = rename_answer_name(answer)
    if name is None:
        return auto_rename_target(dest_path)
    candidate = os.path.join(os.path.dirname(dest_path), name)
    if os.path.exists(candidate) or os.path.islink(candidate):
        return auto_rename_target(candidate)
    return candidate
