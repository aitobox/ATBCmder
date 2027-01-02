"""Pure parsing, formatting, JSONPath/XPath, and subtree helpers for DataPanel.

Supports JSON, JSONL/NDJSON, TOML, single- and multi-document YAML, XML, and
binary/XML Plist, and MessagePack, CBOR and BSON, including transparent UTF-8 BOM handling across all formats.
"""
from __future__ import annotations

import io
import json
import logging
import plistlib
import re
from typing import Any, Callable

from atbcmder.utils import fast_json

from .binary_data import BINARY_DATA_EXTENSIONS, decode_binary_data

_log = logging.getLogger(__name__)
_SIMPLE_JSONPATH_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_UTF8_BOM = b"\xef\xbb\xbf"


def strip_utf8_bom_bytes(raw: bytes) -> bytes:
    """Strip a leading UTF-8 BOM byte sequence if present."""
    if raw.startswith(_UTF8_BOM):
        return raw[len(_UTF8_BOM) :]
    return raw


def decode_utf8_no_bom(raw: bytes) -> str:
    """Decode UTF-8 *raw* bytes while cleanly removing any leading UTF-8 BOM."""
    return strip_utf8_bom_bytes(raw).decode("utf-8", errors="replace")


def get_type_kind(val: Any) -> str:
    """Return canonical type category for syntax coloring and serialization."""
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, (int, float)):
        return "number"
    if isinstance(val, str):
        return "string"
    if isinstance(val, dict):
        return "object"
    if isinstance(val, list):
        return "array"
    return "other"


def get_type_label(val: Any) -> str:
    """Return friendly type label for structured values."""
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, (int, float)):
        return "number"
    if isinstance(val, str):
        return "string"
    if isinstance(val, dict):
        return f"object ({len(val)})"
    if isinstance(val, list):
        return f"array ({len(val)})"
    return type(val).__name__


def parse_xml_bytes(
    raw: bytes,
    *,
    max_structure_depth: int = 50,
    max_xml_nodes: int = 20_000,
) -> tuple[dict[str, Any], bool]:
    """Parse XML bytes into a nested dict/list structure with depth and node caps.

    Returns ``(parsed_root_dict, was_truncated)``.
    """
    import defusedxml.ElementTree as ET

    clean_raw = strip_utf8_bom_bytes(raw)
    tree = ET.parse(io.BytesIO(clean_raw))
    root = tree.getroot()
    node_budget = [0]
    truncated = [False]

    def elem_to_dict(elem: Any, depth: int = 0) -> Any:
        node_budget[0] += 1
        if depth > max_structure_depth or node_budget[0] > max_xml_nodes:
            truncated[0] = True
            return (elem.text or "").strip()

        node: dict[str, Any] = {}
        if elem.attrib:
            for k, v in elem.attrib.items():
                node[f"@{k}"] = v

        text = (elem.text or "").strip()
        children = list(elem)
        if not children:
            if node:
                if text:
                    node["#text"] = text
                return node
            return text

        child_map: dict[str, list[Any]] = {}
        for child in children:
            if node_budget[0] > max_xml_nodes:
                truncated[0] = True
                break
            child_map.setdefault(child.tag, []).append(elem_to_dict(child, depth + 1))

        for tag, items in child_map.items():
            if len(items) == 1:
                node[tag] = items[0]
            else:
                node[tag] = items

        if text:
            node["#text"] = text
        return node

    return {root.tag: elem_to_dict(root, 0)}, truncated[0]


