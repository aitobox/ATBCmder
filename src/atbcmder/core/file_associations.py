"""
File associations system — map file extensions to custom actions ("Open With").

Supports both internal (``cm_*``) commands and external shell commands
with token substitution (``%f``, ``%d``, ``%n``, ``%e``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from atbcmder.core.config import Config


CONF_SECTION = "file_associations"


# ---------------------------------------------------------------------------
# Token substitution
# ---------------------------------------------------------------------------

def substitute_tokens(command: str, filepath: str) -> str:
    """Replace %f, %d, %n, %e tokens in *command* with values from *filepath*."""
    import os
    directory = os.path.dirname(filepath)
    filename = os.path.basename(filepath)
    name, ext = os.path.splitext(filename)
    ext = ext.lstrip(".")

    result = command
    result = result.replace("%f", filepath)
    result = result.replace("%d", directory)
    result = result.replace("%n", name)
    result = result.replace("%e", ext)
    return result


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class FileAction:
    """A single action (command) for a file type."""
    label: str                           # display label (e.g. "Open in VS Code")
    command: str                         # internal cm_* or external shell command
    is_internal: bool = False            # True → cm_* command, False → shell command
    icon: Optional[str] = None


@dataclass
class FileAssociation:
    """Associations for a file pattern (e.g. '*.py', '*.txt', 'text/plain')."""
    pattern: str                         # glob pattern or MIME type
    actions: list[FileAction] = field(default_factory=list)
    default_action_index: int = 0

    @property
    def default_action(self) -> Optional[FileAction]:
        if 0 <= self.default_action_index < len(self.actions):
            return self.actions[self.default_action_index]
        return None


# ---------------------------------------------------------------------------
# Association manager
# ---------------------------------------------------------------------------

class AssociationManager:
    """Manages file associations — load, save, match files."""

    def __init__(self) -> None:
        self._associations: list[FileAssociation] = []
        self.load()

    # --- persistence ---

    def load(self) -> None:
        """Load associations from config."""
        self._associations.clear()
        cfg = Config()
        raw = cfg.get("file_types", "associations", default=None)
        if raw is None:
            self._load_defaults()
            return

        if isinstance(raw, list):
            for assoc_data in raw:
                if isinstance(assoc_data, dict):
                    actions = [
                        FileAction(**{k: v for k, v in a.items() if k in FileAction.__dataclass_fields__})
                        for a in assoc_data.get("actions", [])
                    ]
                    self._associations.append(FileAssociation(
                        pattern=assoc_data.get("pattern", "*"),
                        actions=actions,
                        default_action_index=assoc_data.get("default_action_index", 0),
                    ))

    def save(self) -> None:
        """Save associations to config."""
        cfg = Config()
        data = []
        for assoc in self._associations:
            data.append({
                "pattern": assoc.pattern,
                "actions": [
                    {k: v for k, v in a.__dict__.items() if v is not None}
                    for a in assoc.actions
                ],
                "default_action_index": assoc.default_action_index,
            })
        cfg.set("file_types", "associations", data)

    def _load_defaults(self) -> None:
        """Load default associations."""
        self._associations = [
            FileAssociation(
                pattern="*.py",
                actions=[
                    FileAction(label="Edit", command="cm_Edit", is_internal=True),
                    FileAction(label="Run", command="python3 %f"),
                ],
            ),
            FileAssociation(
                pattern="*.txt",
                actions=[
                    FileAction(label="View", command="cm_View", is_internal=True),
                    FileAction(label="Edit", command="cm_Edit", is_internal=True),
                ],
            ),
            FileAssociation(
                pattern="*",
                actions=[
                    FileAction(label="Open", command="cm_Open", is_internal=True),
                ],
            ),
        ]

    # --- match ---

    def match(self, filepath: str) -> list[FileAssociation]:
        """Return associations matching *filepath*, most specific first."""
        import fnmatch
        name = filepath.split("/")[-1] if "/" in filepath else filepath

        matches: list[FileAssociation] = []
        for assoc in self._associations:
            pattern = assoc.pattern
            if fnmatch.fnmatch(name, pattern):
                matches.append(assoc)

        # Sort by specificity: more characters in pattern = more specific
        matches.sort(key=lambda a: len(a.pattern), reverse=True)
        return matches

    def get_default_action(self, filepath: str) -> Optional[FileAction]:
        """Get the default action for *filepath*."""
        matches = self.match(filepath)
        for assoc in matches:
            if assoc.default_action:
                return assoc.default_action
        return None

    def get_all_actions(self, filepath: str) -> list[FileAction]:
        """Get all actions for *filepath*, deduplicated."""
        matches = self.match(filepath)
        actions: list[FileAction] = []
        seen: set[str] = set()
        for assoc in matches:
            for action in assoc.actions:
                key = action.label + action.command
                if key not in seen:
                    actions.append(action)
                    seen.add(key)
        return actions

    # --- CRUD ---

    def list_associations(self) -> list[FileAssociation]:
        """List all associations."""
        return list(self._associations)

    def add_association(self, assoc: FileAssociation) -> None:
        """Add an association."""
        self._associations.append(assoc)
        self.save()

    def remove_association(self, pattern: str) -> bool:
        """Remove association(s) matching *pattern*."""
        removed = False
        for i, a in enumerate(self._associations):
            if a.pattern == pattern:
                del self._associations[i]
                removed = True
                break
        if removed:
            self.save()
        return removed

    def reset_to_defaults(self) -> None:
        """Reset to default associations."""
        self._load_defaults()
        self.save()