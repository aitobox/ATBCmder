"""Versioned XML command templates and local multilingual completion matching."""
from __future__ import annotations

import functools
import gettext
import mmap
import re
import struct
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import OrderedDict
from collections.abc import Iterable

# C1-5 fix: use defusedxml to prevent XXE / billion-laughs attacks when
# parsing user-provided template files.
import defusedxml.ElementTree as defused_ET  # type: ignore[import]
from dataclasses import dataclass, field, replace
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from .config import config_directory, ensure_config_directory


MAX_TEMPLATE_BYTES = 5 * 1024 * 1024
USER_TEMPLATE_FILENAME = "semantic-command-templates.xml"


class SemanticTemplateError(ValueError):
    pass


@dataclass(slots=True)
class TemplateDefinition:
    id: str
    canonical: str
    label_source: str
    priority: int = 50
    enabled: bool = True
    attributes: dict[str, str] = field(default_factory=dict)
    aliases: list[tuple[str, str]] = field(default_factory=list)
    alias_sources: list[str] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CompletionCandidate:
    action_id: str
    completion: str
    summary: str
    canonical_text: str
    score: int
    locale: str
    executable: bool = True


@dataclass(frozen=True, slots=True)
class _AliasEntry:
    value: str
    normalized: str
    canonical: str
    definition_id: str
    kind: str
    locale: str
    priority: int
    has_alnum: bool = False
    # True when the alias must match on word boundaries (it contains [a-z0-9]).
    word_bounded: bool = False
    tokens: tuple[str, ...] = ()
    casefold_val: str = ""


@dataclass(frozen=True, slots=True)
class _ExampleEntry:
    action_id: str
    locale: str
    text: str
    summary: str
    canonical: str = ""
    normalized_text: str = ""
    precomputed_canonical: str = ""


def normalize_template_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    normalized = normalized.replace("“", '"').replace("”", '"')
    normalized = normalized.replace("‘", "'").replace("’", "'")
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized.casefold()


def _is_word_char(char: str) -> bool:
    """Match regex ``\\w`` for str patterns: Unicode alphanumerics and underscore."""
    return char.isalnum() or char == "_"


def _contains_word(text: str, word: str) -> bool:
    """Same result as ``re.search(rf"(?<!\\w){re.escape(word)}(?!\\w)", text)``.

    A plain scan avoids keeping one compiled regex per alias per locale in RAM.
    """
    size = len(word)
    start = text.find(word)
    while start >= 0:
        end = start + size
        if (start == 0 or not _is_word_char(text[start - 1])) and (
            end == len(text) or not _is_word_char(text[end])
        ):
            return True
        start = text.find(word, start + 1)
    return False


def _clean_translation(value: str) -> str:
    value = value.replace("&", "").strip()
    return value[:-1].strip() if value.endswith(":") else value


def _ordered_tokens_match(alias: str, text: str) -> bool:
    tokens = [token for token in alias.split() if len(token) > 1]
    if len(tokens) < 2:
        return False
    position = 0
    for token in tokens:
        found = text.find(token, position)
        if found < 0:
            return False
        position = found + len(token)
    return True


_MO_LE_MAGIC = 0x950412DE
_MO_BE_MAGIC = 0xDE120495


