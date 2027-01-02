"""What the readers of program files have in common: the result, and bounded reading. Qt-free.

Nothing is loaded into the system's linker and nothing is run; only headers are read.
"""
from __future__ import annotations

import struct
import warnings
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable, NamedTuple, Optional

#: A table this large in one file is a damaged size rather than real data.
MAX_BLOCK = 512 * 1024 * 1024
MAX_SYMBOLS = 2_000_000
MAX_NAME = 4096


class Section(NamedTuple):
    name: str
    address: int
    offset: int
    size: int
    #: ``r-x``
    permissions: str


class Symbol(NamedTuple):
    name: str
    #: The library an import comes from, or the address of an export.
    place: str | int


@dataclass
class ExecutableInfo:
    """One program; a universal file holds several."""

    #: ``ELF 64-bit``
    format: str = ""
    architecture: str = ""
    #: ``executable``, ``library``, ``object``, ``module`` or ``other``.
    kind: str = "other"
    byte_order: str = ""
    entry: Optional[int] = None
    #: Protections by their usual technical name, and whether the file has them.
    protections: list[tuple[str, bool]] = field(default_factory=list)
    #: Further facts under technical names that are the same in every language.
    facts: list[tuple[str, str]] = field(default_factory=list)
    signature: list[tuple[str, str]] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    libraries: list[str] = field(default_factory=list)
    imports: list[Symbol] = field(default_factory=list)
    exports: list[Symbol] = field(default_factory=list)
    #: The reader stopped early because of damaged or missing data.
    problem: str = ""


class DamagedFileError(ValueError):
    """The file ends too early, or a value in it cannot be right."""


class Window:
    """Reads parts of a file at offsets counted from *base*."""

    def __init__(self, stream: BinaryIO, size: int, base: int = 0, order: str = "<",
                 check: Callable[[], None] = lambda: None) -> None:
        self._stream = stream
        self.size = size
        self.base = base
        self.order = order
        self.check = check

    def read(self, offset: int, count: int) -> bytes:
        if offset < 0 or count < 0 or count > MAX_BLOCK or offset + count > self.size:
            raise DamagedFileError(f"no data at 0x{offset:x}")
        self._stream.seek(self.base + offset)
        data = self._stream.read(count)
        if len(data) != count:
            raise DamagedFileError(f"no data at 0x{offset:x}")
        return data

    def unpack(self, code: str, offset: int) -> tuple[Any, ...]:
        code = self.order + code
        return struct.unpack(code, self.read(offset, struct.calcsize(code)))

    def records(self, code: str, offset: int, count: int, stride: int = 0) -> list[tuple[Any, ...]]:
        """*count* records of the layout *code*, each *stride* bytes after the one before."""
        code = self.order + code
        size = struct.calcsize(code)
        stride = stride or size
        if stride < size or count > MAX_SYMBOLS:
            raise DamagedFileError(f"damaged table at 0x{offset:x}")
        data = self.read(offset, count * stride)
        if stride > size:
            code += f"{stride - size}x"
        return list(struct.iter_unpack(code, data))


def text_at(data: bytes, offset: int) -> str:
    """The zero-terminated text at *offset* of a string table; empty outside of it."""
    if not 0 <= offset < len(data):
        return ""
    end = data.find(b"\0", offset, offset + MAX_NAME)
    return data[offset:end if end >= 0 else offset + MAX_NAME].decode("utf-8", "backslashreplace")


def permissions(readable: object, writable: object, executable: object) -> str:
    return f"{'r' if readable else '-'}{'w' if writable else '-'}{'x' if executable else '-'}"


def signer_facts(signature: bytes) -> list[tuple[str, str]]:
    """Names in the certificate of whoever signed, from a CMS structure; not a check of it."""
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import pkcs7
    from cryptography.x509.oid import NameOID

    # Apple's signatures use an encoding that the library reads, but warns about.
    warnings.filterwarnings("ignore", message="PKCS#7 certificates could not be parsed as DER")
    try:
        certificates = pkcs7.load_der_pkcs7_certificates(signature)
    except Exception:  # the library has errors of its own for damaged and for rare structures
        return []
    issuers = {certificate.issuer for certificate in certificates}

    def name(value: x509.Name) -> str:
        names = value.get_attributes_for_oid(NameOID.COMMON_NAME) or list(value)
        return str(names[0].value) if names else ""

    for certificate in certificates:
        if certificate.subject not in issuers:  # nobody else in the chain is signed by it
            return [("Signer", name(certificate.subject)), ("Issuer", name(certificate.issuer)),
                    ("Valid until", certificate.not_valid_after_utc.date().isoformat())]
    return []