def parse_data_bytes(
    raw: bytes,
    ext: str,
    *,
    max_structure_depth: int = 50,
    max_xml_nodes: int = 20_000,
    json_loads: Callable[[str], Any] = fast_json.loads,
) -> tuple[Any, str, bool]:
    """Parse structured data bytes for *ext*.

    Returns ``(parsed_data, format_key, parser_truncated)``.
    """
    ext_low = (ext or "").lower()

    if ext_low == ".json":
        return json_loads(decode_utf8_no_bom(raw)), "json", False

    if ext_low in (".jsonl", ".ndjson"):
        text = decode_utf8_no_bom(raw)
        records: list[Any] = []
        for line_no, raw_line in enumerate(text.splitlines(), start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                records.append(json_loads(stripped))
            except Exception as exc:
                raise ValueError(f"Line {line_no}: {exc}") from exc
        return records, "jsonl", False

    if ext_low == ".toml":
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib  # type: ignore[no-redef]
        return tomllib.loads(decode_utf8_no_bom(raw)), "toml", False

    if ext_low in (".yaml", ".yml"):
        import yaml

        text = decode_utf8_no_bom(raw)
        # The libyaml loader builds the same plain types several times faster.
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        docs = list(yaml.load_all(text, Loader=loader))
        if not docs:
            return None, "yaml", False
        if len(docs) == 1:
            return docs[0], "yaml", False
        # Multi-document YAML: preserve each document cleanly under an ordered mapping
        multi = {f"Document {idx + 1}": doc for idx, doc in enumerate(docs)}
        return multi, "yaml", False

    if ext_low == ".plist":
        clean_raw = strip_utf8_bom_bytes(raw)
        return plistlib.loads(clean_raw), "plist", False

    if ext_low == ".xml":
        parsed, xml_trunc = parse_xml_bytes(
            raw,
            max_structure_depth=max_structure_depth,
            max_xml_nodes=max_xml_nodes,
        )
        return parsed, "xml", xml_trunc

    if ext_low in BINARY_DATA_EXTENSIONS:
        return decode_binary_data(raw, ext_low), ext_low[1:], False

    # Fallback: treat as JSON
    return json_loads(decode_utf8_no_bom(raw)), "json", False


def format_raw_source(raw: bytes, ext: str) -> tuple[str, str]:
    """Return ``(pretty_source_text, pygments_language)`` for Raw Source display."""
    ext_low = (ext or "").lower()

    if ext_low == ".json":
        text = decode_utf8_no_bom(raw)
        try:
            return fast_json.reformat(text), "json"
        except Exception:  # invalid JSON; display raw text unformatted
            return text, "json"

    if ext_low in (".jsonl", ".ndjson"):
        text = decode_utf8_no_bom(raw)
        formatted_lines: list[str] = []
        try:
            for raw_line in text.splitlines():
                stripped = raw_line.strip()
                if not stripped:
                    continue
                formatted_lines.append(fast_json.reformat(stripped))
            return "\n".join(formatted_lines), "json"
        except Exception:  # invalid JSONL line; display raw text unformatted
            return text, "json"

    if ext_low in (".yaml", ".yml"):
        text = decode_utf8_no_bom(raw)
        return text, "yaml"

    if ext_low == ".toml":
        return decode_utf8_no_bom(raw), "toml"

    if ext_low == ".plist":
        clean_raw = strip_utf8_bom_bytes(raw)
        try:
            obj = plistlib.loads(clean_raw)
            xml_bytes = plistlib.dumps(obj, fmt=plistlib.FMT_XML)
            return xml_bytes.decode("utf-8", errors="replace"), "xml"
        except Exception:  # malformed plist; fall back to raw decoded text
            return decode_utf8_no_bom(raw), "xml"

    if ext_low == ".xml":
        clean_raw = strip_utf8_bom_bytes(raw)
        try:
            import defusedxml.ElementTree as ET
            import xml.etree.ElementTree as std_et

            root = ET.fromstring(clean_raw)
            if hasattr(std_et, "indent"):
                std_et.indent(root, space="  ")
            return std_et.tostring(root, encoding="unicode"), "xml"
        except Exception:  # malformed XML or missing defusedxml; fall back to raw text
            return decode_utf8_no_bom(raw), "xml"

    if ext_low in BINARY_DATA_EXTENSIONS:
        try:
            return json.dumps(decode_binary_data(raw, ext_low), ensure_ascii=False, indent=2), "json"
        except (ImportError, ValueError) as exc:  # the tree view explains it too
            return str(exc), "text"

    return decode_utf8_no_bom(raw), "json"


def format_jsonpath(segments: tuple[str | int, ...]) -> str:
    """Build a valid RFC 9535 / standard JSONPath expression from *segments*.

    Simple identifier keys use dot notation (``$.server.port``); keys containing
    dots, spaces, quotes, hyphens, or leading digits use bracket notation with
    proper escaping (``$['a.b'][0]``).
    """
    parts = ["$"]
    for seg in segments:
        if isinstance(seg, int):
            parts.append(f"[{seg}]")
        else:
            key = str(seg)
            if _SIMPLE_JSONPATH_KEY_RE.match(key):
                parts.append(f".{key}")
            else:
                escaped = key.replace("\\", "\\\\").replace("'", "\\'")
                parts.append(f"['{escaped}']")
    return "".join(parts)


def format_xpath(segments: tuple[str | int, ...]) -> str:
    """Build a valid XPath 1.0 expression from XML tree path *segments*.

    Consecutive ``(tag, int_index)`` pairs produce 1-based predicates such as
    ``/root/item[2]``. Attributes (``@attr``) and text (``#text``) map to
    ``/@attr`` and ``/text()``.
    """
    if not segments:
        return "/"
    parts: list[str] = []
    i = 0
    n = len(segments)
    while i < n:
        seg = segments[i]
        if isinstance(seg, int):
            # Attach 1-based XPath predicate to previous element if present
            if parts:
                parts[-1] = f"{parts[-1]}[{seg + 1}]"
            else:
                parts.append(f"*[{seg + 1}]")
            i += 1
            continue

        key = str(seg)
        if key == "#text":
            parts.append("text()")
        elif key.startswith("@"):
            parts.append(key)
        else:
            # Strip XML Clark namespace prefix `{uri}local` cleanly into local-name predicate if needed
            if key.startswith("{") and "}" in key:
                local = key.split("}", 1)[1]
                node_expr = f"*[local-name()='{local}']"
            else:
                node_expr = key
            if i + 1 < n and isinstance(segments[i + 1], int):
                idx = int(segments[i + 1]) + 1
                parts.append(f"{node_expr}[{idx}]")
                i += 2
                continue
            parts.append(node_expr)
        i += 1

    return "/" + "/".join(parts)


def serialize_subtree(value: Any, fmt: str = "json") -> str:
    """Serialize a structured subtree *value* for clipboard copy."""
    if fmt == "yaml":
        try:
            import yaml

            return yaml.safe_dump(value, allow_unicode=True, sort_keys=False).rstrip("\n")
        except Exception as exc:  # PyYAML missing or dump failed; fall back to JSON below
            _log.debug("YAML subtree serialization failed, falling back to JSON: %s", exc)
    try:
        return json.dumps(value, indent=2, ensure_ascii=False, default=str)
    except Exception:  # non-serializable value; fall back to plain str()
        return str(value)


def locate_error(error: BaseException) -> tuple[int, int] | None:
    """Line and column (from 1) at which parsing failed, as far as the parser tells."""
    cause = error.__cause__
    line_match = re.match(r"Line (\d+): ", str(error))
    if line_match:  # one record of a JSONL file
        return int(line_match.group(1)), getattr(cause, "colno", 1)
    if isinstance(error, json.JSONDecodeError):
        return error.lineno, error.colno
    mark = getattr(error, "problem_mark", None) or getattr(error, "context_mark", None)
    if mark is not None:  # YAML
        return mark.line + 1, mark.column + 1
    position = getattr(error, "position", None)
    if isinstance(position, tuple) and len(position) == 2:  # XML
        return position[0], position[1] + 1
    line, offset = getattr(error, "lineno", None), getattr(error, "offset", None)
    if line is not None and offset is not None:  # XML property lists
        return int(line), int(offset) + 1
    toml_match = re.search(r"at line (\d+), column (\d+)", str(error))
    return (int(toml_match.group(1)), int(toml_match.group(2))) if toml_match else None


def describe_error(error: BaseException) -> str:
    """What went wrong, in one line."""
    problem, position = getattr(error, "problem", None), locate_error(error)
    if problem and position:  # YAML repeats the place, and a name that stands for the file
        return f"{problem} (line {position[0]}, column {position[1]})"
    return " ".join(str(error).split())


def minify_json(text: str) -> str:
    """JSON, or each line of JSONL, without white space between the tokens."""
    try:
        return json.dumps(fast_json.loads(text), ensure_ascii=False, separators=(",", ":"))
    except ValueError:
        return "\n".join(json.dumps(fast_json.loads(line), ensure_ascii=False, separators=(",", ":"))
                         for line in text.splitlines() if line.strip())