def _mo_lookup(path: str, messages: Iterable[str]) -> dict[str, str]:
    """Look up msgids in a GNU .mo file the way ``GNUTranslations.gettext`` does.

    Binary-searches the sorted original-strings table instead of parsing the whole
    catalog. Messages the file has no entry for are left out of the result.
    """
    with open(path, "rb") as fp, mmap.mmap(fp.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        magic = struct.unpack_from("<I", buf)[0]
        if magic == _MO_LE_MAGIC:
            order = "<"
        elif magic == _MO_BE_MAGIC:
            order = ">"
        else:
            raise OSError(0, "Bad magic number", path)
        version, count, originals, translations = struct.unpack_from(order + "4I", buf, 4)
        if version >> 16 not in (0, 1):
            raise OSError(0, f"Bad version number {version >> 16}", path)
        pair = order + "II"

        def original(index: int) -> bytes:
            length, offset = struct.unpack_from(pair, buf, originals + 8 * index)
            return buf[offset:offset + length]

        def translation(index: int) -> bytes:
            length, offset = struct.unpack_from(pair, buf, translations + 8 * index)
            return buf[offset:offset + length]

        def lower_bound(target: bytes) -> int:
            lo, hi = 0, count
            while lo < hi:
                mid = (lo + hi) // 2
                if original(mid) < target:
                    lo = mid + 1
                else:
                    hi = mid
            return lo

        charset = "ascii"
        plural_expr = ""
        if count and original(0) == b"":
            for raw_line in translation(0).split(b"\n"):
                line = raw_line.decode().strip()
                if line.startswith("#-#-#-#-#") and line.endswith("#-#-#-#-#"):
                    continue
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                key = key.strip().lower()
                if key == "content-type":
                    charset = value.strip().split("charset=")[1]
                elif key == "plural-forms":
                    plural_expr = value.strip().split(";")[1].split("plural=")[1]

        found: dict[str, str] = {}
        for message in messages:
            try:
                target = message.encode(charset)
            except UnicodeEncodeError:
                continue
            index = lower_bound(target)
            if index < count and original(index) == target:
                found[message] = translation(index).decode(charset)
                continue

            # Like stdlib, a plain msgid also matches the singular of a plural
            # entry (key b"msgid\0msgid_plural"); the last such entry wins.
            prefix = target + b"\x00"
            index = lower_bound(prefix)
            forms: list[bytes] | None = None
            while index < count and original(index).startswith(prefix):
                forms = translation(index).split(b"\x00")
                index += 1
            if forms is None:
                continue
            form = gettext.c2py(plural_expr)(1) if plural_expr else 0
            if form < len(forms):
                found[message] = forms[form].decode(charset)
        return found


class _MoTranslation:
    """``gettext()`` over a fallback chain of .mo files, caching resolved strings only.

    Matches ``gettext.translation(..., fallback=True).gettext`` without parsing
    whole catalogs or filling the process-wide ``gettext._translations`` cache.
    """

    def __init__(self, mo_paths: list[str]) -> None:
        self._mo_paths = mo_paths
        self._resolved: dict[str, str] = {}

    def preload(self, messages: Iterable[str]) -> None:
        """Resolve many msgids with one read of each .mo file."""
        pending = {message for message in messages if message not in self._resolved}
        for path in self._mo_paths:
            if not pending:
                break
            found = _mo_lookup(path, pending)
            self._resolved.update(found)
            pending.difference_update(found)
        self._resolved.update((message, message) for message in pending)

    def gettext(self, message: str) -> str:
        if message not in self._resolved:
            self.preload((message,))
        return self._resolved[message]


class SemanticTemplateCatalog(QObject):
    reloaded = Signal()
    load_error = Signal(str)

    _SECTION_MAP = {
        "Actions": ("Action", "action"),
        "Targets": ("Target", "target"),
        "Conditions": ("Condition", "condition"),
        "Scopes": ("Scope", "scope"),
        "SortFields": ("Field", "sort_field"),
        "Directions": ("Direction", "direction"),
        "GroupFields": ("Field", "group_field"),
        "Statistics": ("Statistic", "statistic"),
    }

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        resource_path: Path | None = None,
        user_path: Path | None = None,
        watch: bool = True,
        defer_load: bool = False,
    ) -> None:
        super().__init__(parent)
        self.resource_path = resource_path or (
            Path(__file__).parent.parent / "resources" / "semantic-command-templates.xml"
        )
        self.user_path = user_path or (config_directory() / USER_TEMPLATE_FILENAME)
        self.definitions: dict[str, TemplateDefinition] = {}
        self.kinds: dict[str, str] = {}
        self.locales: tuple[str, ...] = ("en",)
        self.examples: tuple[_ExampleEntry, ...] = ()
        self._aliases: tuple[_AliasEntry, ...] = ()
        self._action_aliases: tuple[_AliasEntry, ...] = ()
        self._canonical_examples_by_normalized: dict[str, _ExampleEntry] = {}
        self._summary_aliases_by_kind: dict[str, list[tuple[str, str]]] = {}
        # LRU cache for text → canonical mapping. Capped at 500 so long sessions
        # typing thousands of unique phrases don't accumulate unbounded strings.
        self._canonical_cache: OrderedDict[str, str] = OrderedDict()
        self._canonical_cache_max = 500
        self._translations: dict[str, _MoTranslation] = {}
        self.last_error = ""
        # With defer_load, the catalog (.mo lookups for every locale and ~3k
        # regexes) is built on first use instead of during window startup.
        self._loaded = False

        self._watcher = QFileSystemWatcher(self)
        self._reload_timer = QTimer(self)
        self._reload_timer.setSingleShot(True)
        self._reload_timer.setInterval(300)
        self._reload_timer.timeout.connect(self.reload)
        self._watcher.fileChanged.connect(lambda _path: self._reload_timer.start())

        if user_path is not None or "pytest" not in sys.modules:
            self._ensure_user_template()
        if not defer_load:
            self.reload()
        if watch:
            self._ensure_watch_path()

    def _ensure_user_template(self) -> None:
        if self.user_path.exists():
            return
        ensure_config_directory()
        self.user_path.parent.mkdir(parents=True, exist_ok=True)
        root = ET.Element(
            "SemanticCommandTemplates",
            {"SchemaVersion": "1", "BaseVersion": "1.0"},
        )
        ET.SubElement(root, "DisabledCommands")
        ET.SubElement(root, "CommandOverrides")
        ET.SubElement(root, "LocaleOverrides")
        ET.SubElement(root, "CustomCommands")
        ET.ElementTree(root).write(self.user_path, encoding="utf-8", xml_declaration=True)

    def _ensure_watch_path(self) -> None:
        try:
            if self.user_path.exists() and str(self.user_path) not in self._watcher.files():
                self._watcher.addPath(str(self.user_path))
        except OSError:
            pass

    def _apply_loaded_state(
        self,
        definitions: dict[str, TemplateDefinition],
        kinds: dict[str, str],
        locales: list[str],
        aliases: list[_AliasEntry],
        examples: list[_ExampleEntry],
    ) -> None:
        self.definitions = definitions
        self.kinds = kinds
        self.locales = tuple(locales)
        self.examples = tuple(examples)
        self._aliases = tuple(aliases)
        self._action_aliases = tuple(
            entry for entry in aliases if entry.kind in ("action", "custom")
        )
        self._canonical_cache = OrderedDict()

        canonical_examples: dict[str, _ExampleEntry] = {}
        for ex in examples:
            if ex.canonical:
                canonical_examples.setdefault(ex.normalized_text or normalize_template_text(ex.text), ex)
        self._canonical_examples_by_normalized = canonical_examples

        summary_aliases: dict[str, list[tuple[str, str]]] = {}
        for kind in ("target", "condition", "scope", "sort_field", "direction", "group_field", "statistic"):
            seen: set[str] = set()
            kind_list: list[tuple[str, str]] = []
            for entry in aliases:
                if entry.kind == kind:
                    cf = entry.canonical.casefold()
                    if cf not in seen:
                        seen.add(cf)
                        kind_list.append((cf, entry.definition_id))
            summary_aliases[kind] = kind_list
        self._summary_aliases_by_kind = summary_aliases

    def ensure_loaded(self) -> None:
        """Load the catalog now if it was constructed with ``defer_load``."""
        if not self._loaded:
            self.reload()

    def reload(self) -> bool:
        self._loaded = True
        return self._reload()

    def _reload(self) -> bool:
        try:
            definitions, kinds, locales, examples = self._load_base()
        except (OSError, ValueError, ET.ParseError, SemanticTemplateError) as exc:
            self.last_error = str(exc)
            self.load_error.emit(self.last_error)
            self._write_error_log(self.last_error)
            self._ensure_watch_path()
            return False

        try:
            if self.user_path.exists():
                self._merge_user(definitions, kinds, self._read_xml(self.user_path))
        except (OSError, ValueError, ET.ParseError, SemanticTemplateError) as exc:
            self.last_error = f"Failed to load user templates: {exc}"
            self.load_error.emit(self.last_error)
            self._write_error_log(self.last_error)
            self._ensure_watch_path()
            if not self.definitions:
                aliases = self._build_alias_index(definitions, kinds, locales)
                examples_tuple = self._expand_examples(definitions, kinds, examples, locales)
                self._apply_loaded_state(definitions, kinds, locales, aliases, examples_tuple)
            return False

        aliases = self._build_alias_index(definitions, kinds, locales)
        examples = self._expand_examples(definitions, kinds, examples, locales)
        self._apply_loaded_state(definitions, kinds, locales, aliases, examples)
        self.last_error = ""
        self._ensure_watch_path()
        self.reloaded.emit()
        return True

    def _load_base(
        self,
    ) -> tuple[
        dict[str, TemplateDefinition],
        dict[str, str],
        list[str],
        list[_ExampleEntry],
    ]:
        root = self._read_xml(self.resource_path)
        if root.tag != "SemanticCommandCatalog":
            raise SemanticTemplateError("Invalid built-in semantic command catalog")
        locales = [node.get("Code", "") for node in root.findall("./Locales/Locale")]
        locales = [code for code in locales if code]
        if "en" not in locales:
            locales.insert(0, "en")

        definitions: dict[str, TemplateDefinition] = {}
        kinds: dict[str, str] = {}
        for section, (tag, kind) in self._SECTION_MAP.items():
            for node in root.findall(f"./{section}/{tag}"):
                definition = self._parse_definition(node)
                if kind in {"sort_field", "direction", "group_field"}:
                    definition.id = f"{kind}.{definition.id}"
                if definition.id in definitions:
                    raise SemanticTemplateError(f"Duplicate semantic template ID: {definition.id}")
                definitions[definition.id] = definition
                kinds[definition.id] = kind

        examples = [
            _ExampleEntry(
                action_id=node.get("Action", ""),
                locale=node.get("Locale", "en"),
                text=node.get("Text", ""),
                summary=node.get("Summary", ""),
                canonical=node.get("Canonical", ""),
            )
            for node in root.findall("./Examples/Example")
            if node.get("Action") and node.get("Text")
        ]
        return definitions, kinds, locales, examples

    def _read_xml(self, path: Path) -> ET.Element:
        size = path.stat().st_size
        if size > MAX_TEMPLATE_BYTES:
            raise SemanticTemplateError(f"Semantic template XML exceeds {MAX_TEMPLATE_BYTES} bytes")
        content = path.read_bytes()
        # Defence-in-depth text scan (catches obvious cases even without defusedxml)
        if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
            raise SemanticTemplateError("DOCTYPE and XML entities are not allowed")
        # defusedxml.fromstring raises DefusedXmlException for any entity attack.
        return defused_ET.fromstring(content)

    def _parse_definition(self, node: ET.Element) -> TemplateDefinition:
        definition_id = node.get("Id", "").strip()
        canonical = node.get("Canonical", "").strip()
        if not definition_id or not canonical:
            raise SemanticTemplateError("Template definitions require Id and Canonical")
        definition = TemplateDefinition(
            id=definition_id,
            canonical=canonical,
            label_source=node.get("LabelSource", canonical),
            priority=int(node.get("Priority", "50")),
            enabled=node.get("Enabled", "true").lower() != "false",
            attributes={key: value for key, value in node.attrib.items()},
        )
        for alias in node.findall("Alias"):
            value = (alias.text or "").strip()
            if value:
                definition.aliases.append((alias.get("Locale", "*"), value))
        for source in node.findall("AliasSource"):
            value = (source.text or "").strip()
            if value:
                definition.alias_sources.append(value)
        for label in node.findall("Label"):
            value = (label.text or "").strip()
            locale = label.get("Locale", "")
            if value and locale:
                definition.labels[locale] = value
        return definition

    def _merge_user(
        self,
        definitions: dict[str, TemplateDefinition],
        kinds: dict[str, str],
        root: ET.Element,
    ) -> None:
        if root.tag not in ("SemanticCommandTemplates", "SemanticCommandCatalog"):
            raise SemanticTemplateError("Invalid user semantic template root element")
        for node in root.findall("./DisabledCommands/Command"):
            definition = definitions.get(node.get("Id", ""))
            if definition:
                definition.enabled = False

        for node in root.findall("./CommandOverrides/Command"):
            definition = definitions.get(node.get("Id", ""))
            if not definition:
                continue
            if "Enabled" in node.attrib:
                definition.enabled = node.get("Enabled", "true").lower() != "false"
            if "Priority" in node.attrib:
                definition.priority = int(node.get("Priority", str(definition.priority)))
            for label in node.findall("Label"):
                locale = label.get("Locale", "")
                value = (label.text or "").strip()
                if locale and value:
                    definition.labels[locale] = value

        for locale_node in root.findall("./LocaleOverrides/Locale"):
            locale = locale_node.get("Code", "*")
            for alias_set in locale_node.findall("./Aliases/AliasSet"):
                raw_id = alias_set.get("Id", "")
                definition_id = raw_id.removeprefix("action.")
                definition = definitions.get(definition_id)
                if not definition:
                    continue
                for alias in alias_set.findall("Alias"):
                    value = (alias.text or "").strip()
                    if value:
                        definition.aliases.append((locale, value))

        custom = root.find("./CustomCommands")
        if custom is not None:
            for node in custom.findall("Command"):
                definition = self._parse_definition(node)
                if definition.id in definitions:
                    continue
                action = node.get("Action", "")
                if action not in {
                    "filter.show", "filter.exclude", "filter.clear",
                    "selection.replace", "selection.add", "selection.remove",
                    "selection.invert", "selection.all_visible", "selection.clear",
                    "sort.apply", "sort.reset", "group.apply", "group.clear",
                    "stats.calculate",
                }:
                    continue
                definitions[definition.id] = definition
                kinds[definition.id] = "custom"

    def _translation(self, locale: str) -> _MoTranslation:
        cached = self._translations.get(locale)
        if cached is not None:
            return cached
        locale_dir = Path(__file__).parent.parent / "locale"
        # all=True gives the same fallback chain as gettext.translation(), e.g.
        # pt_BR -> pt_BR then pt.
        mo_paths = gettext.find("atbcmder", str(locale_dir), [locale], all=True)
        translation = _MoTranslation(mo_paths)
        self._translations[locale] = translation
        return translation

    def _build_alias_index(
        self,
        definitions: dict[str, TemplateDefinition],
        kinds: dict[str, str],
        locales: list[str],
    ) -> list[_AliasEntry]:
        entries: dict[tuple[str, str, str], _AliasEntry] = {}
        msgids = {
            msgid
            for definition in definitions.values()
            if definition.enabled
            for msgid in (definition.label_source, *definition.alias_sources)
        }
        for locale in locales:
            self._translation(locale).preload(msgids)
        for definition_id, definition in definitions.items():
            if not definition.enabled:
                continue
            kind = kinds[definition_id]
            canonical = definition.canonical
            if kind == "custom":
                action = definitions.get(definition.attributes.get("Action", ""))
                if action is None:
                    continue
                canonical = action.canonical
            values: list[tuple[str, str]] = [("en", definition.canonical)]
            values.extend(definition.aliases)
            for locale in locales:
                translated = _clean_translation(
                    self._translation(locale).gettext(definition.label_source)
                )
                if translated and translated != definition.label_source:
                    values.append((locale, translated))
                for source in definition.alias_sources:
                    translated_alias = _clean_translation(
                        self._translation(locale).gettext(source)
                    )
                    if translated_alias:
                        values.append((locale, translated_alias))
            for locale, value in values:
                normalized = normalize_template_text(value)
                if not normalized or len(normalized) > 160:
                    continue
                has_alnum = bool(re.search(r"[a-z0-9]", normalized))
                split_tokens = [t for t in normalized.split() if len(t) > 1]
                tokens = tuple(split_tokens) if len(split_tokens) >= 2 else ()
                casefold_val = value.casefold()
                entry = _AliasEntry(
                    value=value,
                    normalized=normalized,
                    canonical=canonical,
                    definition_id=definition_id,
                    kind=kind,
                    locale=locale,
                    priority=definition.priority,
                    has_alnum=has_alnum,
                    word_bounded=has_alnum,
                    tokens=tokens,
                    casefold_val=casefold_val,
                )
                entries[(definition_id, locale, normalized)] = entry
        return sorted(
            entries.values(),
            key=lambda entry: (len(entry.normalized), entry.priority),
            reverse=True,
        )

    def _expand_examples(
        self,
        definitions: dict[str, TemplateDefinition],
        kinds: dict[str, str],
        examples: list[_ExampleEntry],
        locales: list[str],
    ) -> list[_ExampleEntry]:
        expanded = [
            _ExampleEntry(
                action_id=ex.action_id,
                locale=ex.locale,
                text=ex.text,
                summary=ex.summary,
                canonical=ex.canonical,
                normalized_text=normalize_template_text(ex.text),
            )
            for ex in examples
        ]
        explicit = {(example.action_id, example.locale) for example in examples}
        for definition_id, definition in definitions.items():
            if not definition.enabled or kinds.get(definition_id) != "action":
                continue
            for locale in locales:
                if (definition_id, locale) in explicit:
                    continue
                label = self.label_for(definition, locale)
                expanded.append(
                    _ExampleEntry(
                        definition_id,
                        locale,
                        label,
                        label,
                        normalized_text=normalize_template_text(label),
                    )
                )
        return expanded

    def label_for(self, definition: TemplateDefinition, locale: str) -> str:
        self.ensure_loaded()
        if locale in definition.labels:
            return definition.labels[locale]
        translated = _clean_translation(
            self._translation(locale).gettext(definition.label_source)
        )
        return translated or definition.canonical

    def canonicalize(self, text: str) -> str:
        self.ensure_loaded()
        cache = self._canonical_cache
        if text in cache:
            cache.move_to_end(text)  # LRU: promote hit to tail
            return cache[text]

        prefix = ""
        value = text.strip()
        if value.startswith("//"):
            prefix, value = "//", value[2:].lstrip()
        elif value.startswith("/"):
            prefix, value = "/", value[1:].lstrip()
        elif value.startswith("?"):
            prefix, value = "?", value[1:].lstrip()

        example = self._example_for_text(value)
        if example is not None:
            res = prefix + example.canonical
            cache[text] = res
            cache.move_to_end(text)
            if len(cache) > self._canonical_cache_max:
                cache.popitem(last=False)
            return res

        placeholders: list[str] = []

        def protect_placeholder(match: re.Match[str]) -> str:
            placeholders.append(match.group(0))
            return f"\x00{len(placeholders) - 1}\x00"

        result = re.sub(r"<[^<>]+>", protect_placeholder, value)
        result_cf = result.casefold()

        for entry in self._aliases:
            if entry.casefold_val not in result_cf:
                continue
            result, count = self._compile_alias_pattern(entry.value).subn(
                lambda _match, canonical=entry.canonical: f" {canonical} ",
                result,
                count=1,
            )
            if count:
                result_cf = result.casefold()
                if entry.kind in ("action", "custom"):
                    break

        for entry in self._aliases:
            if entry.kind in ("action", "custom"):
                continue
            if entry.casefold_val not in result_cf:
                continue
            result, count = self._compile_alias_pattern(entry.value).subn(
                lambda _match, canonical=entry.canonical: f" {canonical} ",
                result,
            )
            if count:
                result_cf = result.casefold()

        result = re.sub(r"\s+", " ", result).strip()
        for index, placeholder in enumerate(placeholders):
            result = result.replace(f"\x00{index}\x00", placeholder)
        res = prefix + result
        cache[text] = res
        cache.move_to_end(text)
        if len(cache) > self._canonical_cache_max:
            cache.popitem(last=False)
        return res

    def _example_for_text(self, text: str) -> _ExampleEntry | None:
        normalized = normalize_template_text(text)
        if not normalized:
            return None
        return self._canonical_examples_by_normalized.get(normalized)

    @staticmethod
    @functools.cache
    def _compile_alias_pattern(value: str) -> re.Pattern[str]:
        # Compiled on first use: the casefold prefilter skips most aliases, so
        # compiling all ~3k up front only stalled the GUI thread at load time.
        pattern = re.escape(value)
        if re.search(r"[A-Za-z0-9]", value):
            pattern = rf"(?<!\w){pattern}(?!\w)"
        return re.compile(pattern, re.IGNORECASE)

    def action_for_text(self, text: str, *, allow_partial: bool = False) -> str | None:
        self.ensure_loaded()
        normalized = normalize_template_text(text.lstrip("/? "))
        example = self._example_for_text(normalized)
        if example is not None:
            definition = self.definitions.get(example.action_id)
            if definition is not None and definition.enabled:
                return example.action_id
        matches = [
            entry for entry in self._action_aliases
            if self._entry_alias_matches(entry, normalized, allow_partial=allow_partial)
        ]
        if not matches:
            return None
        matches.sort(
            key=lambda entry: (
                entry.normalized in normalized,
                len(entry.normalized),
                entry.priority,
            ),
            reverse=True,
        )
        definition = self.definitions[matches[0].definition_id]
        return definition.attributes.get("Action", definition.id)

    @staticmethod
    def _entry_alias_matches(entry: _AliasEntry, text: str, *, allow_partial: bool = False) -> bool:
        alias = entry.normalized
        if not alias or not text:
            return False
        if alias in text:
            if not entry.word_bounded or _contains_word(text, alias):
                return True

        if entry.tokens:
            position = 0
            tokens_match = True
            for token in entry.tokens:
                found = text.find(token, position)
                if found < 0:
                    tokens_match = False
                    break
                position = found + len(token)
            if tokens_match:
                return True

        if allow_partial and alias.startswith(text):
            return True

        return False

    @staticmethod
    def _alias_matches(alias: str, text: str, *, allow_partial: bool = False) -> bool:
        if not alias or not text:
            return False
        if re.search(r"[a-z0-9]", alias):
            contained = bool(re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text))
        else:
            contained = alias in text
        return contained or _ordered_tokens_match(alias, text) or (
            allow_partial and alias.startswith(text)
        )

    def looks_like_command(self, text: str) -> bool:
        return self.action_for_text(text) is not None

    def help_entries(self, locale: str) -> list[tuple[str, str]]:
        self.ensure_loaded()
        examples = [
            example for example in self.examples
            if example.locale == locale
            and example.action_id != "help.show"
            and (defn := self.definitions.get(example.action_id)) is not None
            and defn.enabled
        ]
        if not examples and locale != "en":
            examples = [
                example for example in self.examples
                if example.locale == "en"
                and example.action_id != "help.show"
                and (defn := self.definitions.get(example.action_id)) is not None
                and defn.enabled
            ]
        return [
            (
                example.text if example.text.startswith("/") else f"/{example.text}",
                example.summary or self._summary_for(
                    example.action_id, example.canonical or example.text, locale
                ),
            )
            for example in examples
        ]

    def complete(self, text: str, locale: str = "en", limit: int = 8) -> list[CompletionCandidate]:
        self.ensure_loaded()
        raw = text.strip()
        semantic_prefix = "//" if raw.startswith("//") else "/" if raw.startswith("/") else ""
        query = raw[len(semantic_prefix):].lstrip() if semantic_prefix else raw
        normalized = normalize_template_text(query)
        action_id = self.action_for_text(query, allow_partial=True)
        canonical_text = self.canonicalize(raw)
        candidates: list[CompletionCandidate] = []

        if action_id and query:
            definition = self.definitions.get(action_id)
            if definition and definition.enabled:
                completion = "/help" if action_id == "help.show" else raw
                candidates.append(CompletionCandidate(
                    action_id=action_id,
                    completion=completion,
                    summary=self._summary_for(action_id, canonical_text, locale),
                    canonical_text=canonical_text,
                    score=250 + definition.priority,
                    locale=locale,
                    executable=self._has_required_values(canonical_text),
                ))

        locale_order = (locale, "en") if locale != "en" else ("en",)
        
        localized_actions = {
            example.action_id for example in self.examples
            if example.locale == locale and locale != "en"
        }

        for example in self.examples:
            if example.locale not in locale_order:
                continue
            if example.locale == "en" and locale != "en" and example.action_id in localized_actions:
                continue
            definition = self.definitions.get(example.action_id)
            if definition is None or not definition.enabled:
                continue
            score = self._example_score(
                normalized,
                example.normalized_text or normalize_template_text(example.text),
            )
            if score <= 0:
                continue
            completion = semantic_prefix + example.text if semantic_prefix else example.text
            candidates.append(CompletionCandidate(
                action_id=example.action_id,
                completion=completion,
                summary=example.summary or self._summary_for(
                    example.action_id, example.canonical or example.text, locale
                ),
                canonical_text="",  # filled in below for the survivors only
                score=score + definition.priority,
                locale=example.locale,
                executable="<" not in example.text,
            ))

        deduplicated: dict[tuple[str, str], CompletionCandidate] = {}
        for candidate in candidates:
            key = (candidate.action_id, normalize_template_text(candidate.completion))
            previous = deduplicated.get(key)
            if previous is None or candidate.score > previous.score:
                deduplicated[key] = candidate
        ranked = sorted(
            deduplicated.values(),
            key=lambda candidate: (candidate.score, candidate.action_id),
            reverse=True,
        )[:limit]
        # canonicalize() runs every alias regex: only pay it for returned rows.
        return [
            replace(candidate, canonical_text=self.canonicalize(candidate.completion))
            for candidate in ranked
        ]

    @staticmethod
    def _example_score(query: str, example: str) -> int:
        if not query:
            return 80
        if example.startswith(query):
            return 150 + min(len(query), 60)
        query_tokens = query.split()
        if query_tokens and all(token in example for token in query_tokens):
            return 100 + len(query_tokens) * 5
        if query in example or example in query:
            return 90
        return 0

    def _summary_for(self, action_id: str, canonical_text: str, locale: str) -> str:
        definition = self.definitions.get(action_id)
        if definition is None:
            return ""
        parts = [self.label_for(definition, locale)]
        normalized = normalize_template_text(canonical_text)
        for _kind, kind_entries in self._summary_aliases_by_kind.items():
            match_def_id = next(
                (def_id for cf, def_id in kind_entries if cf in normalized),
                None,
            )
            if match_def_id:
                child = self.definitions.get(match_def_id)
                if child:
                    parts.append(self.label_for(child, locale))
        return " · ".join(dict.fromkeys(parts))

    @staticmethod
    def _has_required_values(canonical_text: str) -> bool:
        if re.search(r"<[^>]+>", canonical_text):
            return False
        missing_value = re.search(
            r"(?:larger than|at least|smaller than|at most)(?!\s*\d)|"
            r"(?:name (?:contains|equals|starts with|ends with|matches)|"
            r"extension (?:is|in|is not)|content (?:contains|phrase)|"
            r"owner (?:is|is not)|first|last)\s*$",
            canonical_text,
            re.IGNORECASE,
        )
        return missing_value is None

    def _write_error_log(self, message: str) -> None:
        if "pytest" in sys.modules:
            return
        try:
            self.user_path.with_suffix(self.user_path.suffix + ".error.log").write_text(
                message + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass
