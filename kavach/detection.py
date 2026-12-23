"""Detection (stage 2): finds sensitive data in a piece of text.

How it works
------------
Names are found by NER in the ner module (stage 5). Everything else has a
*detector* made of two parts:

1. A regular expression that finds candidates ("12 digits in groups of 4").
2. Optionally, a validity check that throws away candidates that only look
   right. Real card numbers pass the Luhn checksum and real Aadhaar numbers
   pass the Verhoeff checksum, but most random numbers fail them.

If two pattern findings overlap (for example, an email address that starts
with a phone number), only the longer one is kept. A name that overlaps a
pattern finding is dropped, because patterns are the more reliable of the two.

What it finds
-------------
EMAIL, PHONE (Indian mobile), AADHAAR, PAN, CREDIT_CARD, IP_ADDRESS (IPv4),
and PERSON (people's names, through the ner module)

What it cannot find
-------------------
Street addresses: they have no fixed pattern, and the NER model does not
label them reliably either.

This module only *finds* data; it changes nothing. Masking it is the job
of the crypto module (stage 3).
"""
import ipaddress
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from kavach import ner


@dataclass(frozen=True)
class Finding:
    type: str   # e.g. "EMAIL"
    start: int  # position of the first character in the text
    end: int    # position just after the last one, so text[start:end] == value
    value: str


# ---------------------------------------------------------------- checksums

def luhn_valid(digits: str) -> bool:
    """Luhn checksum, used by every payment card.

    From the right, double every second digit (subtract 9 if that gives
    more than 9), add everything up: a real card number gives a multiple of 10.
    """
    total = 0
    for position, char in enumerate(reversed(digits)):
        n = int(char)
        if position % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


# Verhoeff tables: _MULTIPLY is the multiplication table of the dihedral
# group D5, _PERMUTE says how each digit is shuffled depending on its position.
_MULTIPLY = ("0123456789", "1234067895", "2340178956", "3401289567", "4012395678",
             "5987604321", "6598710432", "7659821043", "8765932104", "9876543210")
_PERMUTE = ("0123456789", "1576283094", "5803796142", "8916043527",
            "9453126870", "4286573901", "2793806415", "7046913258")


def verhoeff_valid(digits: str) -> bool:
    """Verhoeff checksum, used by Aadhaar for its last digit.

    Unlike Luhn, it catches every single-digit typo and every swap of two
    neighbouring digits.
    """
    check = 0
    for position, char in enumerate(reversed(digits)):
        check = int(_MULTIPLY[check][int(_PERMUTE[position % 8][int(char)])])
    return check == 0


def _only_digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _is_card(value: str) -> bool:
    digits = _only_digits(value)
    return luhn_valid(digits) and len(set(digits)) > 1  # "0000 0000 0000 0" passes Luhn


def _is_aadhaar(value: str) -> bool:
    return verhoeff_valid(_only_digits(value))


def _is_ipv4(value: str) -> bool:
    try:
        ipaddress.IPv4Address(value)  # rejects 999.1.1.1 and 01.2.3.4
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------- detectors

@dataclass(frozen=True)
class Detector:
    type: str
    pattern: re.Pattern
    is_valid: Callable[[str], bool] = lambda value: True


# Card and Aadhaar numbers are written in digit groups ("4111 1111 1111 1111").
# These guards stop a match from starting or ending in the middle of a longer
# run of digit groups, so the first 12 digits of a card are never an Aadhaar.
_NOT_AFTER_DIGITS = r"(?<!\d)(?<!\d[ -])"
_NOT_BEFORE_DIGITS = r"(?![ -]?\d)"

DETECTORS = [
    Detector(
        "EMAIL",
        # The guard at the start lets a match begin only where a word begins.
        # Without it, a long text with no "@" is re-scanned from every letter,
        # which gets slow quadratically (seconds for one pasted document).
        re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    ),
    Detector(
        "CREDIT_CARD",  # 13 to 19 digits, optional spaces or dashes
        re.compile(_NOT_AFTER_DIGITS + r"\d(?:[ -]?\d){12,18}" + _NOT_BEFORE_DIGITS),
        _is_card,
    ),
    Detector(
        "AADHAAR",  # 12 digits, never starting with 0 or 1
        re.compile(_NOT_AFTER_DIGITS + r"[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}" + _NOT_BEFORE_DIGITS),
        _is_aadhaar,
    ),
    Detector(
        "PAN",  # ABCPE1234F; the 4th letter is the holder type (P = person, C = company...)
        re.compile(r"\b[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]\b", re.IGNORECASE),
    ),
    Detector(
        "PHONE",  # Indian mobile: 10 digits starting 6-9, optional +91 or 0 in front
        re.compile(r"(?<![\d+])(?:\+91[ -]?|0)?[6-9](?:[ -]?\d){9}(?!\d)"),
    ),
    Detector(
        "IP_ADDRESS",
        re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?!\.?\d)"),
        _is_ipv4,
    ),
]


# ---------------------------------------------------------------- public API

def detect_sensitive(text: str) -> list[Finding]:
    """Return every piece of sensitive data in `text`, in order of position."""
    patterns = detect_patterns(text)
    names = [
        Finding("PERSON", start, end, text[start:end])
        for name_start, name_end in ner.find_names(text)
        for start, end in _parts_outside(text, name_start, name_end, patterns)
    ]
    return sorted(patterns + names, key=lambda f: f.start)


def _parts_outside(text: str, start: int, end: int, patterns: list[Finding]) -> list[tuple[int, int]]:
    """The parts of a name span that no pattern finding covers.

    Pattern findings are checked by checksums and fixed formats, so they are
    more reliable than the statistical NER model and keep their own type. But
    the model sometimes runs a name into a number ("Priya Sharma 9876543210"
    as one PERSON), so the rest of the span is kept as a name instead of being
    dropped: masking a stray word is a smaller mistake than leaking a name.
    """
    parts, position = [], start
    for p in patterns:  # sorted by position
        if p.end <= position or p.start >= end:
            continue
        parts.append((position, p.start))
        position = max(position, p.end)
    parts.append((position, end))

    trimmed = []
    for part_start, part_end in parts:
        while part_start < part_end and not text[part_start].isalnum():  # drop spaces, commas,
            part_start += 1                                                # brackets at the edges
        while part_end > part_start and not text[part_end - 1].isalnum():
            part_end -= 1
        if any(char.isalpha() for char in text[part_start:part_end]):
            trimmed.append((part_start, part_end))
    return trimmed


def detect_patterns(text: str) -> list[Finding]:
    """Only the regular-expression detectors (no names), in order of position."""
    return _remove_overlaps([
        Finding(detector.type, match.start(), match.end(), match.group())
        for detector in DETECTORS
        for match in detector.pattern.finditer(text)
        if detector.is_valid(match.group())
    ])


def count_by_type(findings: list[Finding]) -> dict[str, int]:
    """Summarise findings without their values, e.g. {"EMAIL": 2, "PHONE": 1}."""
    return dict(Counter(finding.type for finding in findings))


def _remove_overlaps(findings: list[Finding]) -> list[Finding]:
    """Where findings overlap, keep the longest; on a tie, the detector listed first."""
    longest_first = sorted(findings, key=lambda f: f.end - f.start, reverse=True)  # stable sort
    kept: list[Finding] = []
    for finding in longest_first:
        if all(finding.end <= k.start or finding.start >= k.end for k in kept):
            kept.append(finding)
    return sorted(kept, key=lambda f: f.start)
