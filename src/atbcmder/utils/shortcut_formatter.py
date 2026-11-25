"""
Cross-platform shortcut formatting utilities.
Provides dual representation for Windows/Linux (Ctrl, Alt) and macOS (Option ⌥, Control ⌃, Command ⌘)
in tooltips, menus, and UI components.
"""

from __future__ import annotations

import re

# Key symbols on macOS
KEY_SYMBOL_MAP: dict[str, str] = {
    "Down": "↓",
    "Up": "↑",
    "Left": "←",
    "Right": "→",
    "Enter": "↩",
    "Return": "↩",
    "Backspace": "⌫",
    "Tab": "⇥",
    "Esc": "⎋",
    "Escape": "⎋",
}

# Modifiers mapping
MODIFIER_SYMBOLS: dict[str, str] = {
    "Ctrl": "⌘",
    "Control": "⌘",
    "Cmd": "⌘",
    "Command": "⌘",
    "Alt": "⌥",
    "Option": "⌥",
    "Shift": "⇧",
    "Meta": "⌃",
}

MODIFIER_NAMES_MAC: dict[str, str] = {
    "Ctrl": "Command",
    "Control": "Command",
    "Cmd": "Command",
    "Command": "Command",
    "Alt": "Option",
    "Option": "Option",
    "Shift": "Shift",
    "Meta": "Control",
}

MODIFIER_NAMES_WIN: dict[str, str] = {
    "Ctrl": "Ctrl",
    "Control": "Ctrl",
    "Cmd": "Ctrl",
    "Command": "Ctrl",
    "Alt": "Alt",
    "Option": "Alt",
    "Shift": "Shift",
    "Meta": "Ctrl",
}

# Regex to check if text contains shortcut modifier
SHORTCUT_MODIFIERS_RE = re.compile(r"\b(Ctrl|Control|Alt|Option|Command|Cmd|Meta|Shift)\b", re.IGNORECASE)
ALREADY_DUAL_RE = re.compile(r"[⌘⌥⌃⇧]")


def _parse_shortcut_chord(chord: str) -> tuple[str, str, str] | None:
    """Parse a single shortcut chord like 'Ctrl+Alt+Right' or 'Alt+Down'.

    Returns (win_str, mac_symbol_str, mac_name_str) or None if not a recognized shortcut.
    """
    raw_chord = chord.strip()
    if not raw_chord or not SHORTCUT_MODIFIERS_RE.search(raw_chord):
        return None

    # Handle special case: "Ctrl + Wheel"
    if "wheel" in raw_chord.lower():
        parts = [p.strip() for p in raw_chord.split("+")]
        win_mods = []
        mac_syms = []
        mac_names = []
        for p in parts:
            if p.lower() == "wheel":
                continue
            if p in MODIFIER_SYMBOLS:
                win_mods.append(MODIFIER_NAMES_WIN[p])
                mac_syms.append(MODIFIER_SYMBOLS[p])
                mac_names.append(MODIFIER_NAMES_MAC[p])
        win_str = " + ".join(win_mods + ["Wheel"])
        mac_sym_str = "".join(mac_syms)
        mac_name_str = " + ".join(mac_names + ["Wheel"])
        return (win_str, mac_sym_str, mac_name_str)

    # Standard chord separated by '+'
    # Notice: the last part might be '+' itself, e.g. 'Ctrl++' or 'Ctrl+=' or 'Ctrl+\\'
    if raw_chord.endswith("++"):
        # e.g. Ctrl++
        base = raw_chord[:-2]
        key = "+"
        parts = base.split("+")
    else:
        parts = raw_chord.split("+")
        key = parts[-1]
        parts = parts[:-1]

    if not parts:
        return None

    win_mods: list[str] = []
    mac_mods_sym: list[str] = []
    mac_mods_name: list[str] = []

    for mod in parts:
        mod_clean = mod.strip()
        mod_title = mod_clean.capitalize()
        if mod_title in MODIFIER_SYMBOLS:
            win_mods.append(MODIFIER_NAMES_WIN.get(mod_title, mod_title))
            mac_mods_sym.append(MODIFIER_SYMBOLS[mod_title])
            mac_mods_name.append(MODIFIER_NAMES_MAC.get(mod_title, mod_title))
        else:
            win_mods.append(mod_clean)
            mac_mods_name.append(mod_clean)

    if not mac_mods_sym:
        return None

    key_clean = key.strip()
    key_symbol = KEY_SYMBOL_MAP.get(key_clean, key_clean)

    # Standard ordering for macOS: Control(⌃) -> Option(⌥) -> Shift(⇧) -> Command(⌘)
    ORDER_SYM = {"⌃": 0, "⌥": 1, "⇧": 2, "⌘": 3}
    ORDER_NAME = {"Control": 0, "Option": 1, "Shift": 2, "Cmd": 3, "Command": 3}

    sorted_syms = sorted(mac_mods_sym, key=lambda s: ORDER_SYM.get(s, 9))

    win_str = "+".join(win_mods + [key_clean])
    mac_symbol_str = "".join(sorted_syms) + key_symbol

    # Simplify Option+Command to Option+Cmd in multi-modifiers if length is long
    if len(mac_mods_name) > 1 and "Command" in mac_mods_name:
        mac_name_parts = ["Cmd" if m == "Command" else m for m in mac_mods_name]
    else:
        mac_name_parts = mac_mods_name

    sorted_names = sorted(mac_name_parts, key=lambda n: ORDER_NAME.get(n, 9))
    mac_name_str = "+".join(sorted_names + [key_clean])

    return (win_str, mac_symbol_str, mac_name_str)


