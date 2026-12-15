"""
File associations system — map file extensions to custom actions ("Open With").

Persists associations in a **standalone XML file** (``atbcmder_file_associations.xml``)
separate from the main app config. Supports both internal (``cm_*``) commands and
external shell commands with token substitution (``%f``, ``%d``, ``%n``, ``%e``).
"""
from __future__ import annotations

import logging
import os
import re
import shlex
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from defusedxml import DefusedXmlException
import defusedxml.ElementTree as defused_ET

from atbcmder.core.config import Config, config_directory, to_xml_bytes
from atbcmder.utils.atomic_write import atomic_write_bytes

_log = logging.getLogger(__name__)

_ASSOC_FILENAME = "atbcmder_file_associations.xml"


def associations_file_path() -> Path:
    """Return the absolute path to the file associations XML file."""
    return config_directory() / _ASSOC_FILENAME


# ---------------------------------------------------------------------------
# Token substitution
# ---------------------------------------------------------------------------

def _quote_unquoted(val: str) -> str:
    """Quote *val* for a bare shell word on the current platform."""
    if sys.platform == "win32":
        # cmd.exe: wrap in double quotes (neutralises & | < > ^); '"' cannot
        # appear in Windows file names and is dropped defensively.
        return '"' + val.replace('"', "") + '"'
    return shlex.quote(val)


def _escape_in_double_quotes(val: str) -> str:
    if sys.platform == "win32":
        return val.replace('"', "")
    for ch in ("\\", '"', "$", "`"):
        val = val.replace(ch, "\\" + ch)
    return val


_SAFE_BARE_RE = re.compile(r"[\w@%+=:,./-]+")


def _format_unquoted_token(val: str) -> str:
    """Format *val* for an unquoted shell position."""
    if not val:
        return '""' if sys.platform == "win32" else "''"
    if _SAFE_BARE_RE.fullmatch(val):
        return val
    return _quote_unquoted(val)


def _format_app_command(
    app_path: str,
    params: str,
    *,
    require_app_bundle: bool = False,
) -> str:
    """Build a shell command invoking *app_path* with double-quote escaping."""
    escaped_path = _escape_in_double_quotes(app_path)
    if sys.platform == "darwin" and (not require_app_bundle or app_path.endswith(".app")):
        return f'open -a "{escaped_path}" {params}'
    return f'"{escaped_path}" {params}'


def _substitute_tokens_win32(command: str, values: dict[str, str]) -> str:
    """Single-pass token scanner for Windows ``cmd.exe`` quoting rules."""
    out: list[str] = []
    n = len(command)
    i = 0
    in_double_quote = False
    while i < n:
        ch = command[i]
        if in_double_quote:
            if ch == '"':
                in_double_quote = False
                out.append(ch)
                i += 1
            elif ch == "%" and command[i : i + 2] in values:
                out.append(_escape_in_double_quotes(values[command[i : i + 2]]))
                i += 2
            else:
                out.append(ch)
                i += 1
        else:
            if ch == '"':
                in_double_quote = True
                out.append(ch)
                i += 1
            elif (
                ch == "'"
                and i + 3 < n
                and command[i + 1 : i + 3] in values
                and command[i + 3] == "'"
            ):
                out.append(_quote_unquoted(values[command[i + 1 : i + 3]]))
                i += 4
            elif ch == "%" and command[i : i + 2] in values:
                out.append(_format_unquoted_token(values[command[i : i + 2]]))
                i += 2
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def _substitute_tokens_posix(command: str, values: dict[str, str]) -> str:
    """Single-pass stateful scanner tracking POSIX shell quote state."""
    out: list[str] = []
    n = len(command)
    i = 0
    quote_state: str | None = None
    while i < n:
        ch = command[i]
        if quote_state is None:
            if ch == "\\" and i + 1 < n and command[i + 1] in ("\\", '"', "'", "$", "`"):
                out.append(command[i : i + 2])
                i += 2
            elif ch in ('"', "'"):
                quote_state = ch
                out.append(ch)
                i += 1
            elif ch == "%" and command[i : i + 2] in values:
                out.append(_format_unquoted_token(values[command[i : i + 2]]))
                i += 2
            else:
                out.append(ch)
                i += 1
        elif quote_state == '"':
            if ch == "\\" and i + 1 < n and command[i + 1] in ("\\", '"', "$", "`"):
                out.append(command[i : i + 2])
                i += 2
            elif ch == '"':
                quote_state = None
                out.append(ch)
                i += 1
            elif ch == "%" and command[i : i + 2] in values:
                out.append(_escape_in_double_quotes(values[command[i : i + 2]]))
                i += 2
            else:
                out.append(ch)
                i += 1
        else:  # quote_state == "'"
            if ch == "'":
                quote_state = None
                out.append(ch)
                i += 1
            elif ch == "%" and command[i : i + 2] in values:
                out.append(values[command[i : i + 2]].replace("'", "'\\''"))
                i += 2
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def substitute_tokens(command: str, filepath: str) -> str:
    """Replace %f, %d, %n, %e tokens in *command* with values from *filepath*.

    Values are shell-escaped so hostile file names (backticks, ``$()``, quotes,
    ``;``, ``&``) cannot inject extra commands.  Tokens already wrapped or
    embedded inside single or double quotes are escaped for that enclosing
    quoting context.  Plain tokens are quoted with ``shlex.quote`` (POSIX) or
    double quotes (Windows).
    """
    directory = os.path.dirname(filepath)
    filename = os.path.basename(filepath)
    name, ext = os.path.splitext(filename)
    ext_no_dot = ext.lstrip(".")
    values = {"%f": filepath, "%d": directory, "%n": name, "%e": ext_no_dot}

    if sys.platform == "win32":
        return _substitute_tokens_win32(command, values)
    return _substitute_tokens_posix(command, values)


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class FileAction:
    """A single action (command) for a file type."""
    label: str                           # display label (e.g. "Open in VS Code")
    command: str                         # internal cm_* or external shell command
    is_internal: bool = False            # True → cm_* command, False → shell command
    mode: str = "both"                   # "view", "edit", or "both"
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
    """Manages file associations — load, save, match files.

    Persistence uses a standalone XML file (``atbcmder_file_associations.xml``)
    in the config directory. On first load, legacy entries from the main
    config are automatically migrated.
    """

    _EXTERNAL_TAG = "[external]"  # prefix to mark auto-remembered entries

    def __init__(self) -> None:
        self._associations: list[FileAssociation] = []
        self.load()

    # --- persistence (XML) ---

    def load(self) -> None:
        """Load associations from the standalone XML file.

        If the file does not exist, attempt migration from the legacy
        main config, then fall back to built-in defaults.
        """
        self._associations.clear()
        xml_path = associations_file_path()

        if xml_path.exists():
            self._load_xml(xml_path)
        else:
            # Try to migrate from legacy config
            if self._migrate_legacy():
                _log.info("Migrated legacy file associations to %s", xml_path)
            else:
                self._load_defaults()
            self.save()

    def save(self) -> None:
        """Save associations to the standalone XML file."""
        xml_path = associations_file_path()
        xml_path.parent.mkdir(parents=True, exist_ok=True)
        self._save_xml(xml_path)

    def _load_xml(self, path: Path) -> None:
        """Parse associations from an XML file."""
        try:
            tree = defused_ET.parse(path)
            root = tree.getroot()

            for assoc_elem in root.findall("Association"):
                pattern_elem = assoc_elem.find("Pattern")
                pattern = pattern_elem.text.strip() if pattern_elem is not None and pattern_elem.text else "*"

                actions: list[FileAction] = []
                actions_elem = assoc_elem.find("Actions")
                if actions_elem is not None:
                    for action_elem in actions_elem.findall("Action"):
                        label = _xml_text(action_elem, "Label", "Open")
                        command = _xml_text(action_elem, "Command", "cm_Open")
                        mode = _xml_text(action_elem, "Mode", "both")
                        is_internal = _xml_text(action_elem, "IsInternal", "false").lower() == "true"
                        icon = _xml_text(action_elem, "Icon", "") or None

                        actions.append(FileAction(
                            label=label,
                            command=command,
                            is_internal=is_internal,
                            mode=mode,
                            icon=icon,
                        ))

                default_idx_str = assoc_elem.get("defaultAction", "0")
                try:
                    default_idx = int(default_idx_str)
                except ValueError:
                    default_idx = 0

                self._associations.append(FileAssociation(
                    pattern=pattern,
                    actions=actions,
                    default_action_index=default_idx,
                ))
        except (ET.ParseError, DefusedXmlException, OSError) as e:
            _log.error("Failed to parse file associations XML %s: %s", path, e)
            self._load_defaults()

    def _save_xml(self, path: Path) -> None:
        """Write associations to an XML file."""
        root = ET.Element("FileAssociations", version="1")

        for assoc in self._associations:
            assoc_elem = ET.SubElement(root, "Association")
            if assoc.default_action_index != 0:
                assoc_elem.set("defaultAction", str(assoc.default_action_index))

            pattern_elem = ET.SubElement(assoc_elem, "Pattern")
            pattern_elem.text = assoc.pattern

            actions_elem = ET.SubElement(assoc_elem, "Actions")
            for action in assoc.actions:
                action_elem = ET.SubElement(actions_elem, "Action")

                label_elem = ET.SubElement(action_elem, "Label")
                label_elem.text = action.label

                cmd_elem = ET.SubElement(action_elem, "Command")
                cmd_elem.text = action.command

                mode_elem = ET.SubElement(action_elem, "Mode")
                mode_elem.text = action.mode

                internal_elem = ET.SubElement(action_elem, "IsInternal")
                internal_elem.text = str(action.is_internal).lower()

                if action.icon:
                    icon_elem = ET.SubElement(action_elem, "Icon")
                    icon_elem.text = action.icon

        ET.indent(root, space="  ")
        atomic_write_bytes(
            path, to_xml_bytes(root)
        )

    # --- migration from legacy config ---

    def _migrate_legacy(self) -> bool:
        """Migrate associations from the old main config (``file_types.associations``
        and ``tools.viewer`` / ``tools.editor``) to the new system.

        Returns True if any legacy data was found and migrated.
        """
        migrated = False
        cfg = Config()

        # 1. Migrate old file_types.associations (JSON list in main config)
        raw = cfg.get("file_types", "associations", default=None)
        if raw and isinstance(raw, list):
            for assoc_data in raw:
                if isinstance(assoc_data, dict):
                    actions = []
                    for a in assoc_data.get("actions", []):
                        if isinstance(a, dict):
                            actions.append(FileAction(
                                label=a.get("label", "Open"),
                                command=a.get("command", "cm_Open"),
                                is_internal=a.get("is_internal", False),
                                mode=a.get("mode", "both"),
                                icon=a.get("icon"),
                            ))
                    self._associations.append(FileAssociation(
                        pattern=assoc_data.get("pattern", "*"),
                        actions=actions,
                        default_action_index=assoc_data.get("default_action_index", 0),
                    ))
            migrated = True

        # 2. Migrate old "External Viewer" (tools.viewer)
        viewer_path = cfg.get("tools", "viewer", default="")
        viewer_enabled = cfg.get("tools", "viewer_enabled", default=False)
        if viewer_path and viewer_enabled:
            params = cfg.get("tools", "viewer_params", default="%f")
            if not params:
                params = "%f"
            command = _format_app_command(viewer_path, params, require_app_bundle=True)

            app_name = Path(viewer_path).stem
            if app_name.endswith(".app"):
                app_name = app_name[:-4]

            # Add as a catch-all view association
            viewer_action = FileAction(
                label=f"{self._EXTERNAL_TAG} View with {app_name}",
                command=command,
                is_internal=False,
                mode="view",
            )
            # Check if we already have a catch-all; if so, add action to it
            catch_all = next((a for a in self._associations if a.pattern == "*"), None)
            if catch_all:
                catch_all.actions.insert(0, viewer_action)
                catch_all.default_action_index = 0
            else:
                self._associations.append(FileAssociation(
                    pattern="*",
                    actions=[viewer_action],
                    default_action_index=0,
                ))
            migrated = True

        # 3. Migrate old "External Editor" (tools.editor)
        editor_path = cfg.get("tools", "editor", default="")
        editor_enabled = cfg.get("tools", "editor_enabled", default=False)
        if editor_path and editor_enabled:
            params = cfg.get("tools", "editor_params", default="%f")
            if not params:
                params = "%f"
            command = _format_app_command(editor_path, params, require_app_bundle=True)

            app_name = Path(editor_path).stem
            if app_name.endswith(".app"):
                app_name = app_name[:-4]

            editor_action = FileAction(
                label=f"{self._EXTERNAL_TAG} Edit with {app_name}",
                command=command,
                is_internal=False,
                mode="edit",
            )
            catch_all = next((a for a in self._associations if a.pattern == "*"), None)
            if catch_all:
                catch_all.actions.insert(0, editor_action)
            else:
                self._associations.append(FileAssociation(
                    pattern="*",
                    actions=[editor_action],
                    default_action_index=0,
                ))
            migrated = True

        return migrated

    # --- defaults ---

    def _load_defaults(self) -> None:
        """Load built-in default associations."""
        self._associations = [
            FileAssociation(
                pattern="*.py",
                actions=[
                    FileAction(label="Edit", command="cm_Edit", is_internal=True, mode="edit"),
                    FileAction(label="View", command="cm_View", is_internal=True, mode="view"),
                    FileAction(label="Run", command="python3 %f", mode="edit"),
                ],
            ),
            FileAssociation(
                pattern="*.txt",
                actions=[
                    FileAction(label="View", command="cm_View", is_internal=True, mode="view"),
                    FileAction(label="Edit", command="cm_Edit", is_internal=True, mode="edit"),
                ],
            ),
            FileAssociation(
                pattern="*.ini",
                actions=[
                    FileAction(label="View", command="cm_View", is_internal=True, mode="view"),
                    FileAction(label="Edit", command="cm_Edit", is_internal=True, mode="edit"),
                ],
            ),
            FileAssociation(
                pattern="*",
                actions=[
                    FileAction(label="Open", command="cm_Open", is_internal=True, mode="both"),
                ],
            ),
        ]

    # --- match ---

    def match(self, filepath: str) -> list[FileAssociation]:
        """Return associations matching *filepath*, most specific first.

        Matching is case-insensitive (e.g. *.jpg matches PHOTO.JPG) and handles
        both POSIX and Windows path separators.
        """
        import fnmatch
        name = os.path.basename(filepath)
        name_lower = name.lower()

        matches: list[FileAssociation] = []
        for assoc in self._associations:
            pattern = assoc.pattern
            if fnmatch.fnmatch(name_lower, pattern.lower()):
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

    def get_action_for_mode(self, filepath: str, mode: str = "view") -> Optional[FileAction]:
        """Return the best action for *filepath* matching *mode* ('view' or 'edit').

        Specific patterns win. After them come the global external viewer or
        editor from Options (``tools.viewer`` / ``tools.editor``), then external
        actions on the catch-all ``*`` pattern whose mode is exactly *mode*;
        the built-in catch-all "Open" never matches.
        """
        mode_lower = mode.lower()
        catch_all: list[FileAssociation] = []
        for assoc in self.match(filepath):
            if assoc.pattern == "*":
                catch_all.append(assoc)
                continue
            for action in assoc.actions:
                act_mode = (action.mode or "both").lower()
                if act_mode in (mode_lower, "both"):
                    return action
                if mode_lower in action.label.lower():
                    return action

        global_tool = self.global_external_tool(mode_lower)
        if global_tool is not None:
            return global_tool

        for assoc in catch_all:
            for action in assoc.actions:
                if not action.is_internal and (action.mode or "").lower() == mode_lower:
                    return action
        return None

    @staticmethod
    def global_external_tool(mode: str) -> Optional[FileAction]:
        """The enabled external viewer (``mode="view"``) or editor (``"edit"``) from Options."""
        key = {"view": "viewer", "edit": "editor"}.get(mode.lower())
        if key is None:
            return None
        cfg = Config()
        app_path = str(cfg.get("tools", key, default="") or "").strip()
        if not app_path or not cfg.get("tools", f"{key}_enabled", default=False):
            return None
        params = str(cfg.get("tools", f"{key}_params", default="") or "").strip() or "%f"
        app_name = Path(app_path).name
        if app_name.endswith(".app"):
            app_name = app_name[:-4]
        return FileAction(
            label=f"{mode.title()} with {app_name}",
            command=_format_app_command(app_path, params, require_app_bundle=True),
            is_internal=False,
            mode=mode.lower(),
        )

    # --- CRUD ---

    def list_associations(self) -> list[FileAssociation]:
        """List all associations."""
        return list(self._associations)

    def set_associations(self, associations: list[FileAssociation]) -> None:
        """Replace all associations with *associations* and save."""
        self._associations = list(associations)
        self.save()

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

    # --- External app remember helpers ---

    def remember_external_app(
        self,
        extension: str,
        app_name: str,
        app_path: str,
        mode: str = "view",
        app_args: tuple[str, ...] = (),
    ) -> None:
        """Persist the user's choice to always open *extension* with *app_name*.

        Args:
            extension: Dot-prefixed lowercase extension, e.g. ``".pages"``.
            app_name: Human-readable app name, e.g. ``"Keynote"``.
            app_path: Full path to the app executable/bundle.
            mode: ``"view"`` or ``"edit"`` — determines the command label.
            app_args: Optional static arguments before the file path (e.g. Flatpak ``("run", app_id)``).
        """
        ext = extension if extension.startswith(".") else f".{extension}"
        pattern = f"*{ext}"
        mode_norm = mode.lower()

        # Build the shell command for launching the app
        if app_args:
            quoted_args = " ".join(f'"{_escape_in_double_quotes(a)}"' for a in app_args)
            params = f"{quoted_args} %f"
        else:
            params = "%f"
        command = _format_app_command(app_path, params)

        label = f"{self._EXTERNAL_TAG} {mode_norm.capitalize()} with {app_name}"
        action = FileAction(label=label, command=command, is_internal=False, mode=mode_norm)

        # Check if we already have a remembered external entry for this pattern + mode
        for assoc in self._associations:
            if assoc.pattern.lower() == pattern.lower():
                for i, existing_action in enumerate(assoc.actions):
                    if existing_action.label.startswith(self._EXTERNAL_TAG) and (
                        (existing_action.mode or "").lower() == mode_norm
                        or existing_action.label.lower().startswith(f"{self._EXTERNAL_TAG} {mode_norm} ")
                    ):
                        # Update existing external entry
                        assoc.actions[i] = action
                        assoc.default_action_index = i
                        self.save()
                        return
                # Pattern exists without a remembered external entry for this mode:
                # prepend so it takes precedence without overwriting internal/custom actions.
                assoc.actions.insert(0, action)
                assoc.default_action_index = 0
                self.save()
                return

        # Add new association — insert before the catch-all "*" pattern
        new_assoc = FileAssociation(
            pattern=pattern,
            actions=[action],
            default_action_index=0,
        )
        insert_idx = len(self._associations)
        for i, a in enumerate(self._associations):
            if a.pattern == "*":
                insert_idx = i
                break
        self._associations.insert(insert_idx, new_assoc)
        self.save()

    def get_remembered_app(self, filepath: str, mode: str = "view") -> Optional[FileAction]:
        """Return a remembered or configured external app action for *filepath*, if any.

        Args:
            filepath: File path to look up.
            mode: ``"view"`` or ``"edit"``.

        Returns:
            The :class:`FileAction` if an external handler is configured for this file and mode,
            or ``None``.
        """
        action = self.get_action_for_mode(filepath, mode)
        if action and not action.is_internal:
            return action
        return None

    def reset_to_defaults(self) -> None:
        """Reset to default associations."""
        self._load_defaults()
        self.save()


# ---------------------------------------------------------------------------
# XML helpers
# ---------------------------------------------------------------------------

def _xml_text(parent: ET.Element, tag: str, default: str = "") -> str:
    """Get text content of a child element, or *default* if missing."""
    elem = parent.find(tag)
    if elem is not None and elem.text:
        return elem.text.strip()
    return default