"""Personal data detector.

Credentials get attention; personal data usually does not. Yet committing real
customer records is often the more serious problem — a credential can be rotated
in a minute, whereas a person's name, phone number and identifiers cannot be
recalled once published.

The pattern this catches is mundane and extremely common: someone debugging a
parser saves real production rows into `test_fixtures.py` or pastes a table of
real users into a Markdown note, then commits it. The code is correct, the tests
pass, nothing looks wrong in review — and a genuine data disclosure ships.

Design notes:

* **Clustering, not single hits.** One email address in a file is usually a
  maintainer contact. Twenty phone numbers next to twenty names is a database
  extract. Severity therefore scales with volume and with co-occurrence of
  different PII types, which is what distinguishes a fixture from a leak.
* **Validation over raw regex.** Card numbers are checked with the Luhn
  algorithm and Aadhaar with Verhoeff, so a random 16-digit id is not reported as
  a payment card.
* **Test files are scanned harder, not skipped.** They are where this lands.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

from codesentry.analyzers.base import Analyzer, AnalyzerContext
from codesentry.models import Category, Finding, Severity, SourceFile


@dataclass(frozen=True)
class PiiPattern:
    kind: str
    label: str
    pattern: re.Pattern[str]
    #: Optional checksum validator to suppress structurally invalid matches.
    validator: str = ""
    base_severity: Severity = Severity.MEDIUM


# Domains that indicate an intentional placeholder. RFC 2606 reserves example.*
# precisely so documentation can use it safely.
_PLACEHOLDER_EMAIL_DOMAINS: Final[frozenset[str]] = frozenset(
    {
        "example.com", "example.org", "example.net", "test.com", "test",
        "localhost", "domain.com", "yourdomain.com", "email.com", "mail.com",
        "sample.com", "acme.com", "foo.com", "bar.com", "company.com",
        "noreply.github.com", "users.noreply.github.com", "invalid",
    }
)

_PLACEHOLDER_LOCALPARTS: Final[frozenset[str]] = frozenset(
    {
        "test", "tests", "user", "users", "admin", "example", "sample", "foo",
        "bar", "baz", "demo", "dummy", "noreply", "no-reply", "donotreply",
        "info", "support", "hello", "contact", "you", "me", "someone", "john.doe",
        "jane.doe", "johndoe", "janedoe",
    }
)

PII_PATTERNS: Final[tuple[PiiPattern, ...]] = (
    PiiPattern(
        "email", "Email address",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
    ),
    PiiPattern(
        "phone_e164", "Phone number",
        re.compile(r"(?<![\w.])\+?[1-9]\d{0,2}[ \-]?\(?\d{2,4}\)?[ \-]?\d{3,4}[ \-]?\d{3,4}(?![\w.])"),
    ),
    PiiPattern(
        "phone_in", "Indian mobile number",
        re.compile(r"(?<![\d\w.])(?:\+?91[ \-]?)?[6-9]\d{9}(?![\d\w.])"),
    ),
    PiiPattern(
        "credit_card", "Payment card number",
        re.compile(r"(?<![\d])(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2}|6(?:011|5\d{2}))[ \-]?\d{4}[ \-]?\d{4}[ \-]?\d{2,4}(?![\d])"),
        validator="luhn",
        base_severity=Severity.HIGH,
    ),
    PiiPattern(
        "aadhaar", "Aadhaar number",
        re.compile(r"(?<![\d])[2-9]\d{3}[ \-]?\d{4}[ \-]?\d{4}(?![\d])"),
        validator="verhoeff",
        base_severity=Severity.HIGH,
    ),
    PiiPattern(
        "pan_in", "PAN (India tax id)",
        re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
        base_severity=Severity.HIGH,
    ),
    PiiPattern(
        "ssn_us", "US Social Security number",
        re.compile(r"(?<![\d])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d])"),
        base_severity=Severity.HIGH,
    ),
    PiiPattern(
        "iban", "IBAN",
        re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"),
        base_severity=Severity.HIGH,
    ),
    PiiPattern(
        "ip_address", "IP address",
        re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\b"),
        base_severity=Severity.LOW,
    ),
    PiiPattern(
        "dob", "Date of birth field",
        re.compile(r"(?i)\b(?:dob|date[_ -]?of[_ -]?birth|birth[_ -]?date)\b\s*[:=]\s*\S+"),
        base_severity=Severity.MEDIUM,
    ),
)

# Reserved/documentation IP ranges that are never personal data.
_SAFE_IP_PREFIXES: Final[tuple[str, ...]] = (
    "0.", "10.", "127.", "169.254.", "172.16.", "172.17.", "172.18.", "172.19.",
    "172.2", "172.30.", "172.31.", "192.168.", "224.", "255.", "192.0.2.",
    "198.51.100.", "203.0.113.", "1.1.1.1", "8.8.8.8", "8.8.4.4",
)

# Version strings and similar are frequently mistaken for numeric PII.
_VERSIONISH: Final[re.Pattern[str]] = re.compile(r"\d+\.\d+\.\d+")

_CLUSTER_THRESHOLD = 5     # distinct values of one kind in a file => likely a dataset
_MULTI_KIND_THRESHOLD = 2  # different PII kinds together => likely a record set


def luhn_valid(digits: str) -> bool:
    nums = [int(c) for c in re.sub(r"\D", "", digits)]
    if len(nums) < 12:
        return False
    checksum = 0
    parity = len(nums) % 2
    for i, n in enumerate(nums):
        if i % 2 == parity:
            n *= 2
            if n > 9:
                n -= 9
        checksum += n
    return checksum % 10 == 0


_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_VERHOEFF_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_valid(digits: str) -> bool:
    clean = re.sub(r"\D", "", digits)
    if len(clean) != 12:
        return False
    check = 0
    for i, ch in enumerate(reversed(clean)):
        check = _VERHOEFF_D[check][_VERHOEFF_P[i % 8][int(ch)]]
    return check == 0


def _email_is_placeholder(email: str) -> bool:
    local, _, domain = email.lower().rpartition("@")
    if domain in _PLACEHOLDER_EMAIL_DOMAINS:
        return True
    if any(domain.endswith(f".{d}") for d in ("example.com", "invalid", "test")):
        return True
    return local in _PLACEHOLDER_LOCALPARTS


def _validate(pattern: PiiPattern, value: str, line: str) -> bool:
    if pattern.validator == "luhn" and not luhn_valid(value):
        return False
    if pattern.validator == "verhoeff" and not verhoeff_valid(value):
        return False
    if pattern.kind == "email" and _email_is_placeholder(value):
        return False
    if pattern.kind == "ip_address":
        if value.startswith(_SAFE_IP_PREFIXES) or _VERSIONISH.search(line):
            return False
    if pattern.kind in {"phone_e164", "phone_in"}:
        # Version numbers, timestamps, ids and hashes produce false phone hits.
        if _VERSIONISH.search(line):
            return False
        if re.search(r"(?i)\b(version|build|port|timeout|width|height|size|offset|sha|hash|id)\b", line):
            return False
        digits = re.sub(r"\D", "", value)
        if len(set(digits)) <= 2:  # 1111111111, 9999999999
            return False
    if pattern.kind == "iban":
        # Avoid matching constants like `ABCDEFGHIJKLMNOP`.
        if not re.search(r"\d", value[4:]):
            return False
    return True


class PiiAnalyzer(Analyzer):
    """Detects personal data committed to the repository."""

    name = "pii-scanner"
    description = "Finds real personal data in source, docs, fixtures and test data"

    def analyze(self, ctx: AnalyzerContext) -> list[Finding]:
        findings: list[Finding] = []
        for file in ctx.text_files():
            findings.extend(self._scan_file(file))
        return findings

    def _scan_file(self, file: SourceFile) -> Iterator[Finding]:
        # kind -> {value -> first line number}
        hits: dict[str, dict[str, int]] = defaultdict(dict)

        for lineno, text in file.lines():
            if len(text) > 2000:
                continue
            for pattern in PII_PATTERNS:
                for raw in pattern.pattern.findall(text):
                    value = raw if isinstance(raw, str) else raw[0]
                    if not value or not _validate(pattern, value, text):
                        continue
                    hits[pattern.kind].setdefault(value.strip(), lineno)

        if not hits:
            return

        kinds_present = [k for k, v in hits.items() if v]
        multi_kind = len(kinds_present) >= _MULTI_KIND_THRESHOLD

        for kind, values in hits.items():
            if not values:
                continue
            pattern = next(p for p in PII_PATTERNS if p.kind == kind)
            count = len(values)
            first_line = min(values.values())

            clustered = count >= _CLUSTER_THRESHOLD
            severity, confidence = self._grade(pattern, count, clustered, multi_kind, file)

            # A single low-value hit (one IP, one email) is noise.
            if severity is None:
                continue

            yield Finding(
                rule_id=f"pii.{kind}",
                title=(
                    f"{count} distinct {pattern.label.lower()}s in one file"
                    if count > 1
                    else f"{pattern.label} committed"
                ),
                message=self._message(pattern, count, clustered, multi_kind, kinds_present, file),
                severity=severity,
                category=Category.PRIVACY,
                confidence=confidence,
                file=file.path,
                line=first_line,
                analyzer=self.name,
                suggestion=(
                    "Replace with synthetic data — a faker library, or obviously fictional "
                    "constants. If these are real records, removing them in a new commit is not "
                    "enough: the values stay in git history, so the history needs rewriting and "
                    "the exposure should be assessed against your data-protection obligations."
                ),
                references=("https://owasp.org/Top10/A02_2021-Cryptographic_Failures/",),
            )

    def _grade(
        self,
        pattern: PiiPattern,
        count: int,
        clustered: bool,
        multi_kind: bool,
        file: SourceFile,
    ) -> tuple[Severity | None, str]:
        """Volume and co-occurrence drive severity; a lone hit is usually benign."""
        base = pattern.base_severity

        # Regulated identifiers are serious even as a single occurrence.
        if pattern.kind in {"credit_card", "ssn_us", "aadhaar", "pan_in", "iban"}:
            return (Severity.CRITICAL if count > 1 else Severity.HIGH), "high"

        if clustered and multi_kind:
            return Severity.HIGH, "high"
        if clustered:
            return Severity.MEDIUM, "medium"
        if multi_kind and count > 1:
            return Severity.MEDIUM, "low"

        # Single occurrence of a low-sensitivity kind: not worth reporting.
        if base is Severity.LOW or count == 1:
            return None, "low"
        return Severity.LOW, "low"

    def _message(
        self,
        pattern: PiiPattern,
        count: int,
        clustered: bool,
        multi_kind: bool,
        kinds: list[str],
        file: SourceFile,
    ) -> str:
        parts = [
            f"This file contains {count} distinct value(s) matching {pattern.label.lower()}."
        ]
        if clustered and multi_kind:
            others = ", ".join(k for k in kinds if k != pattern.kind)
            parts.append(
                f"It also holds other personal-data types ({others}). Several kinds of personal "
                "data appearing together, at volume, is the signature of a real record set rather "
                "than a handful of test placeholders."
            )
        elif clustered:
            parts.append(
                "The volume suggests an extract from real data rather than hand-written fixtures."
            )
        if file.is_test:
            parts.append(
                "This is a test/fixture file. Real data reaches these files easily — someone saves "
                "production rows to reproduce a bug and commits them — and it is rarely reviewed as "
                "carefully as application code."
            )
        if file.kind.value == "docs":
            parts.append(
                "This is documentation. Notes and guides are a common place for real records to be "
                "pasted, because they do not feel like source code."
            )
        parts.append(
            "Personal data cannot be rotated the way a credential can: once published it stays "
            "published."
        )
        return "\n\n".join(parts)
