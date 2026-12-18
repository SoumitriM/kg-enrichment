"""Deterministic format checks for candidate values (PRD 5.5)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")

# Scrapers and mirrors that are never valid sources (PRD 5.4).
BLOCKED_DOMAINS = [
    "researchgate.net", "academia.edu", "sci-hub.se", "sci-hub.ru", "sci-hub.st", "libgen.is",
    "libgen.rs", "z-lib.org", "scribd.com", "docplayer.net", "studocu.com", "dokumen.pub",
    "vdoc.pub", "ebin.pub", "pdfcoffee.com", "x-mol.com", "semanticscholar.org/paper/pdf",
]


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    doi = doi.strip().replace("\\_", "_")  # RIS 25460 has a LaTeX-escaped underscore
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi, flags=re.I).lstrip("/ ")  # RIS 61032 has "/10.1145/…"
    return doi.lower() or None


def issn_ok(issn: str) -> bool:
    s = issn.replace("-", "").upper()
    if not re.fullmatch(r"\d{7}[\dX]", s):
        return False
    total = sum(int(c) * w for c, w in zip(s[:7], range(8, 1, -1)))
    check = (11 - total % 11) % 11
    return s[7] == ("X" if check == 10 else str(check))


def isbn_ok(isbn: str) -> bool:
    s = re.sub(r"[-\s]", "", isbn).upper()
    if re.fullmatch(r"\d{9}[\dX]", s):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(s))
        return total % 11 == 0
    if re.fullmatch(r"\d{13}", s):
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(s))
        return total % 10 == 0
    return False


def orcid_ok(orcid: str) -> bool:
    s = re.sub(r"^https?://orcid\.org/", "", orcid.strip()).replace("-", "").upper()
    if not re.fullmatch(r"\d{15}[\dX]", s):
        return False
    total = 0
    for c in s[:15]:
        total = (total + int(c)) * 2
    check = (12 - total % 11) % 11
    return s[15] == ("X" if check == 10 else str(check))


def blocked_source(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    target = (parsed.hostname or "") + parsed.path
    return any(target == d or target.endswith("." + d) or target.startswith(d) or ("." + d) in target
               for d in BLOCKED_DOMAINS)


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, dict):
        return [str(v) for v in value.values()]
    return [str(value)]


def check_value(field: str, value: Any, doi_exists=None) -> str | None:
    """Return a failure reason, or None if the value passes. `doi_exists(doi) -> bool` resolves DOIs."""
    if value is None or value == "" or value == []:
        return "empty value"
    if field == "doi":
        doi = normalize_doi(str(value))
        if not doi or not DOI_RE.match(doi):
            return f"not a DOI: {value!r}"
        if doi_exists is not None and not doi_exists(doi):
            return f"DOI does not resolve at doi.org: {doi}"
    elif field == "issn":
        bad = [v for v in _as_list(value) if not issn_ok(v)]
        if bad:
            return f"ISSN check digit invalid: {bad}"
    elif field == "isbn":
        bad = [v for v in _as_list(value) if not isbn_ok(v)]
        if bad:
            return f"ISBN check digit invalid: {bad}"
    elif field == "orcid":
        if not orcid_ok(str(value)):
            return f"ORCID checksum invalid: {value!r}"
    elif field.startswith(("first page", "last page")):
        if not re.fullmatch(r"[A-Za-z]?\d+[A-Za-z]?|e\d+|[ivxlcdm]+", str(value).strip(), flags=re.I):
            return f"not a page or article number: {value!r}"
    elif field in ("volume", "issue"):
        if len(str(value)) > 20:
            return f"implausible {field}: {value!r}"
    return None


def pages_consistent(first: Any, last: Any) -> bool:
    try:
        return int(str(first)) <= int(str(last))
    except ValueError:
        return True  # article numbers / roman numerals: not comparable


def evidence_mentions(value: Any, evidence: str | None) -> bool:
    """Weak check that the quoted evidence contains the value (flags paraphrased quotes)."""
    if not evidence:
        return False
    flat = lambda t: re.sub(r"[^\w]+", " ", t).casefold().strip()  # punctuation and line breaks don't matter
    ev = flat(evidence)
    items = _as_list(value)
    hits = 0
    for item in items:
        needle = flat(item)
        if len(needle) > 120:  # long text such as an abstract: compare the opening words
            needle = needle[:60]
        if needle and (needle in ev or needle.replace("-", "") in ev.replace("-", "")):
            hits += 1
    return hits >= max(1, len(items) // 2)