def format_dual_shortcut(shortcut: str) -> str:
    """Format a shortcut sequence into dual Windows/Linux and macOS format.

    Examples:
        'Ctrl+D' -> 'Ctrl+D / ⌘D (Command+D)'
        'Alt+Down' -> 'Alt+Down / ⌥↓ (Option+Down)'
        'Ctrl+\\' -> 'Ctrl+\\ / ⌘\\ (Command+\\)'
        'Ctrl+Alt+Right' -> 'Ctrl+Alt+Right / ⌥⌘→ (Option+Cmd+Right)'
    """
    if not shortcut or ALREADY_DUAL_RE.search(shortcut):
        return shortcut

    # Check for "Ctrl + Wheel"
    if "wheel" in shortcut.lower() and SHORTCUT_MODIFIERS_RE.search(shortcut):
        parsed = _parse_shortcut_chord(shortcut)
        if parsed:
            win_str, mac_sym, mac_name = parsed
            return f"{win_str} / {mac_sym} ({mac_name})"

    # Handle multi-chord or compound
    parsed = _parse_shortcut_chord(shortcut)
    if parsed:
        win_str, mac_sym, mac_name = parsed
        return f"{win_str} / {mac_sym} ({mac_name})"

    return shortcut


def _format_inline_shortcut(token: str) -> str:
    """Format an inline shortcut inside parentheses or after a label."""
    if not token or ALREADY_DUAL_RE.search(token):
        return token

    # Check if there is extra contextual text, e.g. "Ctrl+S when left focused"
    match = re.match(r"^([A-Za-z0-9+]+)(\s+.*)$", token)
    if match:
        chord, extra = match.groups()
        parsed = _parse_shortcut_chord(chord)
        if parsed:
            win_str, mac_sym, mac_name = parsed
            return f"{win_str} / {mac_sym} ({mac_name}){extra}"

    parsed = _parse_shortcut_chord(token)
    if parsed:
        win_str, mac_sym, mac_name = parsed
        return f"{win_str} / {mac_sym} ({mac_name})"

    return token


def enhance_tooltip_with_dual_shortcuts(text: str) -> str:
    """Enhance any tooltip string by expanding shortcut descriptions into dual-platform format.

    Supports:
        - Multiline labels: 'Shortcut: Ctrl+D' or '快捷键: Alt+Down'
        - Parenthesized shortcuts: 'Search (Ctrl+F)' or 'Word Wrap (Alt+W)'
        - Multiple shortcuts: 'Previous difference (Ctrl+Up / Alt+Up)'
        - Extra text inside parentheses: '(Ctrl+S when left focused)'
    """
    if not text or ALREADY_DUAL_RE.search(text):
        return text

    # 1. Expand 'Shortcut: <value>', 'Back: <value>', or any 'Label: <shortcut>' lines
    def _format_value(val: str) -> str:
        parts = [p.strip() for p in val.split("/")]
        formatted = [format_dual_shortcut(p) for p in parts]
        return " | ".join(formatted)

    def _replace_prefix_line(m: re.Match) -> str:
        line = m.group(0)
        # Check if line contains inline multiple sub-labels, e.g. 'Back: Alt+Left | Forward: Alt+Right'
        if " | " in line and ":" in line:
            parts = line.split(" | ")
            formatted_parts = []
            for part in parts:
                if ":" in part:
                    p_prefix, p_val = part.split(":", 1)
                    if SHORTCUT_MODIFIERS_RE.search(p_val) and not ALREADY_DUAL_RE.search(p_val):
                        formatted_parts.append(f"{p_prefix.strip()}: {_format_value(p_val.strip())}")
                    else:
                        formatted_parts.append(part)
                else:
                    formatted_parts.append(part)
            return " | ".join(formatted_parts)

        prefix = m.group(1)
        value = m.group(2).strip()
        # If value has modifiers and not already dual-formatted, format it
        if SHORTCUT_MODIFIERS_RE.search(value) and not ALREADY_DUAL_RE.search(value):
            return f"{prefix}{_format_value(value)}"
        return line

    line_pattern = re.compile(r"^([^:\n]+:\s*)([^\n]+)$", re.MULTILINE)
    text = line_pattern.sub(_replace_prefix_line, text)

    # 2. Expand parenthesized shortcuts: '(Ctrl+F)' or '(Ctrl+Up / Alt+Up)'
    SYMBOL_PREV_RE = re.compile(r"[⌘⌥⌃][^\s()]*$")

    def _replace_parentheses(m: re.Match) -> str:
        # If this parenthesis directly follows a Mac symbol (e.g. '⌘D (Command+D)'), do not process
        prefix_before = text[:m.start()].rstrip()
        if SYMBOL_PREV_RE.search(prefix_before):
            return m.group(0)

        inner = m.group(1).strip()
        # Only process if it contains a shortcut modifier and not already formatted
        if not SHORTCUT_MODIFIERS_RE.search(inner) or ALREADY_DUAL_RE.search(inner):
            return m.group(0)

        # Check if inner has multiple alternatives separated by '/'
        if "/" in inner:
            subparts = [p.strip() for p in inner.split("/")]
            formatted_subs = []
            for sp in subparts:
                if SHORTCUT_MODIFIERS_RE.search(sp):
                    formatted_subs.append(_format_inline_shortcut(sp))
                else:
                    formatted_subs.append(sp)
            return f"({' | '.join(formatted_subs)})"

        # Check for "Ctrl + Wheel"
        if "wheel" in inner.lower():
            parsed = _parse_shortcut_chord(inner)
            if parsed:
                win_str, mac_sym, mac_name = parsed
                return f"({win_str} / {mac_sym} ({mac_name}))"

        formatted = _format_inline_shortcut(inner)
        return f"({formatted})"

    paren_pattern = re.compile(r"\(([^()\n]+)\)")
    text = paren_pattern.sub(_replace_parentheses, text)

    return text
