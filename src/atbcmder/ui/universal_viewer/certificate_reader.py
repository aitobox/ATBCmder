"""Read X.509 certificates, signing requests, PEM bundles and PKCS#12 containers.

Nothing here decrypts or returns private keys: a key found in a file is only reported as
present. Passwords are used for one call and never stored.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterable, Optional

from atbcmder.core.i18n import safe_tr, tr

from .panel_job import JobContext
from .structured_panel import ViewerFileError

if TYPE_CHECKING:
    from cryptography import x509

MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_ENTRIES = 2000
PKCS12_EXTENSIONS = (".p12", ".pfx")
EXPIRY_WARNING_DAYS = 30
#: Issuer signatures are only verified for small bundles; larger ones are linked by name.
MAX_VERIFIED_ENTRIES = 50

_PEM_BLOCK = re.compile(rb"-----BEGIN ([A-Z0-9 ]+)-----\s.*?-----END \1-----", re.DOTALL)
_CERTIFICATE_LABELS = {b"CERTIFICATE", b"X509 CERTIFICATE", b"TRUSTED CERTIFICATE"}
_REQUEST_LABELS = {b"CERTIFICATE REQUEST", b"NEW CERTIFICATE REQUEST"}


class PasswordRequired(Exception):
    """The container is encrypted; *wrong* is True when a password was tried."""

    def __init__(self, wrong: bool = False) -> None:
        super().__init__("password required")
        self.wrong = wrong


@dataclass
class CertificateEntry:
    """One item of the file. ``kind`` is certificate, request, key or other."""

    kind: str
    title: str
    subject: str = ""
    issuer: str = ""
    serial: str = ""
    version: str = ""
    not_before: Optional[dt.datetime] = None
    not_after: Optional[dt.datetime] = None
    names: list[str] = field(default_factory=list)
    key: str = ""
    signature: str = ""
    is_authority: bool = False
    self_signed: bool = False
    usages: list[str] = field(default_factory=list)
    sha256: str = ""
    sha1: str = ""
    friendly_name: str = ""
    problem: str = ""
    #: Position of the issuer's certificate in the same file.
    parent: Optional[int] = None

    def validity(self, now: Optional[dt.datetime] = None) -> str:
        """``expired``, ``future``, ``expiring``, ``valid``, or an empty string without dates."""
        if self.not_before is None or self.not_after is None:
            return ""
        now = now or dt.datetime.now(dt.timezone.utc)
        if now > self.not_after:
            return "expired"
        if now < self.not_before:
            return "future"
        return "expiring" if self.days_left(now) < EXPIRY_WARNING_DAYS else "valid"

    def days_left(self, now: Optional[dt.datetime] = None) -> int:
        if self.not_after is None:
            return 0
        return (self.not_after - (now or dt.datetime.now(dt.timezone.utc))).days


def read_certificates(
    data: bytes, *, pkcs12: bool = False, password: Optional[str] = None, ctx: Optional[JobContext] = None,
) -> list[CertificateEntry]:
    """Parse *data*; raises :class:`PasswordRequired` or :class:`ViewerFileError`."""
    if pkcs12:
        return _link_chain(*_read_pkcs12(data, password))
    if b"-----BEGIN " in data:
        return _link_chain(*_read_pem(data, ctx))
    return _link_chain(*_read_der(data))


# -- containers ------------------------------------------------------------

Parsed = tuple[list[CertificateEntry], list[Optional["x509.Certificate"]]]


def _read_pem(data: bytes, ctx: Optional[JobContext]) -> Parsed:
    from cryptography import x509

    entries: list[CertificateEntry] = []
    certificates: list[Optional[x509.Certificate]] = []
    for match in _PEM_BLOCK.finditer(data):
        if ctx is not None:
            ctx.check()
        if len(entries) >= MAX_ENTRIES:
            break
        label, block = match.group(1), match.group(0)
        certificate: Optional[x509.Certificate] = None
        try:
            if label in _CERTIFICATE_LABELS:
                block = block.replace(label, b"CERTIFICATE")
                certificate = x509.load_pem_x509_certificate(block)
                entry = _certificate_entry(certificate)
            elif label in _REQUEST_LABELS:
                entry = _request_entry(x509.load_pem_x509_csr(block))
            elif label.endswith(b"PRIVATE KEY"):
                entry = _private_key_entry(label == b"ENCRYPTED PRIVATE KEY" or b"ENCRYPTED" in block[:200])
            else:
                entry = CertificateEntry("other", label.decode("ascii").capitalize())
        except (ValueError, TypeError, x509.InvalidVersion) as exc:
            entry = CertificateEntry("other", label.decode("ascii").capitalize(), problem=str(exc))
            certificate = None
        entries.append(entry)
        certificates.append(certificate)
    if not entries:
        raise ViewerFileError(tr("This file contains no readable certificate."))
    return entries, certificates


def _read_der(data: bytes) -> Parsed:
    from cryptography import x509

    try:
        certificate = x509.load_der_x509_certificate(data)
        return [_certificate_entry(certificate)], [certificate]
    except (ValueError, TypeError, x509.InvalidVersion):
        pass
    try:
        return [_request_entry(x509.load_der_x509_csr(data))], [None]
    except (ValueError, TypeError, x509.InvalidVersion) as exc:
        raise ViewerFileError(tr("This file contains no readable certificate.")) from exc


def _read_pkcs12(data: bytes, password: Optional[str]) -> Parsed:
    from cryptography.hazmat.primitives.serialization import pkcs12

    if not _is_pkcs12(data):
        raise ViewerFileError(tr("This file contains no readable certificate."))
    attempts: tuple[Optional[bytes], ...] = (None, b"") if password is None else (password.encode("utf-8"),)
    store = None
    for attempt in attempts:
        try:
            store = pkcs12.load_pkcs12(data, attempt)
            break
        except ValueError:
            continue
        except Exception as exc:  # unsupported ciphers raise library-specific errors
            raise ViewerFileError(safe_tr("Could not preview file: %s", str(exc))) from exc
    if store is None:
        raise PasswordRequired(wrong=password is not None)

    entries: list[CertificateEntry] = []
    certificates: list[Optional[x509.Certificate]] = []
    if store.key is not None:
        entries.append(_private_key_entry(password is not None))
        certificates.append(None)
    bags = ([store.cert] if store.cert is not None else []) + list(store.additional_certs)
    for bag in bags[:MAX_ENTRIES]:
        entry = _certificate_entry(bag.certificate)
        entry.friendly_name = (bag.friendly_name or b"").decode("utf-8", "replace")
        entries.append(entry)
        certificates.append(bag.certificate)
    if not entries:
        raise ViewerFileError(tr("This file contains no readable certificate."))
    return entries, certificates


def _is_pkcs12(data: bytes) -> bool:
    """A PFX is a DER SEQUENCE that starts with version 3."""
    if len(data) < 12 or data[0] != 0x30:
        return False
    header = 2 if data[1] < 0x80 else 2 + (data[1] & 0x7F)
    if data[1] >= 0x80 and data[1] != 0x80:
        length = int.from_bytes(data[2:header], "big")
        if header > 6 or header + length > len(data):
            return False
    return data[header:header + 3] == b"\x02\x01\x03"


# -- entries ---------------------------------------------------------------


def _private_key_entry(encrypted: bool) -> CertificateEntry:
    return CertificateEntry("key", tr("Encrypted private key") if encrypted else tr("Private key"))


def _certificate_entry(certificate: "x509.Certificate") -> CertificateEntry:
    from cryptography.hazmat.primitives import hashes

    subject = certificate.subject.rfc4514_string()
    issuer = certificate.issuer.rfc4514_string()
    entry = CertificateEntry(
        "certificate",
        _common_name(certificate.subject) or subject or tr("Certificate"),
        subject=subject,
        issuer=issuer,
        serial=_hex_pairs(_serial_bytes(certificate.serial_number)),
        version=str(certificate.version.value + 1),
        not_before=certificate.not_valid_before_utc,
        not_after=certificate.not_valid_after_utc,
        key=_describe_key(certificate),
        signature=_signature_name(certificate),
        self_signed=certificate.subject == certificate.issuer,
        sha256=_hex_pairs(certificate.fingerprint(hashes.SHA256())),
        sha1=_hex_pairs(certificate.fingerprint(hashes.SHA1())),
    )
    _read_extensions(certificate, entry)
    return entry


def _request_entry(request: "x509.CertificateSigningRequest") -> CertificateEntry:
    subject = request.subject.rfc4514_string()
    entry = CertificateEntry(
        "request",
        _common_name(request.subject) or subject or tr("Certificate request"),
        subject=subject,
        key=_describe_key(request),
        signature=_signature_name(request),
    )
    if not request.is_signature_valid:
        entry.problem = tr("The signature of this request is not valid.")
    _read_extensions(request, entry)
    return entry


def _common_name(name: "x509.Name") -> str:
    from cryptography.x509.oid import NameOID

    for oid in (NameOID.COMMON_NAME, NameOID.ORGANIZATIONAL_UNIT_NAME, NameOID.ORGANIZATION_NAME):
        values = name.get_attributes_for_oid(oid)
        if values:
            return str(values[0].value)
    return ""


def _serial_bytes(number: int) -> bytes:
    return abs(number).to_bytes(max(1, (abs(number).bit_length() + 7) // 8), "big")


def _hex_pairs(data: bytes) -> str:
    return data.hex(":").upper()


def _describe_key(source: Any) -> str:
    try:
        key = source.public_key()
    except Exception as exc:  # unknown curves and algorithms raise several library errors
        return str(exc)
    curve = getattr(key, "curve", None)
    if curve is not None:
        return f"EC {curve.name}, {key.key_size} bit"
    name = type(key).__name__.replace("PublicKey", "").replace("_", "").strip() or "?"
    size = getattr(key, "key_size", None)
    return f"{name}, {size} bit" if size else name


def _signature_name(source: Any) -> str:
    oid = source.signature_algorithm_oid
    name = getattr(oid, "_name", "") or ""
    return oid.dotted_string if name in ("", "Unknown OID") else name


def _read_extensions(source: Any, entry: CertificateEntry) -> None:
    from cryptography import x509

    try:
        extensions = list(source.extensions)
    except (ValueError, x509.DuplicateExtension, x509.UnsupportedGeneralNameType) as exc:
        entry.problem = entry.problem or str(exc)
        return
    for extension in extensions:
        value = extension.value
        if isinstance(value, x509.SubjectAlternativeName):
            entry.names = [_general_name(name) for name in value]
        elif isinstance(value, x509.BasicConstraints):
            entry.is_authority = bool(value.ca)
        elif isinstance(value, x509.KeyUsage):
            entry.usages = _key_usages(value) + entry.usages
        elif isinstance(value, x509.ExtendedKeyUsage):
            entry.usages += [getattr(oid, "_name", "") or oid.dotted_string for oid in value]


def _general_name(name: Any) -> str:
    value = name.value
    rfc4514 = getattr(value, "rfc4514_string", None)
    return rfc4514() if callable(rfc4514) else str(value)


def _key_usages(usage: "x509.KeyUsage") -> list[str]:
    names = ("digital_signature", "content_commitment", "key_encipherment", "data_encipherment",
             "key_agreement", "key_cert_sign", "crl_sign")
    return [_camel(name) for name in names if getattr(usage, name)]


def _camel(name: str) -> str:
    """``key_cert_sign`` -> ``keyCertSign``, the name RFC 5280 uses."""
    first, *rest = name.split("_")
    return first + "".join("CRL" if part == "crl" else part.capitalize() for part in rest)


# -- chain -----------------------------------------------------------------


def _link_chain(
    entries: list[CertificateEntry], certificates: Iterable[Optional["x509.Certificate"]],
) -> list[CertificateEntry]:
    """Point each certificate at the one in the same file that issued it."""
    items = list(certificates)
    by_subject: dict[bytes, list[int]] = {}
    for position, certificate in enumerate(items):
        if certificate is not None:
            by_subject.setdefault(certificate.subject.public_bytes(), []).append(position)
    verify = len(entries) <= MAX_VERIFIED_ENTRIES
    for position, certificate in enumerate(items):
        if certificate is None or entries[position].self_signed:
            continue
        for candidate in by_subject.get(certificate.issuer.public_bytes(), []):
            issuer = items[candidate]
            if candidate == position or issuer is None or (verify and not _issued_by(certificate, issuer)):
                continue
            if not _creates_cycle(entries, position, candidate):
                entries[position].parent = candidate
                break
    return entries


def _issued_by(certificate: "x509.Certificate", issuer: "x509.Certificate") -> bool:
    from cryptography.exceptions import InvalidSignature

    try:
        certificate.verify_directly_issued_by(issuer)
    except (ValueError, TypeError, InvalidSignature):
        return False
    return True


def _creates_cycle(entries: list[CertificateEntry], child: int, parent: int) -> bool:
    node: Optional[int] = parent
    while node is not None:
        if node == child:
            return True
        node = entries[node].parent
    return False
