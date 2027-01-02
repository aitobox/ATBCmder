"""Sender checks (SPF, DKIM, DMARC) that the receiving mail server wrote into a message.

Only the topmost ``Authentication-Results`` header (RFC 8601) counts.  Each server adds
its own above those already there, so the ones below may come from the sender.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

METHODS = ("spf", "dkim", "dmarc")

#: Longer headers are not genuine.
_MAX_HEADER_CHARS = 32_768
_RESULT_RE = re.compile(r"\s*([a-zA-Z][\w-]*)\s*(?:/\s*\d+\s*)?=\s*([a-zA-Z]+)")
_RECEIVED_SPF_RE = re.compile(r"\s*([a-zA-Z]+)\b")
_FAILED = frozenset({"fail", "softfail", "hardfail", "permerror"})


@dataclass(frozen=True)
class AuthCheck:
    """Outcome of one method, such as ``dkim`` / ``pass``."""

    method: str
    result: str
    #: What the header says about it, for example ``spf=pass smtp.mailfrom=example.com``.
    detail: str = ""

    @property
    def passed(self) -> bool:
        return self.result == "pass"

    @property
    def failed(self) -> bool:
        return self.result in _FAILED


@dataclass(frozen=True)
class SenderChecks:
    """All checks found, in the order of :data:`METHODS`, and the server that made them."""

    server: str = ""
    checks: tuple[AuthCheck, ...] = ()


def read_sender_checks(
    authentication_results: Sequence[str], received_spf: Sequence[str] = ()
) -> SenderChecks:
    """Parse the values of both headers, listed from the top of the message down."""
    found: dict[str, AuthCheck] = {}
    server = ""
    if authentication_results:
        parts = _split(authentication_results[0][:_MAX_HEADER_CHARS])
        server = parts[0].split()[0] if parts and parts[0].split() else ""
        for part in parts[1:]:
            match = _RESULT_RE.match(part)
            if match is None or match.group(1).lower() not in METHODS:
                continue
            check = AuthCheck(match.group(1).lower(), match.group(2).lower(), " ".join(part.split()))
            previous = found.get(check.method)
            if previous is None:
                found[check.method] = check
                continue
            # A message may have several DKIM signatures; one valid signature is enough.
            best = check if check.passed and not previous.passed else previous
            found[check.method] = AuthCheck(check.method, best.result, f"{previous.detail}\n{check.detail}")
    if "spf" not in found and received_spf:
        value = received_spf[0][:_MAX_HEADER_CHARS]
        match = _RECEIVED_SPF_RE.match(value)
        if match is not None:
            found["spf"] = AuthCheck("spf", match.group(1).lower(), " ".join(value.split()))
    return SenderChecks(server, tuple(found[name] for name in METHODS if name in found))


def _split(value: str) -> list[str]:
    """Split at ``;`` outside quotes, and leave out comments in parentheses."""
    parts, current, depth, quoted = [], [], 0, False
    chars = iter(value)
    for char in chars:
        if char == "\\" and (quoted or depth):
            char = next(chars, "")
            if not depth:
                current.append(char)
        elif char == '"' and not depth:
            quoted = not quoted
        elif quoted:
            current.append(char)
        elif char == "(":
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        elif depth:
            continue
        elif char == ";":
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return parts
